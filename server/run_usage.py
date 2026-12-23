"""Token and cost tally for one agent turn, shown under the reply in Gajala.

A ContextVar so concurrent turns (phone, Telegram, Night Shift) never mix
counts. Every model call made while the turn runs — the routing brain, nested
reviews, and the coding CLIs — adds an entry; outside a turn it is a no-op.
Cost is only reported where the provider states it (the Claude CLI does);
other calls count tokens, and the summary says when cost is incomplete.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator

_calls: ContextVar[list[dict] | None] = ContextVar("run_usage", default=None)
_prompt_parts: ContextVar[dict[str, int] | None] = ContextVar("run_usage_prompt_parts", default=None)


def start() -> None:
    _calls.set([])
    _prompt_parts.set(None)


@contextmanager
def prompt_parts(**sections: str) -> Iterator[None]:
    """Attach exact character counts for prompt components to calls in scope."""
    token = _prompt_parts.set({str(name): len(value) for name, value in sections.items()
                               if isinstance(value, str)})
    try:
        yield
    finally:
        _prompt_parts.reset(token)


def add(source: str, model: str | None, *, input_tokens: int = 0,
        output_tokens: int | None = None, cost_usd: float | None = None,
        cached_input_tokens: int | None = None, elapsed_ms: int | None = None) -> None:
    calls = _calls.get()
    if calls is None:
        return
    call = {"source": source, "model": model or "default",
                  "input_tokens": int(input_tokens or 0),
                  "output_tokens": None if output_tokens is None else int(output_tokens),
                  "cost_usd": None if cost_usd is None else round(float(cost_usd), 6)}
    if cached_input_tokens is not None:
        call["cached_input_tokens"] = int(cached_input_tokens)
    if elapsed_ms is not None:
        call["elapsed_ms"] = int(elapsed_ms)
    parts = _prompt_parts.get()
    if parts is not None:
        call["prompt_chars"] = dict(parts)
    calls.append(call)


def summary() -> dict | None:
    calls = _calls.get()
    if not calls:
        return None
    known = [c["cost_usd"] for c in calls if c["cost_usd"] is not None]
    known_cached = [c["cached_input_tokens"] for c in calls if "cached_input_tokens" in c]
    result = {
        "calls": calls,
        "input_tokens": sum(c["input_tokens"] for c in calls),
        "output_tokens": sum(c["output_tokens"] or 0 for c in calls),
        "cost_usd": round(sum(known), 6) if known else None,
        "cost_complete": len(known) == len(calls),
    }
    if known_cached:
        result["cached_input_tokens"] = sum(known_cached)
        result["cache_reporting_complete"] = len(known_cached) == len(calls)
    return result
