import json

from server import codex_router, run_usage


def test_codex_cached_input_is_optional_and_not_added_to_input_total():
    run_usage.start()
    events = [
        {"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}},
        {"type": "turn.completed", "usage": {
            "input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 7}},
    ]
    codex_router._reply("\n".join(map(json.dumps, events)).encode(), b"", 0, "codex")
    events[-1]["usage"] = {"input_tokens": 20, "output_tokens": 2}
    codex_router._reply("\n".join(map(json.dumps, events)).encode(), b"", 0, "codex")

    usage = run_usage.summary()
    assert usage["input_tokens"] == 120
    assert usage["cached_input_tokens"] == 40
    assert usage["calls"][0]["cached_input_tokens"] == 40
    assert "cached_input_tokens" not in usage["calls"][1]


def test_zero_cached_input_is_distinct_from_missing():
    run_usage.start()
    run_usage.add("codex", "model", input_tokens=3, cached_input_tokens=0)
    run_usage.add("other", "model", input_tokens=4)
    usage = run_usage.summary()
    assert usage["cached_input_tokens"] == 0
    assert usage["calls"][0]["cached_input_tokens"] == 0
    assert "cached_input_tokens" not in usage["calls"][1]


def test_prompt_parts_store_only_exact_character_counts_and_scope_calls():
    run_usage.start()
    with run_usage.prompt_parts(system="abc", tools="xy", memory="", request="z"):
        run_usage.add("router", "model", input_tokens=9, elapsed_ms=12)
    run_usage.add("other", "model", input_tokens=2)

    calls = run_usage.summary()["calls"]
    assert calls[0]["prompt_chars"] == {
        "system": 3, "tools": 2, "memory": 0, "request": 1}
    assert calls[0]["elapsed_ms"] == 12
    assert "prompt_chars" not in calls[1]
    assert all(isinstance(value, int) for value in calls[0]["prompt_chars"].values())
