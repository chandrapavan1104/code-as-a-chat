"""Durable ledger and concurrency gate for autonomous deployments."""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import time
from contextlib import closing, contextmanager
from pathlib import Path

DB_PATH = Path.home() / ".codeasachat" / "deployments.db"
ACTIVE = ("merging", "restarting", "verifying", "rolling_back")


def canonical_repo(repo: str) -> str:
    """One durable identity for owner checkouts, relative paths, and worktrees."""
    path = Path(repo).expanduser().resolve()
    try:
        done = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--path-format=absolute",
             "--git-common-dir"], capture_output=True, text=True, timeout=5)
        common = Path(done.stdout.strip()).resolve()
        if done.returncode == 0 and common.name == ".git":
            return str(common.parent)
    except Exception:
        pass
    return str(path)


def _status_row(row: sqlite3.Row) -> dict:
    record = {key: row[key] for key in (
        "id", "ref_id", "before_sha", "deployed_sha", "state", "created_at", "updated_at"
    )}
    for key in ("before_sha", "deployed_sha"):
        value = record[key]
        if not isinstance(value, str) or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", value):
            record[key] = None
    if record["state"] not in (*ACTIVE, "live", "push_failed", "failed", "rolled_back"):
        record["state"] = "unknown"
    record["server_touched"] = bool(row["server_touched"])
    record["runtime_verified"] = bool(
        record["server_touched"] and record["deployed_sha"]
        and record["state"] in {"live", "push_failed"}
    )
    return record


def recorded_status(path: Path) -> dict:
    """Project-scoped ledger evidence. Never start SQLite migration or query live health."""
    result = dict(active=None, last_live=None, latest_attempt=None, last_verified_runtime=None)
    if not DB_PATH.is_file():
        return result
    repo = canonical_repo(str(path))
    with closing(sqlite3.connect(DB_PATH.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        if not conn.execute("PRAGMA table_info(deployments)").fetchone():
            return result
        marks = ", ".join("?" for _ in ACTIVE)
        for row in conn.execute(f"""
            WITH project AS (
                SELECT id, ref_id, before_sha, deployed_sha, state, server_touched,
                       created_at, updated_at
                FROM deployments WHERE repo = ?
            )
            SELECT 'latest_attempt' AS slot, * FROM project
                WHERE id = (SELECT MAX(id) FROM project)
            UNION ALL
            SELECT 'active', * FROM project
                WHERE id = (SELECT MAX(id) FROM project WHERE state IN ({marks}))
            UNION ALL
            SELECT 'last_live', * FROM project
                WHERE id = (SELECT MAX(id) FROM project WHERE state = 'live')
            UNION ALL
            SELECT 'last_verified_runtime', * FROM project
                WHERE id = (
                    SELECT MAX(id) FROM project WHERE server_touched = 1
                    AND state IN ('live', 'push_failed') AND deployed_sha IS NOT NULL
                )
        """, (repo, *ACTIVE)):
            result[row["slot"]] = _status_row(row)
    return result


@contextmanager
def _conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def init() -> None:
    with _conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS deployments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                repo TEXT NOT NULL, branch TEXT NOT NULL, base TEXT NOT NULL,
                before_sha TEXT, deployed_sha TEXT, state TEXT NOT NULL,
                source TEXT NOT NULL, ref_id INTEGER, server_touched INTEGER NOT NULL,
                changed_files TEXT, detail TEXT, created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
        """)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(deployments)")}
        for name in ("runtime_path", "previous_runtime", "source_base_sha"):
            if name not in columns:
                conn.execute(f"ALTER TABLE deployments ADD COLUMN {name} TEXT")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS deployment_meta (
                key TEXT PRIMARY KEY, value TEXT NOT NULL
            )
        """)
        # Older releases used both '.' and absolute paths as separate ledgers,
        # and called a rejected push 'live'. Repair those claims once so the
        # coordinator resumes from the last actually published deployment.
        migrated = conn.execute(
            "SELECT 1 FROM deployment_meta WHERE key='canonical_push_state_v1'"
        ).fetchone()
        if not migrated:
            for row in conn.execute("SELECT id,repo,state,detail FROM deployments"):
                state = row["state"]
                if state == "live" and "push failed" in (row["detail"] or "").lower():
                    state = "push_failed"
                conn.execute(
                    "UPDATE deployments SET repo=?, state=? WHERE id=?",
                    (canonical_repo(row["repo"]), state, row["id"]),
                )
            conn.execute(
                "INSERT INTO deployment_meta(key,value) VALUES(?,?)",
                ("canonical_push_state_v1", str(time.time())),
            )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_deploy_state ON deployments(state, id)")
        conn.commit()


def _row(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    value = dict(row)
    try:
        value["changed_files"] = json.loads(value.get("changed_files") or "[]")
    except json.JSONDecodeError:
        value["changed_files"] = []
    value["server_touched"] = bool(value["server_touched"])
    return value


def begin(*, repo: str, branch: str, base: str, source: str,
          ref_id: int | None, server_touched: bool,
          changed_files: list[str]) -> tuple[dict | None, str | None]:
    """Atomically reserve the one deployment slot."""
    init()
    repo = canonical_repo(repo)
    now = time.time()
    with _conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        active = conn.execute(
            f"SELECT * FROM deployments WHERE state IN ({','.join('?' * len(ACTIVE))}) "
            "ORDER BY id DESC LIMIT 1", ACTIVE).fetchone()
        if active and now - active["updated_at"] < 1800:
            conn.rollback()
            return None, f"deployment #{active['id']} is already {active['state']}"
        if active:  # abandoned guard/process; unblock while preserving the audit row
            conn.execute(
                "UPDATE deployments SET state='failed', detail=?, updated_at=? WHERE id=?",
                ("deployment process disappeared or exceeded 30 minutes", now, active["id"]),
            )
        cur = conn.execute(
            "INSERT INTO deployments (repo,branch,base,state,source,ref_id,server_touched,"
            "changed_files,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (repo, branch, base, "merging", source, ref_id,
             int(server_touched), json.dumps(changed_files), now, now),
        )
        conn.commit()
        return get(int(cur.lastrowid)), None


def get(deployment_id: int) -> dict | None:
    init()
    with _conn() as conn:
        return _row(conn.execute(
            "SELECT * FROM deployments WHERE id=?", (deployment_id,)).fetchone())


def latest(*, source: str | None = None, ref_id: int | None = None) -> dict | None:
    init()
    where, args = [], []
    if source is not None:
        where.append("source=?")
        args.append(source)
    if ref_id is not None:
        where.append("ref_id=?")
        args.append(ref_id)
    query = "SELECT * FROM deployments"
    if where:
        query += " WHERE " + " AND ".join(where)
    query += " ORDER BY id DESC LIMIT 1"
    with _conn() as conn:
        return _row(conn.execute(query, args).fetchone())


def latest_live(repo: str, base: str) -> dict | None:
    """Newest verified deployment for the logical base, if one exists."""
    init()
    repo = canonical_repo(repo)
    with _conn() as conn:
        return _row(conn.execute(
            "SELECT * FROM deployments WHERE repo=? AND base=? AND state='live' "
            "ORDER BY id DESC LIMIT 1", (repo, base),
        ).fetchone())


def list_recent(limit: int = 30) -> list[dict]:
    init()
    with _conn() as conn:
        return [_row(r) for r in conn.execute(
            "SELECT * FROM deployments ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]


def update(deployment_id: int, **fields) -> None:
    fields["updated_at"] = time.time()
    sets = ", ".join(f"{key}=?" for key in fields)
    with _conn() as conn:
        conn.execute(f"UPDATE deployments SET {sets} WHERE id=?",
                     (*fields.values(), deployment_id))
        conn.commit()
