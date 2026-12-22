"""Exercise the production shell boundary with simulated model and tool calls."""
import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from server import config, fast_commands, prefs, tool_runtime
from server.db import agent_runs_store, store
from server.playbook_turn import PlaybookTurn
from server.skills import shell
from server.skills.base import SkillResult


def _run(monkeypatch, text, decisions, result=None, **kwargs):
    events = []

    async def event(frame):
        events.append(frame)

    provider = AsyncMock(side_effect=[json.dumps(d) for d in decisions])
    dispatch = AsyncMock(return_value=result or SkillResult("succeeded", "Observed."))
    monkeypatch.setattr(shell, "_haiku", provider)
    monkeypatch.setattr(tool_runtime, "execute", dispatch)
    monkeypatch.setattr(prefs, "is_skill_enabled", lambda _: True)
    from server.skills import discover
    discover()
    answer = asyncio.run(shell.ShellSkill().run(
        text, session_id="test:playbooks", on_event=event, **kwargs))
    trace = agent_runs_store.get(next(e["run_id"] for e in events if e["type"] == "run"))
    assert provider.await_count == len(decisions)
    return answer, trace, dispatch, provider


def call(name, args):
    return dict(action="call", tool=name, args=args)


def done(reply):
    return dict(action="done", reply=reply, response_kind="explanation")


def test_semantic_choice_is_guidance_only(monkeypatch):
    text = "Could you see where that overnight effort got stuck?"
    _, trace, dispatch, model = _run(monkeypatch, text, [
        call("playbook", "queue-inspect"), call("queue", "list"), done("No matching item.")])
    assert "queue-inspect:" in model.await_args_list[0].args[1]
    assert '<playbook name="queue-inspect">' in model.await_args_list[1].args[1]
    assert dispatch.await_count == 1
    assert trace["context"]["playbook"]["source"] == "model"
    assert [s["tool"] for s in trace["steps"]] == ["queue"]
    assert text not in json.dumps(trace["context"])


def test_playbook_read_is_bounded_and_never_executes(monkeypatch):
    _, trace, dispatch, _ = _run(monkeypatch, "What can you do here?", [
        call("playbook", "../../.env"), call("playbook", "queue-create")])
    assert trace["stop_reason"] == "playbook_blocked"
    assert not dispatch.called


@pytest.mark.parametrize("mode", ["off", "shadow", "live"])
def test_rollout_has_no_duplicate_execution(monkeypatch, mode):
    monkeypatch.setenv("GAJALA_PLAYBOOK_MODE", mode)
    decisions = [call("queue", "refine 42 confirm")]
    if mode == "live":
        decisions.append(call("queue", "show 42"))
    decisions.append(done("Inspected the job."))
    _, trace, dispatch, model = _run(monkeypatch, "What did you do here? I see no queue refined.", decisions)
    assert dispatch.await_count == 1
    assert dispatch.await_args.args[2] == ("show 42" if mode == "live" else "refine 42 confirm")
    assert ('<playbook name=' in model.await_args_list[0].args[1]) == (mode == "live")
    if mode == "off":
        assert "playbook" not in trace["context"]
    else:
        assert trace["context"]["playbook"]["guards"] == ["queue"]
        assert trace["context"]["playbook"]["mode"] == mode


def test_repeated_unsafe_decisions_stop_before_execution(monkeypatch):
    action = call("home", "switch fan off")
    _, trace, dispatch, _ = _run(monkeypatch, "Turn off the bedroom fan tomorrow.", [action, action])
    assert not dispatch.called
    assert trace["steps"] == []
    assert trace["context"]["playbook"]["outcome"] == "unverified"


def test_read_from_selected_quote_not_intervening_turn():
    prior = [dict(role="user", content="Check queue job 8")]
    quote = dict(role="assistant", content="OK", ancestors=[
        dict(role="user", content="Turn on the MBR fan")])
    assert PlaybookTurn.prepare("Turn it off daily at 6:30 am", prior, quote).name == "home-schedule"
    assert PlaybookTurn.prepare("What happened?", prior, quote).name != "queue-inspect"
    assert PlaybookTurn.prepare("Read my private diary", prior, None).instructions() == ""


def test_fast_player_has_no_model_or_literal_search(monkeypatch):
    monkeypatch.setenv("FAST_COMMANDS_ENABLED", "1")
    _, trace, dispatch, provider = _run(monkeypatch, "Play songs", [], phone_stream=True)
    assert dispatch.await_args.args[1:3] == ("device", "media play")
    assert not provider.called
    assert trace["steps"][0]["args"] == "media play"
    original = fast_commands.choose("play songs on spotify", phone_stream=True)
    assert original.args.endswith("on spotify")
    assert PlaybookTurn("live", "music-play").arguments(
        "play songs on spotify", "device", original.args) == original.args


@pytest.mark.parametrize("prompt,tool,args", [
    ("Is Claude available?", "auth", "status"),
    ("Can you log in to Claude CLI?", "auth", "claude"),
    ("Check why Gogon home is offline", "home", "status"),
    ("Is the update deployed?", "project.deployment", "{}"),
    ("Is task #72 still running?", "queue", "show 72"),
])
def test_premature_reply_uses_enabled_read_only_check(monkeypatch, prompt, tool, args):
    _, _, dispatch, _ = _run(monkeypatch, prompt, [
        done("I can't check this."), done("Here is the observed state.")])
    assert dispatch.await_count == 1
    assert dispatch.await_args.args[1:3] == (tool, args)


def test_failed_music_cannot_be_followed_by_automatic_replay(monkeypatch):
    answer, trace, dispatch, _ = _run(monkeypatch, "Play AR Rahman songs", [
        call("device", "play AR Rahman songs"), call("device", "play AR Rahman"),
        done("The song is now playing.")], SkillResult("failed", "Player opened search only."))
    assert dispatch.await_count == 1
    assert answer == "Player opened search only."
    assert trace["context"]["playbook"]["outcome"] == "failed"


def test_report_requires_existing_api_auth(monkeypatch):
    from server.main import app
    client = TestClient(app)
    url = "/api/assistant/playbooks/review"
    assert client.get(url).status_code == 401
    response = client.get(url, headers={"X-API-Token": config.API_TOKEN})
    assert response.status_code == 200
    assert response.json()["proposals"] == []
