"""Exercise automatic routing with synthetic HTTP and Codex providers."""
import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from server import codex_router, config, conversation, gemini_chat, jev, prefs, skills, tool_runtime
from server.db import agent_runs_store, store
from server.skills import shell

SID = "app:synthetic:auto"
QUESTION = "What causes a rainbow?"


def response(reply, route="answer"):
    return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {"parts": [
        {"text": json.dumps({"route": route, "reply": reply})}]}}]})


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    for flag in ("GAJALA_COMPACT_CHAT", "GAJALA_GEMINI_CHAT"):
        monkeypatch.setenv(flag, "1")
    monkeypatch.setenv("PROJECTS_PARENT_DIR", str(tmp_path))
    (tmp_path / "general").mkdir()
    monkeypatch.setattr(config, "WORKSPACE_DIR", tmp_path / "general")
    monkeypatch.setattr(config, "SHELL_LLM_PROVIDER", "codex")
    monkeypatch.setattr(prefs, "is_skill_enabled", lambda name: True)
    monkeypatch.setattr(jev, "continuity", AsyncMock(return_value=None))
    monkeypatch.setattr(tool_runtime, "execute", AsyncMock(side_effect=AssertionError("unexpected tool")))
    monkeypatch.setattr(shell, "get_agent_system", lambda: "full router")
    skills.discover()
    gemini_chat.KEY_FILE.write_text("syn-key")
    gemini_chat.KEY_FILE.chmod(0o600)
    monkeypatch.setattr(httpx.AsyncClient, "post", AsyncMock(return_value=response("Raindrops refract light.")))
    monkeypatch.setattr(codex_router, "decide", AsyncMock(return_value=json.dumps(
        {"action": "done", "response_kind": "explanation", "reply": "Codex answer"})))


def chat(prompt=QUESTION, **kwargs):
    async def run():
        async with conversation.turn_lock(SID):
            with store.turn_context(SID):
                store.append_turn(SID, "user", prompt)
                return await shell.ShellSkill().run(prompt, session_id=SID, **kwargs)
    answer = asyncio.run(run())
    trace = agent_runs_store.get(agent_runs_store.list_runs(SID)[0]["id"])
    assert not tool_runtime.execute.called and not trace["steps"]
    return answer, trace


@pytest.mark.parametrize("question", [
    QUESTION, "How does gravity work?", "Explain photosynthesis", "Tell me about Saturn",
    "How many moons did Galileo discover?", "Who wrote Pride and Prejudice?",
])
def test_standalone_only_then_followup(question):
    store.append_turn(SID, "user", "Private older discussion.")
    jev.continuity.return_value = "new_task"
    answer, trace = chat(question, work_context="WORK PACKAGE id=test revision=1\nORIGINAL REQUEST: " + question)
    assert answer == "Raindrops refract light." and not codex_router.decide.called
    assert httpx.AsyncClient.post.await_args.kwargs["json"] == gemini_chat.request_body(question)
    assert trace["brains"] == "gemini:" + gemini_chat.MODEL
    assert trace["context"]["routing_timings"]["gemini_status"] == "answered"
    assert "syn-key" not in json.dumps(trace)
    answer, _ = chat("Why does that happen?")
    assert answer == "Codex answer" and httpx.AsyncClient.post.await_count == 1
    assert "Raindrops refract light" in codex_router.decide.await_args.args[1]


@pytest.mark.parametrize("prompt", [
    "Why do they glow?", "What is the difference?", "Explain in detail", "Tell me more",
    "Can you explain this?", "What's my battery?", "Explain the function in Python",
    "What is the latest cricket score?", "What is the status of our project?",
    "What is the password?", "Why am I tired?", "What is confidential data?",
    "What is a good salary?", "What is 123-456-7890?", "What is alice@example.invalid?",
    "What is in [file: /tmp/chat]?", "What is a private bank?", "Explain the API key",
    "What is causing the error?", "What's going on mowa", "How are you?",
    "Explain in Telugu", "Describe the issue", "Explain example 2", "What is the problem?",
])
def test_non_standalone_and_sensitive_inputs_stay_on_codex(prompt):
    store.append_turn(SID, "user", "What makes fireflies glow?")
    answer, _ = chat(prompt)
    assert answer == "Codex answer" and not httpx.AsyncClient.post.called


@pytest.mark.parametrize("case", ["disabled", "missing_key", "project", "quote", "work", "skill",
                                   "continuation", "retry", "correction", "truncated"])
def test_guard_before_transmission(case, monkeypatch, tmp_path):
    parent = store.append_turn(SID, "user", "Previous message")
    opts = {}
    if case == "disabled":
        monkeypatch.setenv("GAJALA_GEMINI_CHAT", "0")
    elif case == "missing_key":
        gemini_chat.KEY_FILE.unlink()
    elif case == "project":
        monkeypatch.setattr(config, "WORKSPACE_DIR", tmp_path / "demo")
    elif case == "quote":
        opts["reply_context"] = {"message_id": parent}
    elif case == "work":
        opts["work_context"] = "WORK PACKAGE id=test revision=2\n"
    elif case == "skill":
        monkeypatch.setattr(prefs, "is_skill_enabled", lambda name: name != "quick")
    elif case == "truncated":
        store.append_turn(SID, "assistant", "x" * 6100)
    else:
        jev.continuity.return_value = case
    answer, _ = chat(**opts)
    assert answer == "Codex answer" and not httpx.AsyncClient.post.called
    assert "Previous message" in codex_router.decide.await_args.args[1]


@pytest.mark.parametrize("failure, reason", [
    (httpx.Response(429, text="sensitive"), "quota"), (httpx.Response(503), "provider"),
    (httpx.ReadTimeout("sensitive"), "unavailable"), (response("[[switch:demo]]"), "invalid"),
    (response("lock", "full_router"), "handoff"),
])
def test_codex_fallback_with_context_and_reason(failure, reason):
    store.append_turn(SID, "user", "Previous message")
    send = httpx.AsyncClient.post
    if isinstance(failure, Exception):
        send.side_effect = failure
    else:
        send.return_value = failure
    answer, trace = chat()
    assert answer == "Codex answer" and send.await_count == codex_router.decide.await_count == 1
    assert trace["context"]["fallback_reason"] == "gemini:" + reason
    assert " -> codex:" in trace["brains"] and "sensitive" not in json.dumps(trace)
    system, message, *_ = codex_router.decide.await_args.args
    assert "Previous message" in message and message.count(QUESTION) == 1
    assert (system == "full router") == (reason == "handoff")
    if reason == "quota":
        answer, trace = chat("What makes leaves green?")
        assert answer == "Codex answer" and send.await_count == 1
        assert trace["context"]["fallback_reason"] == "gemini:cooldown"
        gemini_chat._retry_after = 0
        send.return_value = response("Recovered")
        assert chat("How does a rainbow form?")[0] == "Recovered"


@pytest.mark.parametrize("hint", ["continuation", "correction", "retry", None])
def test_contextual_question_only_needs_one_codex_call(hint):
    chat()
    jev.continuity.return_value = hint
    answer, trace = chat("Why does that happen? Explain in one sentence.")
    assert answer == "Codex answer"
    assert httpx.AsyncClient.post.await_count == codex_router.decide.await_count == 1
    assert trace["context"]["routing_timings"]["model_calls"] == 1
    system, message, *_ = codex_router.decide.await_args.args
    assert "Raindrops refract light." in message
    if hint:
        assert system == "full router" and "CONTINUITY HINT" in message


def test_explicit_quick_fallback_is_also_isolated():
    from server.skills.quick import QuickSkill
    store.append_turn(SID, "user", "Previous message")
    httpx.AsyncClient.post.return_value = httpx.Response(429)
    reply = asyncio.run(QuickSkill().run(QUESTION, session_id=SID))
    assert reply.ok and reply.message == "Codex answer"
    assert codex_router.decide.await_args.args[1] == "NEW USER MESSAGE:\n" + QUESTION
    codex_router.decide.return_value = json.dumps({"action": "call", "tool": "mac", "args": "lock"})
    assert not asyncio.run(QuickSkill().run(QUESTION)).ok
    assert not tool_runtime.execute.called
