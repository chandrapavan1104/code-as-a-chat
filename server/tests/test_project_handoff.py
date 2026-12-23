"""Exercise the real shell, context assembly and operation receipts with fake agents."""
import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from server import prefs, skills, workspace, jev
from server.db import agent_runs_store, store
from server.skills import shell
from server.skills.base import SkillResult

SID = "app:synthetic::sample"
QUERY = 'check how much tokens the last query consumed, the query was "start mbr fan"'


@pytest.fixture
def chat(tmp_path, monkeypatch):
    skills.discover()
    monkeypatch.setattr(prefs, "STATE_FILE", tmp_path / "prefs.json")
    monkeypatch.setattr(prefs, "is_skill_enabled", lambda _: True)
    monkeypatch.setattr(jev, "continuity", AsyncMock(return_value=None))
    router = AsyncMock(return_value=json.dumps({"action":"done","reply":"I cannot retrieve it"}))
    monkeypatch.setattr(shell, "_haiku", router)
    agents = {}
    for backend in ("claude", "codex", "antigravity", "qwen", "home", "notes"):
        agents[backend] = AsyncMock(return_value="backend response")
        monkeypatch.setattr(skills.get_skill(backend), "run", agents[backend])
    store.append_turn(SID, "user", "Use label Iris-24.")
    store.append_turn(SID, "assistant", "Understood.")
    store.append_turn(SID, "user", "Correction, use Iris-25 instead.")
    with workspace.bound(tmp_path / "sample"):
        prefs.set_coding_engine("codex")
        yield router, agents


def turn(text, **options):
    async def run():
        with store.turn_context(SID):
            store.append_turn(SID, "user", text)
            return await shell.ShellSkill().run(text, session_id=SID, **options)
    return asyncio.run(run())


@pytest.mark.parametrize("engine,backend", [
    ("claude","claude"), ("codex","codex"), ("gemini","antigravity"),
    ("qwen","qwen"), ("auto","claude")])
def test_unmatched_project_chat(chat, engine, backend):
    router, agents = chat
    prefs.set_coding_engine(engine)
    question = "What do you think?\nKeep my exact wording — пожалуйста."
    quote_id = store.append_turn(SID, "assistant", "quoted idea")
    answer = turn(question, reply_context={"message_id": quote_id},
                  work_context="DURABLE CONSTRAINT", request_id="r1")
    assert answer == "backend response"
    call = agents[backend].await_args
    text = call.args[0]
    assert text.endswith(question) and text.count(question) == 1
    assert all(part in text for part in ("Iris-25", "quoted idea", "DURABLE CONSTRAINT"))
    assert "<resolved_context>" in text and "cannot retrieve" not in text
    assert call.kwargs["session_id"] == SID and call.kwargs["context_included"]
    assert router.await_count == 1
    trace = agent_runs_store.get(agent_runs_store.list_runs(SID)[0]["id"])
    assert trace["steps"][0]["args"] == question
    assert trace["context"]["routing_timings"]["project_backend"] == backend


def test_historical_measurement_is_not_an_action(chat, monkeypatch):
    router, agents = chat
    monkeypatch.setenv("FAST_COMMANDS_ENABLED", "1")
    assert turn(QUERY) == "backend response"
    router.assert_not_called()
    agents["home"].assert_not_called()
    assert agents["codex"].await_args.args[0].endswith(QUERY)


@pytest.mark.parametrize("tool", ["unknown_skill","claude"])
def test_router_cannot_replace_pin_or_rewrite_prompt(chat, tool):
    router, agents = chat
    router.return_value = json.dumps(dict(action="call",tool=tool,args="paraphrase"))
    assert turn("Check the parser") == "backend response"
    assert "paraphrase" not in agents["codex"].await_args.args[0]
    agents["claude"].assert_not_called()


def test_specialist_result_does_not_trigger_another_agent(chat):
    router, agents = chat
    router.side_effect = [json.dumps(dict(action="call",tool="notes",args="list")),
                          json.dumps(dict(action="done",reply="Notes listed."))]
    turn("Show my notes")
    agents["notes"].assert_awaited_once()
    agents["codex"].assert_not_called()


def test_no_replay_or_rewrite_on_timeout(chat):
    router, agents = chat
    agents["codex"].return_value = SkillResult("unverified", "Timed out, outcome uncertain.")
    assert turn("Check the parser") == "Timed out, outcome uncertain."
    agents["codex"].assert_awaited_once()
    assert router.await_count == 1


def test_general_and_private_are_not_project_fallbacks(chat, tmp_path):
    router, agents = chat
    with workspace.bound(tmp_path / "general"):
        turn("Check the parser")
    turn("Read my diary")
    for agent in agents.values():
        agent.assert_not_called()


def test_disabled_pin_does_not_switch_providers(chat, monkeypatch):
    router, agents = chat
    monkeypatch.setattr(prefs,"is_skill_enabled",lambda name: name != "codex")
    assert "disabled" in turn("Check the parser")
    for agent in agents.values():
        agent.assert_not_called()


def test_independent_chat_requires_matching_selection(chat):
    from server import project_handoff
    assert project_handoff.project_chat("app:install:chat:id", "sample")
    assert not project_handoff.project_chat("app:install:chat:id", None)
    assert not project_handoff.project_chat("app:install::missing", None)
    assert not project_handoff.project_chat(SID, "other")


def test_selected_model_and_session_survive_followup(chat, monkeypatch):
    from server.skills.claude_code import ClaudeCodeSkill
    from server import config
    agent = ClaudeCodeSkill()
    monkeypatch.setitem(skills.registry, "claude", agent)
    monkeypatch.setattr("shutil.which", lambda name: "/fake/" + name)
    monkeypatch.setattr(config, "CONTEXT_AUTO_SYNC", False)
    spawn = AsyncMock(return_value=(0, json.dumps({"session_id":"native-test", "result":"Aster-57"}), ""))
    monkeypatch.setattr(agent, "_spawn", spawn)
    prefs.set_coding_engine("claude")
    prefs.set_coding_model("claude", "test-model")
    assert turn("Remember Aster-57") == "Aster-57"
    assert turn("What was my previous label?") == "Aster-57"
    cmd, path = spawn.await_args.args
    assert path == str(workspace.active())
    assert cmd[cmd.index("--model")+1] == "test-model"
    assert cmd[cmd.index("--resume")+1] == "native-test"
    message = cmd[cmd.index("-p")+1]
    assert message.count("What was my previous label?") == 1 and "Aster-57" in message


def test_explicit_skill_and_fast_path_win_in_project(chat, monkeypatch):
    router, agents = chat
    monkeypatch.setenv("FAST_COMMANDS_ENABLED", "1")
    lookup = AsyncMock(return_value=SkillResult("succeeded", "No reminders"))
    monkeypatch.setattr(skills.get_skill("reminders"), "run", lookup)
    turn("Show me my reminders")
    lookup.assert_awaited_once()
    router.assert_not_called()
    agents["codex"].assert_not_called()
