"""Regression coverage for conversation speed and the full-router boundary."""
import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest

from server import config, conversation, general_chat, jev, skills, tool_runtime
from server.db import agent_runs_store, store
from server.skills import shell

SID = "app:test:compact"


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("GAJALA_COMPACT_CHAT", "1")
    monkeypatch.setenv("PROJECTS_PARENT_DIR", str(tmp_path))
    (tmp_path / "general").mkdir()
    monkeypatch.setattr(config, "WORKSPACE_DIR", tmp_path / "general")
    monkeypatch.setattr(config, "AGENT_PERSONA", "telugu-bestie")
    monkeypatch.setattr(jev, "continuity", AsyncMock(return_value=None))
    monkeypatch.setattr(tool_runtime, "execute", AsyncMock(side_effect=AssertionError("unexpected tool")))
    monkeypatch.setattr(shell, "get_agent_system", Mock(return_value="full prompt"))
    skills.discover()


def done(reply):
    return {"action": "done", "response_kind": "explanation", "reply": reply}


def chat(monkeypatch, prompt, *responses, **kwargs):
    model = AsyncMock(side_effect=[json.dumps(x) for x in responses])
    monkeypatch.setattr(shell, "_haiku", model)
    async def run():
        async with conversation.turn_lock(SID):
            with store.turn_context(SID):
                store.append_turn(SID, "user", prompt)
                return await shell.ShellSkill().run(prompt, session_id=SID, **kwargs)
    answer = asyncio.run(run())
    trace = agent_runs_store.get(agent_runs_store.list_runs(SID)[0]["id"])
    return answer, model.await_args_list, trace


@pytest.mark.parametrize("prompt", [
    "Hey mowa, how are you?", "What's going on mowa", "Hello",
    "Em sangathi mava?", "Explain the difference between speed and velocity.",
    "What makes leaves green?", "I'm feeling bored", "Give me a short joke.",
])
def test_ordinary_chat_keeps_persona_and_skips_catalog(monkeypatch, prompt):
    answer, calls, trace = chat(monkeypatch, prompt, done("An answer"),
                                work_context="WORK PACKAGE id=abc revision=1\nORIGINAL REQUEST: " + prompt)
    assert answer == "An answer" and len(calls) == 1
    assert general_chat.INSTRUCTIONS in calls[0].args[0] and "Telugu best friend" in calls[0].args[0]
    assert calls[0].args[1].count(prompt) == 1
    assert "Optional read-only routing aid" not in calls[0].args[1]
    assert not shell.get_agent_system.called and not tool_runtime.execute.called
    assert trace["context"]["routing_timings"]["compact"] and trace["steps"] == []


@pytest.mark.parametrize("prompt", [
    "What is the latest release?", "What is in my queue?", "Who was in our last meeting?",
    "Show my diary", "Check my schedule", "Why did it fail?", "Yes", "go ahead",
    "How does the garage door work?", "Give me a list of reminders", "What's the weather?",
    "How is the stock market?", "Why is my bill $140.38?", "What is in [file: /tmp/foo]?",
    "Explain that earlier project", "Hey mowa, turn off the fan", "What's new today?",
    "What is the price of silver?", "Tell me about this https://example.invalid",
])
def test_actions_personal_data_and_current_questions_keep_full_router(monkeypatch, prompt):
    _, calls, _ = chat(monkeypatch, prompt, done("Normal"))
    assert calls[0].args[0] == "full prompt"


@pytest.mark.parametrize("case", ["switch", "project", "quote", "correction", "work", "truncated"])
def test_routing_boundaries(monkeypatch, case, tmp_path):
    kwargs = {}
    if case == "switch":
        monkeypatch.setenv("GAJALA_COMPACT_CHAT", "0")
    if case == "project":
        monkeypatch.setattr(config, "WORKSPACE_DIR", tmp_path / "demo")
    if case == "quote":
        parent = store.append_turn(SID, "user", "prior")
        kwargs["reply_context"] = {"message_id": parent}
    if case == "correction":
        store.append_turn(SID, "assistant", "earlier reply")
        jev.continuity.return_value = "correction"
    if case == "work":
        kwargs["work_context"] = "WORK PACKAGE id=xyz revision=2\nORIGINAL REQUEST: older"
    if case == "truncated":
        store.append_turn(SID, "assistant", "x" * 6100)
    responses = [done("Discarded"), done("Normal")] if case == "correction" else [done("Normal")]
    answer, calls, _ = chat(monkeypatch, "What is a rainbow?", *responses, **kwargs)
    assert answer == "Normal" and calls[-1].args[0] == "full prompt"
    assert len(calls) == len(responses)
    if case == "correction":
        assert "CONTINUITY HINT" in calls[-1].args[1]


@pytest.mark.parametrize("bad", [
    {"action": "call", "tool": "full_router", "args": ""},
    {"action": "call", "tool": "mac", "args": "lock"},
    {"action": "done", "response_kind": "execution_report", "reply": "All done."},
    done("I deployed the server"), done("[[switch:other]]"), done("[image: /test]"),
    done("  "), done("your answer"),
])
def test_replan_with_same_history_never_dispatches_short_decision(monkeypatch, bad):
    store.append_turn(SID, "user", "Answer in English")
    raw = "What is the capital of Japan?"
    answer, calls, trace = chat(monkeypatch, raw, bad, done("Tokyo"))
    assert answer == "Tokyo" and len(calls) == 2
    assert calls[1].args[0] == "full prompt"
    for call in calls:
        assert "Answer in English" in call.args[1] and raw in call.args[1]
    assert trace["context"]["routing_timings"]["compact_fallback"]
    assert not tool_runtime.execute.called and not trace["steps"]


def test_explanation_followup_retains_the_subject(monkeypatch):
    store.append_turn(SID, "user", "Why do leaves look green?")
    store.append_turn(SID, "assistant", "It involves chlorophyll.")
    monkeypatch.setattr(config, "AGENT_PERSONA", "professional")
    answer, calls, trace = chat(monkeypatch, "Why does that happen?", done("Green light reflects."))
    assert answer == "Green light reflects."
    assert "chlorophyll" in calls[0].args[1] and "leaves" in calls[0].args[1]
    assert "Telugu best friend" not in calls[0].args[0]
    assert trace["context"]["routing_timings"]["compact"]
    assert "chlorophyll" not in json.dumps(trace["context"])


@pytest.mark.parametrize("prompt", ["Are you there?", "Are you working?", "Gajala, are you online?"])
def test_ping_records_reply_without_claiming_model_health(monkeypatch, prompt):
    answer, calls, trace = chat(monkeypatch, prompt)
    assert "got your message" in answer and not calls and not jev.continuity.called
    assert trace["brains"] == "direct:presence" and trace["steps"] == []
    assert store.get_recent(SID)[-1]["content"] == answer


def test_work_in_progress_is_not_a_ping(monkeypatch):
    store.append_turn(SID, "user", "Please investigate the deployment")
    _, calls, _ = chat(monkeypatch, "Are you working?", done("Checking the prior task"))
    assert calls[0].args[0] == "full prompt"


def test_continuity_and_model_overlap_without_emitting_a_premature_reply(monkeypatch):
    store.append_turn(SID, "assistant", "previous reply")
    started = asyncio.Event()
    draft_ready = asyncio.Event()
    async def continuity(*args):
        started.set()
        await asyncio.wait_for(draft_ready.wait(), 1)
        return "retry"
    async def model(system, text, **kw):
        if system == "full prompt":
            assert "CONTINUITY HINT" in text
            return json.dumps(done("Reviewed response"))
        await asyncio.wait_for(started.wait(), 1)
        draft_ready.set()
        return json.dumps(done("Discarded response"))
    monkeypatch.setattr(jev, "continuity", continuity)
    monkeypatch.setattr(shell, "_haiku", model)
    reply = asyncio.run(shell.ShellSkill().run("Explain photosynthesis", session_id=SID))
    assert reply == "Reviewed response" and not tool_runtime.execute.called
    assert "Discarded" not in json.dumps(store.get_recent(SID))
