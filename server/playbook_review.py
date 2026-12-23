"""Read recent routing telemetry and produce aggregate proposals for human review."""

import json
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field

from server.db import agent_runs_store

_MODES = ("live", "shadow")
_SOURCES = frozenset({"local", "model", "none"})
_OUTCOMES = frozenset({"completed", "failed", "unverified", "waiting_for_user", "blocked"})
_UNSUCCESSFUL = frozenset({"failed", "unverified"})
# Model decisions and trace labels can contain arbitrary text. Only application
# tool identifiers can be published, even when an unknown label looks like a slug.
_PUBLIC_TOOLS = frozenset({
    "antigravity", "auth", "build", "claude", "codex", "context", "device",
    "errors", "filemanager", "firebase", "fix", "home", "mac", "memory", "model",
    "notes", "phone", "ports", "projects", "queue", "qwen", "reminders",
    "research", "sessions", "sysmon", "trade", "usage", "context.read_file",
    "context.read_message", "context.search", "project.inspect", "project.deployment",
})


@dataclass
class _Counts:
    observations: int = 0
    corrections: int = 0
    unattributed_corrections: int = 0
    sources: Counter = field(default_factory=Counter)
    outcomes: Counter = field(default_factory=Counter)
    first_tools: Counter = field(default_factory=Counter)
    blocked_tools: Counter = field(default_factory=Counter)
    failed_tools: Counter = field(default_factory=Counter)

    def record(self, source, outcome, first_tool, guards, failed_tool):
        self.observations += 1
        self.sources[source] += 1
        self.outcomes[outcome] += 1
        self.first_tools[first_tool] += 1
        self.blocked_tools.update(guards)
        if outcome in _UNSUCCESSFUL and failed_tool:
            self.failed_tools[failed_tool] += 1

    def summary(self) -> dict:
        return {key: dict(sorted(value.items())) if isinstance(value, Counter) else value
                for key, value in vars(self).items()}


def _label(value, allowed, fallback="unknown"):
    return value if isinstance(value, str) and value in allowed else fallback


def _rows(limit: int) -> list[sqlite3.Row]:
    path = agent_runs_store.DB_PATH
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        if not any(col["name"] == "context" for col in conn.execute("PRAGMA table_info(runs)")):
            return []
        return conn.execute("""
            WITH recent AS (
                SELECT id, rowid, session_id, context, started_at, ended_at FROM runs
                ORDER BY started_at DESC, rowid DESC LIMIT ?
            )
            SELECT session_id, context, ended_at IS NOT NULL AS finished,
                EXISTS (SELECT 1 FROM run_steps WHERE run_id = recent.id AND tool = 'diary') AS diary,
                (SELECT tool FROM run_steps WHERE run_id = recent.id
                 ORDER BY idx, id LIMIT 1) AS first_tool,
                (SELECT tool FROM run_steps WHERE run_id = recent.id AND ok = 0 AND charged = 1
                 ORDER BY idx, id LIMIT 1) AS failed_tool
            FROM recent ORDER BY started_at, rowid
        """, (limit,)).fetchall()


def _routing(context: str | None) -> dict:
    try:
        data = json.loads(context or "{}")
    except (ValueError, TypeError, RecursionError):
        return {}
    routing = data.get("playbook") if isinstance(data, dict) else None
    return routing if isinstance(routing, dict) else {}


def _proposals(mode: str, name: str, counts: _Counts) -> list[dict]:
    proposals = []
    unverified_or_failed = sum(counts.outcomes[outcome] for outcome in _UNSUCCESSFUL)
    if unverified_or_failed >= 2:
        tool = max(sorted(counts.failed_tools), key=counts.failed_tools.get, default=None)
        proposals.append({
            "type": "repeated_failure", "observations": unverified_or_failed,
            "tool": tool,
            "suggestion": "Review the failing tool's input and the playbook's completion checks."
            if tool else "Review the playbook's routing, prerequisites and completion checks.",
        })
    for tool, observations in sorted(counts.blocked_tools.items()):
        proposals.append({
            "type": "blocked_decision", "observations": observations, "tool": tool,
            "suggestion": "Review why this tool was selected and what verified next step the playbook should take after a block.",
        })
    if counts.corrections:
        proposals.append({
            "type": "user_correction", "observations": counts.corrections, "tool": None,
            "suggestion": "Review whether the playbook needs clearer scope, continuity or handoff guidance.",
        })
    return [dict(proposal, mode=mode, playbook=name, status="proposed") for proposal in proposals]


def build_report(limit: int = 200) -> dict:
    """Summarize the bounded trace window without disclosing individual turns."""
    from server.playbooks import names

    limit = max(1, min(limit, agent_runs_store.MAX_RUNS))
    approved = frozenset(names())
    totals = {mode: _Counts() for mode in _MODES}
    playbooks: dict[str, dict[str, _Counts]] = {mode: {} for mode in _MODES}
    previous: dict[str, _Counts] = {}
    runs_scanned = 0
    automation = {route: Counter() for route in ("direct", "router", "context")}

    # Oldest first, so a correction can refer only to an earlier named turn in
    # its own conversation, and is attributed to the earlier turn's mode.
    for row in _rows(limit):
        session = row["session_id"]
        routing = _routing(row["context"])
        guards = routing.get("guards")
        guards = guards if isinstance(guards, list) else []
        if row["diary"] or routing.get("name") == "diary" or "diary" in guards:
            previous.pop(session, None)
            continue
        runs_scanned += 1
        mode = _label(routing.get("mode"), _MODES, None)
        if not row["finished"]:
            continue
        try:
            metrics = json.loads(row["context"]).get("routing_timings", {})
            route, tool = metrics.get("automation_route"), metrics.get("automation_tool")
            if route in automation and tool in {"home", "mac", "device", "phone"}:
                automation[route][tool] += 1
        except (TypeError, ValueError, AttributeError, RecursionError):
            pass
        if not mode:
            previous.pop(session, None)
            continue
        name = _label(routing.get("name"), approved, None)
        source = _label(routing.get("source"), _SOURCES)
        outcome = _label(routing.get("outcome"), _OUTCOMES)
        first = _label(row["first_tool"], _PUBLIC_TOOLS) if row["first_tool"] else "none"
        failed = _label(row["failed_tool"], _PUBLIC_TOOLS) if row["failed_tool"] else None
        blocked = {_label(tool, _PUBLIC_TOOLS) for tool in guards if isinstance(tool, str)}
        counts = totals[mode]
        counts.record(source, outcome, first, blocked, failed)
        prior = previous.get(session) if session else None
        correction = routing.get("correction") is True
        if correction:
            counts.corrections += 1
            if prior is None:
                counts.unattributed_corrections += 1
            else:
                prior.corrections += 1

        if name:
            if name not in playbooks[mode]:
                playbooks[mode][name] = _Counts()
            named = playbooks[mode][name]
            named.record(source, outcome, first, blocked, failed)
            if session:
                previous[session] = named
        elif not correction:
            previous.pop(session, None)

    return {
        "limit": limit,
        "runs_scanned": runs_scanned,
        "automation": {route: dict(counts) for route, counts in automation.items()},
        "modes": {
            mode: dict(totals[mode].summary(), playbooks={
                name: counts.summary() for name, counts in sorted(playbooks[mode].items())
            })
            for mode in _MODES
        },
        "proposals": [
            proposal for mode in _MODES for name, counts in sorted(playbooks[mode].items())
            for proposal in _proposals(mode, name, counts)
        ],
    }
