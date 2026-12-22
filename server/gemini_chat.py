"""Gemini Flash-Lite transport. Only one standalone question can be supplied."""
import asyncio
import json
import os
from pathlib import Path
import re
import time

import httpx

MODEL = "gemini-3.1-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
INSTRUCTIONS = """You are Gajala. Give a brief, friendly response to conversation
or stable knowledge. Respond in the user's language, using a natural mix of
Telugu in English script and English if they use it. Set route to 'full_router'
for tool requests, current information, user-specific data or actions, leaving
reply empty. Do not claim to have performed actions or observed live state."""
SCHEMA = {
    "type": "object",
    "properties": {
        "route": {"type": "string", "enum": ["answer", "full_router"]},
        "reply": {"type": "string"},
    },
    "required": ["route", "reply"],
}

KEY_FILE = Path.home() / ".codeasachat" / "gemini_chat_key"
_retry_after = 0.0


def public_text(question):
    """Reject common identifiers and signs of private or attached context."""
    return not re.search(
        r"[\n\r\[\]{}<>/@\x60\\$]|(?:\d[\s().+-]*){7}|[A-Za-z0-9_-]{28,}|"
        r"\b(?:private|personal|secret|password|address|email|diary|credential|"
        r"account|token|api[ _-]?key|passcode|my|mine|our|previous|earlier|above|"
        r"attachment|file|project|session|again|remember|that one|confidential|"
        r"pin|otp|ssn|passport|aadhaar|salary|income|debt|bank|card number|"
        r"diagnos\w*|symptoms?|medications?|patient|insurance|contact\w*|"
        r"keys?|bearer|username|login|auth\w*|messages?|transcript\w*)\b", question, re.I)


_CONTEXTUAL = re.compile(
    r"\b(?:i|me|mine|we|us|ours|you|yours|he|him|his|she|her|hers|"
    r"this|that|these|those|there|it|its|they|them|their|theirs|"
    r"same|another|more|other|next|first one|second one|former|latter|"
    r"before|afterwards|above|below|also|just|instead|too|further|"
    r"response|reply|said|mentioned|discussion|conversation|follow.up|"
    r"mistake|issue|problem|failure|option|suggestion|example \d+|"
    r"attached|uploaded|document|image|photo|screenshot|link|data|"
    r"company|client|customer|employee|team|meeting|office|home|family|"
    r"local|location|nearby|president|minister|ceo|winner|version|release|"
    r"script|terminal|git|github|api|python|javascript|sql|function|"
    r"program\w*|coding|server|database|command|config\w*|stack trace)\b"
)


def standalone(question: str) -> bool:
    """A second, narrower gate after general_chat.eligible and before network I/O."""
    if os.getenv("GAJALA_GEMINI_CHAT", "0").lower() not in {"1", "true", "yes"}:
        return False
    if not public_text(question):
        return False
    text = " ".join(question.lower().replace("’", "'").split()).strip(" .!?")
    # Permit polite lead-ins, but reject references to a person or prior turn.
    subject = re.sub(r"^(?:tell me about|give me|tell me|can you explain|help me understand) ", "", text)
    from server.general_chat import knowledge_question
    if not knowledge_question(text) or _CONTEXTUAL.search(subject):
        return False
    return bool(subject and not re.fullmatch(
        r"(?:explain|describe|define)(?: why| how| in detail| in simple terms)?|"
        r"(?:what's|what is|explain) (?:the )?(?:answer|difference|reason|meaning|problem|cause)|"
        r"(?:what|why|how) (?:does|do|is|are)|what's|explain in \w+", subject))


def request_body(question: str):
    return {
        "systemInstruction": {"parts": [{"text": INSTRUCTIONS}]},
        "contents": [{"role": "user", "parts": [{"text": question}]}],
        "generationConfig": {"responseMimeType": "application/json",
                             "responseJsonSchema": SCHEMA, "maxOutputTokens": 500},
    }


async def ask(question: str) -> tuple[str | None, str]:
    """Never retry, transmit history, return raw provider errors or start tools."""
    global _retry_after
    if time.monotonic() < _retry_after:
        return None, "cooldown"
    try:
        if not KEY_FILE.is_file() or KEY_FILE.is_symlink() or KEY_FILE.stat().st_mode & 0o077:
            return None, "configuration"
        key = KEY_FILE.read_text().strip()
        if not key:
            return None, "configuration"
        async with asyncio.timeout(4), httpx.AsyncClient(
                timeout=4, follow_redirects=False, trust_env=False) as client:
            r = await client.post(URL, headers={"x-goog-api-key": key}, json=request_body(question))
        if r.status_code != 200:
            _retry_after = time.monotonic() + (60 if r.status_code == 429 else 30)
            return None, "quota" if r.status_code == 429 else "provider"
        data = r.json()
        usage = data.get("usageMetadata") or {}
        from server import run_usage
        run_usage.add("router", MODEL, input_tokens=usage.get("promptTokenCount"),
                      output_tokens=usage.get("candidatesTokenCount"))
        candidate = data["candidates"][0]
        if candidate.get("finishReason") != "STOP":
            return None, "incomplete"
        result = json.loads(candidate["content"]["parts"][0]["text"])
        if result.get("route") != "answer":
            return None, "handoff"
        from server.general_chat import answer_only
        reply = result.get("reply")
        if not answer_only({"action": "done", "reply": reply}):
            return None, "invalid"
        return reply.strip(), "answered"
    except (OSError, httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError):
        _retry_after = time.monotonic() + 30
        return None, "unavailable"
