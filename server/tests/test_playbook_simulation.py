"""Run real shell and skill adapters with simulated external services."""

import asyncio
import json
import time
from unittest.mock import AsyncMock, Mock

import pytest

from server import config, home_control, prefs, skills, workspace
from server.db import agent_runs_store, cli_sessions_store, night_queue_store
from server.skills import home, queue, sessions, shell


@pytest.fixture
def project(tmp_path, monkeypatch):
    current = tmp_path / "general"
    current.mkdir()
    monkeypatch.setenv("GAJALA_PLAYBOOK_MODE", "live")
    monkeypatch.setenv("PROJECTS_PARENT_DIR", str(tmp_path))
    monkeypatch.setattr(config, "WORKSPACE_DIR", current)
    monkeypatch.setattr(prefs, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(prefs, "is_skill_enabled", lambda name: name in {"home", "queue", "sessions"})
    monkeypatch.setattr(skills, "registry", {
        "home": home.HomeSkill(), "queue": queue.QueueSkill(), "sessions": sessions.SessionsSkill(),
    })
    return current


def _turn(monkeypatch, project, prompt, decisions, *, session_id="test:simulation"):
    ai = AsyncMock(side_effect=[json.dumps(decision) for decision in decisions])
    monkeypatch.setattr(shell, "_haiku", ai)
    events = []

    async def emit(event):
        events.append(event)

    async def go():
        with workspace.bound(project):
            reply = await shell.ShellSkill().run(prompt, session_id=session_id, on_event=emit)
            return reply, workspace.active()

    reply, ended_in = asyncio.run(go())
    assert ai.await_count == len(decisions)
    run_id = next(event["run_id"] for event in events if event["type"] == "run")
    run = agent_runs_store.get(run_id)
    status = next(event["status"] for event in events if event["type"] == "completion")
    return reply, ended_in, status, run


def _call(tool, args, **options):
    return {"action": "call", "tool": tool, "args": args, **options}


def _done(reply, kind="explanation"):
    return {"action": "done", "response_kind": kind, "reply": reply}


def test_two_home_devices_require_separate_read_confirmation(project, monkeypatch):
    devices = [
        {"id": "sw-kitchen", "name": "Kitchen light", "room": "Kitchen", "fan": False},
        {"id": "sw-hall", "name": "Hallway light", "room": "Hallway", "fan": False},
    ]
    writes = []

    async def fake_request(path, payload=None, *, method=None):
        if payload is None:
            if path == "/api/status":
                return {"connected": True, "updated_at": time.time(), "zones": ["synthetic"]}
            if path == "/api/switches":
                return {"available": True, "loaded": True, "switches": devices}
            assert path in {"/api/climate", "/api/garage", "/api/automations"}
            return {}
        assert path == "/api/switch" and method is None
        row = next(device for device in devices if device["id"] == payload["target"])
        writes.append(payload)
        confirmed = row["id"] == "sw-kitchen"
        return {"switches": [dict(row, on=payload["state"], state_confirmed=confirmed,
                                  observed_at=time.time() if confirmed else 0)]}

    monkeypatch.setattr(home_control, "request", fake_request)
    reply, _, status, run = _turn(
        monkeypatch, project, "Turn off the kitchen light and the hallway light.", [
            _call("home", "list"),
            _call("home", "switch sw-kitchen off"),
            _call("home", "switch sw-hall off"),
            _done("I turned both lights off.", "execution_report"),
        ])
    assert writes == [{"target": target, "state": False, "level": None}
                      for target in ("sw-kitchen", "sw-hall")]
    assert status == "unverified"
    assert "Kitchen light is off (device read confirmed)" in reply
    assert "Hallway light: off command acknowledged" in reply
    assert "matching device state is not verified" in reply
    assert [step["tool"] for step in run["steps"]] == ["home", "home", "home"]
    assert run["context"]["playbook"]["name"] == "home-switch"


def test_session_inspection_reads_transcript_and_continue_binds_exact_session(
        project, monkeypatch, tmp_path):
    target = tmp_path / "archived-project"
    target.mkdir()
    native_id = "4cbce6b5-aaaa-bbbb"
    sid = "test:simulation-session"
    log = tmp_path / "native.jsonl"
    log.write_text("\n".join(json.dumps(line) for line in [
        {"type": "user", "message": {"content": "Check the fixture"}},
        {"type": "assistant", "message": {
            "content": [{"type": "text", "text": "Fixture verification passed."}]}},
    ]), encoding="utf-8")
    monkeypatch.setattr(sessions, "_all_sessions", lambda: [{
        "engine": "claude", "id": native_id, "mtime": time.time(),
        "cwd": str(target), "preview": "Check the fixture", "path": str(log),
    }])

    _, ended_in, status, inspected = _turn(
        monkeypatch, project, "Show the latest update from session 4cbce6b5.", [
            _call("sessions", "continue 4cbce6b5"),
            _call("sessions", "show 4cbce6b5"),
            _done("The fixture verification passed."),
        ], session_id=sid)
    assert status == "completed"
    assert ended_in == project
    assert cli_sessions_store.conversation_get(sid, str(target), "claude") is None
    assert inspected["context"]["playbook"]["guards"] == ["sessions"]
    assert [step["args"] for step in inspected["steps"]] == ["show 4cbce6b5"]
    assert "Fixture verification passed." in inspected["steps"][0]["result"]

    _, ended_in, status, resumed = _turn(
        monkeypatch, project, "Continue session 4cbce6b5.", [
            _call("sessions", "continue 4cbce6b5"),
            _done("Continuing the archived-project session."),
        ], session_id=sid)
    assert status == "completed"
    assert ended_in == target
    assert cli_sessions_store.conversation_get(sid, str(target), "claude") == native_id
    assert [step["args"] for step in resumed["steps"]] == ["continue 4cbce6b5"]


def test_queue_status_reads_real_local_store_without_mutation(project, monkeypatch):
    from server import work_order_refiner

    job_id = night_queue_store.add(project=str(project), task="Synthetic task", spec={
        "title": "Synthetic task", "readiness": "refined", "outcome": "Test fixture",
        "plan": ["Verify fixture"], "policy": "Fixture data only",
        "acceptance": ["Fixture verified"], "test_handoff": "No external services",
    })
    before = night_queue_store.list_jobs()
    mutation = Mock(side_effect=AssertionError("queue status invoked a mutation"))
    for name in ("add", "update", "close", "reopen", "purge", "claim_next"):
        monkeypatch.setattr(night_queue_store, name, mutation)
    monkeypatch.setattr(queue, "_ship", mutation)
    monkeypatch.setattr(queue, "_backlog_add", mutation)
    monkeypatch.setattr(work_order_refiner, "refine_job", mutation)

    reply, ended_in, status, run = _turn(
        monkeypatch, project, "What is the Night Shift queue status?", [
            _call("queue", f"close {job_id} incorrect-close"),
            _call("queue", "status", final=True),
        ])
    assert ended_in == project
    assert status == "completed"
    assert "queued:  1 job(s)" in reply
    assert run["context"]["playbook"]["guards"] == ["queue"]
    assert [step["args"] for step in run["steps"]] == ["status"]
    mutation.assert_not_called()
    assert night_queue_store.list_jobs() == before
