"""Integration checks for context retention across fast, narrow and full planning."""
import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from server import config, jev, prefs, run_usage, skills, tool_runtime
from server.db import agent_runs_store, store
from server.skills import shell
from server.skills.base import SkillResult

SID = "app:synthetic:scope"
ASK = "Would you switch the MBR fan to on?"
DEVICE = dict(id="mbr-fan", name="Mbr Fan", fan=True)
LIST = SkillResult("succeeded", "Mbr Fan", data={
    "switches": {"available": True, "loaded": True, "switches": [DEVICE]}})
ON = SkillResult("succeeded", "Mbr Fan is on (device read confirmed)", changed=True,
                 data={"device": dict(DEVICE, on=True, state_confirmed=True)})
CALL = dict(action="call", tool="home", args="switch mbr-fan on")
READ = dict(action="call", tool="home", args="list")
DONE = dict(action="done", reply="Verified answer", response_kind="explanation")


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    skills.discover()
    monkeypatch.setenv("GAJALA_PROGRESSIVE_CONTEXT", "1")
    monkeypatch.setenv("GAJALA_PLAYBOOK_MODE", "live")
    monkeypatch.setenv("PROJECTS_PARENT_DIR", str(tmp_path))
    monkeypatch.setattr(config, "WORKSPACE_DIR", tmp_path / "general")
    monkeypatch.setattr(prefs, "is_skill_enabled", lambda _: True)
    monkeypatch.setattr(jev, "continuity", AsyncMock(return_value=None))
    monkeypatch.setattr(tool_runtime, "execute", AsyncMock(side_effect=[LIST, ON]))
    store.append_turn(SID, "user", "Always reply in English. Use reference Iris-24.")
    store.append_turn(SID, "assistant", "I understand.")


def turn(monkeypatch, prompt, responses, **kwargs):
    answers = iter(responses)
    def provider(*args, **opts):
        run_usage.add("router", "test", input_tokens=10)
        return json.dumps(next(answers))
    model = AsyncMock(side_effect=provider)
    monkeypatch.setattr(shell, "_haiku", model)
    async def run():
        with store.turn_context(SID):
            store.append_turn(SID, "user", prompt)
            return await shell.ShellSkill().run(prompt, session_id=SID, **kwargs)
    reply = asyncio.run(run())
    trace = agent_runs_store.get(agent_runs_store.list_runs(SID)[0]["id"])
    return reply, model.await_args_list, trace


def test_only_home_catalog_and_verified_completion(monkeypatch):
    reply, calls, trace = turn(monkeypatch, ASK, [CALL])
    assert reply == ON.message and len(calls) == 1
    assert trace["context"]["routing_timings"]["receipt_reply"]
    for call in calls:
        system, message = call.args
        assert '- "home":' in system and '- "codex":' not in system
        assert "Iris-24" in message and message.count(ASK) == 1
    stats = trace["usage"]["calls"][-1]["prompt_chars"]
    assert stats["request"] == len(ASK) and stats["tools"] and stats["history"]
    assert stats["tool_results"] > 0 and "Iris-24" not in json.dumps(stats)


def test_expansion_preserves_original_context_and_no_extra_write(monkeypatch):
    reply, calls, trace = turn(monkeypatch, ASK, [
        dict(action="call", tool="mac", args="sleep"), CALL, DONE])
    assert trace["context"]["routing_timings"]["scope_expanded"]
    assert [c.args[1] for c in tool_runtime.execute.await_args_list] == ["home", "home"]
    assert '- "codex":' in calls[1].args[0]
    assert "Iris-24" in calls[1].args[1] and "Mbr Fan" in calls[1].args[1]


@pytest.mark.parametrize("case", ["off", "retry", "work", "quote", "mixed"])
def test_contextual_requests_keep_full_tool_catalog(monkeypatch, case):
    kwargs = {}
    prompt = ASK
    if case == "off":
        monkeypatch.setenv("GAJALA_PROGRESSIVE_CONTEXT", "0")
    if case == "retry":
        jev.continuity.return_value = "retry"
    if case == "work":
        kwargs["work_context"] = "WORK PACKAGE id=x revision=2\nPREVIOUS RESULT: unresolved"
    if case == "quote":
        kwargs["reply_context"] = {"message_id": store.get_recent(SID)[0]["id"]}
    if case == "mixed":
        prompt = "Turn on the MBR fan and the hall lights"
    _, calls, trace = turn(monkeypatch, prompt, [READ, CALL, DONE], **kwargs)
    assert '- "codex":' in calls[0].args[0] and 'Iris-24' in calls[0].args[1]
    assert "tool_scope" not in trace["context"]["routing_timings"]


def test_unverified_write_never_causes_a_replay(monkeypatch):
    tool_runtime.execute.side_effect = [LIST, SkillResult("unverified", "No fresh confirmation")]
    reply, calls, trace = turn(monkeypatch, ASK, [CALL])
    assert reply == "No fresh confirmation"
    assert len(calls) == 1 and tool_runtime.execute.await_count == 2
    assert trace["stop_reason"] == "unverified"


@pytest.mark.parametrize("args", ["switch mbr-fan off", "switch hall-fan on", "garage open"])
def test_scope_cannot_select_another_target_or_state(args):
    from server.routing_scope import accepts
    steps = [dict(tool="home", status="succeeded", structured=LIST.as_dict())]
    assert not accepts("home", dict(CALL, args=args), ASK, steps)


def test_compact_draft_escalation_restores_every_source(monkeypatch):
    for i in range(10):
        store.append_turn(SID, "user", f"Describe valley {i}.")
        store.append_turn(SID, "assistant", f"Synthetic scene {i}")
    prompt = "Explain photosynthesis in one sentence."
    _, calls, trace = turn(monkeypatch, prompt, [dict(action="call", tool="full_router", args=""), DONE])
    assert "Synthetic scene 1" not in calls[0].args[1]
    assert "Synthetic scene 1" in calls[1].args[1]
    assert all("Iris-24" in c.args[1] for c in calls)
    assert trace["context"]["routing_timings"]["context_chars_saved"] > 0
    assert any(row["content"] == "Synthetic scene 1" for row in store.get_recent(SID, 30))
