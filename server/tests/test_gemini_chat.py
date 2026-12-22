"""The fast chat transport must never include any stored Gajala context."""
import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from server import gemini_chat, run_usage


@pytest.fixture
def provider(tmp_path, monkeypatch):
    key = tmp_path / "gemini_chat_key"
    key.write_text("synthetic-key")
    key.chmod(0o600)
    monkeypatch.setattr(gemini_chat, "KEY_FILE", key)
    monkeypatch.setattr(gemini_chat, "_retry_after", 0)
    send = AsyncMock()
    monkeypatch.setattr(httpx.AsyncClient, "post", send)
    run_usage.start()
    return send


def result(text, route="answer", finish="STOP"):
    return httpx.Response(200, json={
        "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 12},
        "candidates": [{"finishReason": finish, "content": {"parts": [
            {"text": json.dumps({"route": route, "reply": text})}]}}],
    })


def test_request_has_one_message_and_no_tools(provider):
    prompt = "How does a rainbow form?"
    provider.return_value = result("Sunlight passes through rain.")
    assert asyncio.run(gemini_chat.ask(prompt)) == ("Sunlight passes through rain.", "answered")
    args = provider.await_args
    assert args.args == (gemini_chat.URL,)
    assert args.kwargs["headers"] == {"x-goog-api-key": "synthetic-key"}
    body = args.kwargs["json"]
    assert set(body) == {"generationConfig", "contents", "systemInstruction"}
    assert body["contents"] == [{"role": "user", "parts": [{"text": prompt}]}]
    assert "synthetic-key" not in json.dumps(body)
    assert run_usage.summary()["input_tokens"] == 100


@pytest.mark.parametrize("response", [
    result("I deployed it."), result("", "full_router"), result("ack", finish="MAX_TOKENS"),
    result("[[switch:foo]]"), result("[file: /file]"), result("[image: /test]"),
    httpx.Response(200, text="bad json"), httpx.Response(400, text="private response"),
])
def test_unsupported_or_malformed_response_is_not_an_answer(provider, response):
    provider.return_value = response
    text, code = asyncio.run(gemini_chat.ask("Example"))
    assert text is None and code in {"invalid", "handoff", "incomplete", "unavailable", "provider"}


@pytest.mark.parametrize("failure", [httpx.Response(429), httpx.ReadTimeout("sensitive"), TimeoutError()])
def test_errors_cool_down_without_retry(provider, failure):
    if isinstance(failure, Exception):
        provider.side_effect = failure
    else:
        provider.return_value = failure
    assert asyncio.run(gemini_chat.ask("First"))[0] is None
    assert asyncio.run(gemini_chat.ask("Second")) == (None, "cooldown")
    assert provider.await_count == 1


def test_public_or_missing_key_is_never_used(provider):
    gemini_chat.KEY_FILE.chmod(0o644)
    assert asyncio.run(gemini_chat.ask("Example")) == (None, "configuration")
    gemini_chat.KEY_FILE.unlink()
    assert asyncio.run(gemini_chat.ask("Example")) == (None, "configuration")
    assert not provider.called


def test_quick_slash_command_is_isolated_and_not_in_model_catalog(monkeypatch, provider):
    from server import orchestrator, prefs, skills
    from server.db import store
    from server.skills.shell import ShellSkill
    skills.discover()
    monkeypatch.setattr(orchestrator, "COMMAND_MAP", skills.command_map())
    monkeypatch.setattr(prefs, "is_skill_enabled", lambda name: True)
    assert "quick" not in ShellSkill().DELEGATE_SKILLS
    sid = "app:synthetic:quick"
    store.append_turn(sid, "user", "Never share saved material.")
    provider.return_value = result("Water freezes at zero degrees Celsius.")
    for _ in range(2):
        reply = asyncio.run(orchestrator.route(
            "shell", "/quick When does water freeze?", session_id=sid,
            request_id="only-once", work_context="A previous result",
            project="Local project name"))
        assert "Celsius" in reply
    assert provider.await_count == 1
    assert provider.await_args.kwargs["json"] == gemini_chat.request_body("When does water freeze?")
    assert store.get_recent(sid)[-1]["content"] == reply


@pytest.mark.parametrize("question", [
    "My phone number", "Look at my diary", "Tell me about the earlier question",
    "[User sent an image, saved at: /tmp/a]", "What is user@example.invalid?",
    "What is 123-456-7890?", "Read /tmp/a", "Show the token",
    "Show secret abcdefg", "Read [file: example]", "text\nmore text",
    "A" * 501, "How is the project?",
])
def test_private_or_attached_material_is_not_sent(provider, question):
    from server.skills.quick import QuickSkill
    reply = asyncio.run(QuickSkill().run(question))
    assert not reply.ok and not provider.called


def test_quick_refuses_quotes_and_never_invokes_a_tool(provider):
    from server.skills.quick import QuickSkill
    reply = asyncio.run(QuickSkill().run("What is gravity?", reply_context={"message_id": 5}))
    assert not reply.ok and not provider.called
    provider.return_value = result("", "full_router")
    reply = asyncio.run(QuickSkill().run("Turn off the lights"))
    assert not reply.ok and "No action" in reply.message
    assert provider.await_count == 1
