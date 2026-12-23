import asyncio
import base64
import io
import wave
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import ValidationError
from server import reply_speech as speech


@pytest.fixture
def synth(monkeypatch):
    raw = io.BytesIO()
    with wave.open(raw, "wb") as stream:
        stream.setparams((1, 2, 24000, 0, "NONE", "NONE"))
        stream.writeframes(bytes(12000))
    result = {"status": "completed", "steps": [{"content": [{
        "mime_type": "audio/wav", "data": base64.b64encode(raw.getvalue()).decode()}]}]}
    monkeypatch.setattr(speech, "_cache", {})
    monkeypatch.setattr(speech, "_cooldown", 0)
    monkeypatch.setattr(speech, "key", lambda: "test")
    post = AsyncMock(return_value=httpx.Response(200, json=result))
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    return post


def call(text="Flashlight on.", voice="Orus", run_id=None):
    return asyncio.run(speech.speak(speech.SpeechRequest(voice=voice, text=text, run_id=run_id)))


def test_fixed_phrase_cache_and_distinct_voices(synth):
    for voice in ("Orus", "Charon", "Puck"):
        assert call(voice=voice).body.startswith(b"RIFF")
        assert call(voice=voice).status_code == 200
        payload = synth.await_args.kwargs["json"]
        assert payload["generation_config"]["speech_config"] == [{"voice": voice}]
        assert payload["input"][0]["content"][0]["text"] == "Flashlight on."
        assert payload["store"] is False
    assert synth.await_count == 3
    with pytest.raises(ValidationError):
        call(voice="Other")


def test_private_or_mismatched_run_stays_local(monkeypatch, synth):
    text = "A rainbow forms when light bends."
    run = dict(reply=text, brains="gemini:" + speech.gemini_chat.MODEL, steps=[],
               stop_reason="done", context={"routing_timings": {"gemini_status": "answered"}})
    monkeypatch.setattr(speech.agent_runs_store, "get", lambda _: run)
    assert call("Call PSS?").status_code == 204
    assert call("Different reply", run_id="x").status_code == 204
    for change in (dict(brains="codex"), dict(steps=[{}]), dict(stop_reason="error"),
                   dict(context={}), dict(reply="Your password is secret")):
        old = run.copy()
        run.update(change)
        assert call(run["reply"], run_id="x").status_code == 204
        run.update(old)
    synth.assert_not_called()
    assert call(text, run_id="x").status_code == 200
    assert not speech._cache


@pytest.mark.parametrize("failure", [429, 503, 200, None])
def test_provider_failure_uses_local_and_cools_down(synth, failure):
    if failure:
        synth.return_value = httpx.Response(failure, json={"status": "incomplete"})
    else:
        synth.side_effect = httpx.ReadTimeout("timeout")
    assert call().status_code == 204
    assert call().status_code == 204
    assert synth.await_count == 1
