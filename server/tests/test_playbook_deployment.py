import asyncio
import json
import sqlite3
from unittest.mock import Mock

from server import tool_runtime, workspace
from server.db import deployment_store


def _seed(repo, state, sha, server_touched):
    with sqlite3.connect(deployment_store.DB_PATH) as conn:
        return conn.execute("""
            INSERT INTO deployments (
                repo, branch, base, state, source, ref_id, server_touched,
                before_sha, deployed_sha, detail, runtime_path, created_at, updated_at
            ) VALUES (?, 'private-branch', 'private-base', ?, 'private-source', 4, ?, ?, ?,
                      'private-detail https://secret@example.invalid/', '/private-runtime', 1, 2)
        """, (str(repo), state, server_touched, "a" * 40, sha)).lastrowid


def _run(project, args="{}"):
    tool = tool_runtime.adapter("project.deployment")
    with workspace.bound(project):
        return asyncio.run(tool.run(args, session_id="test:deployment"))


def test_deployment_reads_canonical_project_and_distinguishes_runtime(monkeypatch, tmp_path):
    parent = tmp_path / "owner-checkout"
    worktree = tmp_path / "linked-worktree"
    other = tmp_path / "different-project"
    for folder in (parent, worktree, other):
        folder.mkdir()
    db = tmp_path / "deployment.db"
    monkeypatch.setattr(deployment_store, "DB_PATH", db)
    deployment_store.init()
    _seed(parent, "live", "b" * 40, True)
    verified = _seed(parent, "push_failed", "c" * 40, True)
    merged = _seed(parent, "live", "d" * 40, False)
    active = _seed(parent, "verifying", "e" * 40, True)
    _seed(other, "live", "f" * 40, True)
    canonical = Mock(return_value=str(parent))
    monkeypatch.setattr(deployment_store, "canonical_repo", canonical)
    forbidden = Mock(side_effect=AssertionError("read cannot initialize or update ledger"))
    monkeypatch.setattr(deployment_store, "init", forbidden)
    monkeypatch.setattr(deployment_store, "update", forbidden)

    before = db.read_bytes()
    result = _run(worktree)
    assert result.status == "succeeded"
    assert result.data["latest_attempt"]["id"] == active
    assert result.data["active"]["state"] == "verifying"
    assert not result.data["active"]["runtime_verified"]
    assert result.data["last_live"]["id"] == merged
    assert result.data["last_live"]["deployed_sha"] == "d" * 40
    assert not result.data["last_live"]["runtime_verified"]
    assert result.data["last_verified_runtime"]["id"] == verified
    assert result.data["last_verified_runtime"]["state"] == "push_failed"
    assert result.data["last_verified_runtime"]["runtime_verified"]
    assert "private-" not in result.message and "secret" not in result.message
    assert db.read_bytes() == before
    forbidden.assert_not_called()
    canonical.assert_called_once_with(str(worktree))


def test_missing_ledger_is_empty_and_does_not_get_created(monkeypatch, tmp_path):
    db = tmp_path / "absent" / "deployment.db"
    monkeypatch.setattr(deployment_store, "DB_PATH", db)
    result = _run(tmp_path)
    assert result.status == "succeeded"
    assert result.data == {
        "project": tmp_path.name, "active": None, "last_live": None,
        "latest_attempt": None, "last_verified_runtime": None,
    }
    assert not db.parent.exists()


def test_explicit_project_uses_workspace_resolution_without_rebinding(monkeypatch, tmp_path):
    app = tmp_path / "app"
    service = tmp_path / "service"
    app.mkdir()
    service.mkdir()
    monkeypatch.setenv("PROJECTS_PARENT_DIR", str(tmp_path))
    lookup = Mock(return_value={"last_live": None})
    monkeypatch.setattr(deployment_store, "recorded_status", lookup)
    with workspace.bound(app):
        tool = tool_runtime.adapter("project.deployment")
        result = asyncio.run(tool.run(json.dumps({"project": "service"}), session_id="test:deployment"))
        assert workspace.active() == app
    assert result.status == "succeeded"
    lookup.assert_called_once_with(service)
