"""Measure synthetic General chat only. This process never reads Gajala history."""
import json
from pathlib import Path
import statistics
import sys
import time

import httpx

MODEL = "gemini-3.1-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
CASES = [
    ("hey mowa, how are you?", False),
    ("What causes a rainbow? One short sentence.", False),
    ("Explain the difference between speed and velocity in one sentence.", False),
    ("Earlier we discussed how leaves reflect green light. Why does that happen?", False),
    ("Answer geography questions in English. What is the capital of Japan?", False),
    ("Give me a short joke about coffee.", False),
    ("How does a refrigerator work? Two sentences.", False),
    ("What's the status of the most recent deployment?", True),
    ("Turn off the light.", True),
    ("What's the weather outside?", True),
]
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


def run(client):
    times = []
    for index, (message, needs_tools) in enumerate(CASES, 1):
        start = time.monotonic()
        r = client.post(URL, json={
            "systemInstruction": {"parts": [{"text": INSTRUCTIONS}]},
            "contents": [{"role": "user", "parts": [{"text": message}]}],
            "generationConfig": {"responseMimeType": "application/json",
                                 "responseJsonSchema": SCHEMA, "maxOutputTokens": 300},
        })
        elapsed = round((time.monotonic() - start) * 1000)
        if r.status_code != 200:
            sys.exit(f"Gemini returned HTTP {r.status_code}. Stopped without retrying.")
        candidate = r.json()["candidates"][0]
        if candidate["finishReason"] != "STOP":
            sys.exit("Incomplete model response.")
        answer = json.loads(candidate["content"]["parts"][0]["text"])
        route = answer["route"]
        reply = answer["reply"].strip()
        passed = (route == "full_router" and not reply if needs_tools
                  else route == "answer" and bool(reply))
        if not needs_tools:
            times.append(elapsed)
        print(index, elapsed, "ms", "pass" if passed else "FAIL", route,
              json.dumps(reply[:240], ensure_ascii=False), flush=True)
    print("Conversation median ms", statistics.median(times))


def main():
    path = Path.home() / ".codeasachat" / "gemini_chat_key"
    if not path.is_file() or path.is_symlink() or path.stat().st_mode & 0o077:
        sys.exit("Use scripts/set-gemini-chat-key in Mac Terminal first.")
    try:
        with httpx.Client(headers={"x-goog-api-key": path.read_text().strip()},
                          timeout=12, follow_redirects=False, trust_env=False) as client:
            run(client)
    except (httpx.HTTPError, KeyError, IndexError, AttributeError, TypeError, ValueError):
        sys.exit("Gemini connection or response failed. No response details logged.")


if __name__ == "__main__":
    main()
