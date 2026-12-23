"""Only synthesize short public answers. Audio and the API key stay out of traces."""
import asyncio
import base64
import io
import time
import wave
import httpx
from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from typing import Literal
from server import gemini_chat
from server.db import agent_runs_store

router = APIRouter()
MODEL = "gemini-3.8-flash-tts"
URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
STYLE = ("Natural Indian English, conversational male assistant from Hyderabad. "
         "Warm and understated, clear, brisk pace.")
_cooldown = 0.0
_gate = asyncio.Semaphore(2)


def payload(voice, text):
    return {"model": MODEL, "store": False,
            "input": [{"type": "user_input", "content": [{
                "type": "text", "text": text,
                "annotations": [{"type": "speech_metadata", "style": STYLE}],
            }]}], "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": voice}]}}


def key():
    path = gemini_chat.KEY_FILE
    if path.is_file() and not path.is_symlink() and not path.stat().st_mode & 0o077:
        return path.read_text().strip()


class SpeechRequest(BaseModel):
    voice: Literal["Orus", "Puck", "Charon"]
    run_id: str | None = Field(None, max_length=100)
    text: str = Field(min_length=1, max_length=600)


# Only these fixed phrases can enter the reusable cache.
FIXED = {"Flashlight on.", "Flashlight off.", "Playback is paused.",
         "Playback is playing.", "The track changed.", "I’m here. I got your message.",
         "Unna mava! I got your message."}
_cache = {}


def eligible(run, text):
    # Only a completed standalone answer already produced by Gemini. Never
    # send history, project, tool, diary, or follow-up content to a new provider.
    if not run or run.get("reply") != text or run.get("stop_reason") != "done":
        return False
    metrics = run["context"].get("routing_timings", {})
    return (not run["steps"] and run["brains"] == "gemini:" + gemini_chat.MODEL
            and metrics.get("gemini_status") == "answered"
            and not metrics.get("compact_fallback")
            and gemini_chat.public_text(text) and "https:" not in text.lower())


def audio_bytes(data):
    if data.get("status") != "completed":
        raise ValueError("Incomplete speech")
    part = data["steps"][-1]["content"][0]
    if part["mime_type"] != "audio/wav" or len(part["data"]) > 4_000_000:
        raise ValueError("Unexpected audio")
    raw = base64.b64decode(part["data"], validate=True)
    with wave.open(io.BytesIO(raw)) as stream:
        frames = stream.getnframes()
        if (stream.getnchannels() != 1 or stream.getsampwidth() != 2
                or stream.getframerate() != 24000 or not 2400 <= frames <= 24000 * 55
                or len(stream.readframes(frames)) != frames * 2):
            raise ValueError("Invalid speech")
    return raw


@router.post("/voice/speech")
async def speak(req: SpeechRequest):
    global _cooldown
    headers = {"Cache-Control": "no-store"}
    local = Response(status_code=204, headers=headers)
    pair = (req.voice, req.text)
    if pair in _cache:
        return Response(_cache[pair], media_type="audio/wav", headers=headers)
    if _cooldown > time.monotonic() or _gate.locked():
        return local
    try:
        if req.text not in FIXED and (not req.run_id or not eligible(
                agent_runs_store.get(req.run_id), req.text)):
            return local
        secret = key()
        if not secret:
            return local
        async with _gate, asyncio.timeout(7), httpx.AsyncClient(
                timeout=7, trust_env=False, follow_redirects=False) as client:
            response = await client.post(URL, headers={"x-goog-api-key": secret},
                                         json=payload(*pair))
            if response.status_code != 200:
                _cooldown = time.monotonic() + (300 if response.status_code == 429 else 30)
                return local
            audio = audio_bytes(response.json())
    except Exception:
        # A provider failure cannot interrupt the phone's local TTS path.
        _cooldown = time.monotonic() + 30
        return local
    if req.text in FIXED:
        _cache[pair] = audio
    return Response(audio, media_type="audio/wav", headers=headers)
