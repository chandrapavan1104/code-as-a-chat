"""Simulate both ends of the fast path without operating physical devices."""
import asyncio
import json
import time
from unittest.mock import AsyncMock

import pytest

from server import (fast_commands as fast, home_control, main, orchestrator,
                    phone_bridge, playbook_review, prefs, skills)
from server.db import agent_runs_store, store
from server.skills import shell

ROWS = [
    dict(id="mbr-fan", name="Mbr Fan", room="Mbr", fan=True, dimmable=False),
    dict(id="mbr-light", name="Mbr Light", room="Mbr", fan=False, dimmable=True),
    dict(id="study-main", name="Study Main", room="Study", fan=False, dimmable=False),
]


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setenv("FAST_COMMANDS_ENABLED", "1")
    monkeypatch.setenv("FAST_COMMAND_CONFIDENCE", "0.8")
    monkeypatch.setenv("GAJALA_PLAYBOOK_MODE", "live")
    monkeypatch.setattr(fast, "_catalog", None)
    monkeypatch.setattr(fast, "_catalog_at", 0)
    monkeypatch.setattr(prefs, "is_skill_enabled", lambda name: True)
    skills.discover()
    monkeypatch.setattr(orchestrator, "COMMAND_MAP", skills.command_map())
    monkeypatch.setattr(shell, "_haiku", AsyncMock(side_effect=AssertionError("unexpected model")))
    monkeypatch.setattr(phone_bridge, "request", AsyncMock(side_effect=AssertionError("unexpected phone")))
    monkeypatch.setattr(skills.registry["mac"], "run", AsyncMock(side_effect=AssertionError("unexpected Mac")))

    async def read(path, payload=None):
        assert payload is None
        if path == "/api/status":
            return {"connected": True, "updated_at": time.time()}
        assert path == "/api/switches"
        return {"available": True, "loaded": True, "switches": ROWS}

    monkeypatch.setattr(home_control, "request", AsyncMock(side_effect=read))


@pytest.mark.parametrize("text,kind,key,state", [
    ("start mbr fan", "switch", "mbr-fan", True),
    ("turn off MBR fan", "switch", "mbr-fan", False),
    ("Stop the master bedroom fan", "switch", "mbr-fan", False),
    ("enable the main bedroom light", "switch", "mbr-light", True),
    ("Disable all the MBR fans", "room", "Mbr", False),
    ("switch on all the study lights", "room", "Study", True),
    ("Hey Gajala, can you please start Study Main?", "switch", "study-main", True),
    ("set the study main to off", "switch", "study-main", False),
    ("power on the MBR light", "switch", "mbr-light", True),
    ("dim the MBR light to 65 percent", "switch", "mbr-light", True),
    ("Is the MBR light on?", "switch_state", "mbr-light", None),
])
def test_catalog_routing(text, kind, key, state):
    candidate = asyncio.run(fast.prepare(text, phone_stream=True))
    assert candidate.tool == "home"
    args = json.loads(candidate.args)
    assert args["action"] == kind and args.get("state") is state
    assert args.get("target", args.get("room")) == key
    assert shell._haiku.await_count == 0


@pytest.mark.parametrize("text,tool,args", [
    ("enable bluetooth on my Mac", "mac", "bluetooth on"),
    ("disable bluetooth on my mac", "mac", "bluetooth off"),
    ("switch off the Bluetooth on my Mac Mini", "mac", "bluetooth off"),
    ("wake my mac up", "mac", "wake"),
    ("put my mac to sleep", "mac", "sleep"),
    ("lock my Mac", "mac", "lock"),
    ("set volume to 32 percent on my Mac", "mac", "volume 32"),
    ("enable do not disturb", "device", "dnd on"),
    ("disable my phone battery", None, None),
    ("disable the torch", "device", "flashlight off"),
    ("switch the flashlight on", "device", "flashlight on"),
    ("start music", "device", "media play"),
    ("stop music", "device", "media pause"),
    ("turn the music off", "device", "media pause"),
    ("turn on music", "device", "media play"),
    ("start Spotify", "device", "open Spotify"),
    ("start a 20 second timer", "device", "timer 20s"),
    ("start a five minute timer", "device", "timer 5m"),
    ("set a timer for 86400 seconds", "device", "timer 86400s"),
    ("start camera", "device", "camera"),
    ("check phone battery", "phone", "status"),
    ("start a 1441 minute timer", None, None),
    ("start a 86401 second timer", None, None),
])
def test_mac_and_phone(text, tool, args):
    candidate = asyncio.run(fast.prepare(text, phone_stream=True))
    if not tool:
        assert candidate is None
        return
    assert (candidate.tool, candidate.args) == (tool, args)
    assert not home_control.request.called and "working" in fast.progress(candidate)
    if tool != "mac":
        assert asyncio.run(fast.prepare(text, phone_stream=False)) is None


@pytest.mark.parametrize("text", [
    "stop it", "never start MBR fan", "start MBR fan in two hours",
    "start MBR fan if it gets hot", "stop MBR fan and start study main",
    "stop MBR fan tomorrow", "enable all lights", "turn off my Mac",
    "start a call to PSS", "start garage", "disable alarm", "start MBR fan; stop MBR fan",
    "put my mac display to sleep",
    "please don't enable the MBR light", "how can I start MBR fan?", "stop MBR fan instead",
])
def test_no_new_implicit_authority(text):
    assert asyncio.run(fast.prepare(text, phone_stream=True)) is None


def test_cached_grammar_has_no_cached_decisions_or_observations():
    fast._compiled.cache_clear()
    assert fast.choose("start MBR fan", ROWS)
    assert fast.choose("stop MBR fan", [dict(r, on=True) for r in ROWS])
    assert fast._compiled.cache_info().hits == 1
    assert not fast.choose("start MBR fan", [dict(ROWS[0], fan=False), *ROWS[1:]])
    assert not fast.choose("start MBR fan", ROWS + [dict(ROWS[0], id="other")])
    assert not fast.choose("start MBR fan", ROWS, threshold=.97)
    assert not fast.choose("start MBR fan", ROWS, reply_context={"message_id": 1})


def test_startup_only_warms_local_grammar():
    fast._compiled.cache_clear()
    fast.warm_up()
    assert fast._compiled.cache_info().currsize == 1
    assert not home_control.request.called and not phone_bridge.request.called
    assert not skills.registry["mac"].run.called and not shell._haiku.called


def test_live_catalog_change_cannot_redirect_a_cached_write():
    cached = fast.choose("start MBR fan", ROWS)
    body = home_control.HomeAction.model_validate_json(cached.args)
    home_control.request.side_effect = [
        {"connected": True, "updated_at": time.time()},
        {"available": True, "loaded": True, "switches": [dict(ROWS[0], id="other")]},
    ]
    result = asyncio.run(home_control.perform(body, direct_prompt="start MBR fan"))
    assert result.status == "blocked"
    assert home_control.request.await_count == 2


@pytest.mark.parametrize("fresh", [True, False])
def test_switch_query_is_read_only_and_requires_real_observation(fresh):
    row = dict(ROWS[0], on=True, observed_at=time.time() - (2 if fresh else 60), state_confirmed=True)
    home_control.request.side_effect = [
        {"connected": True, "updated_at": time.time()},
        {"available": True, "loaded": True, "switches": [row]},
    ]
    body = home_control.HomeAction(action="switch_state", target="mbr-fan")
    result = asyncio.run(home_control.perform(body, direct_prompt="is MBR fan on?"))
    assert result.ok == fresh and home_control.request.await_count == 2
    assert "was on" in result.message
    if not fresh:
        assert "1 min ago" in result.message and "Current state unverified" in result.message
    assert all(len(c.args) == 1 for c in home_control.request.await_args_list)


@pytest.mark.parametrize("bad", [
    {"state_confirmed": False}, {"reachable": False}, {"on": None},
    {"observed_at": 0}, {"observed_at": time.time() + 600},
])
def test_invalid_or_optimistic_read_cannot_be_reported_as_last_known(bad):
    row = dict(ROWS[0], on=True, observed_at=time.time() - 90, state_confirmed=True)
    row.update(bad)
    home_control.request.side_effect = [
        {"connected": True, "updated_at": time.time()},
        {"available": True, "loaded": True, "switches": [row]},
    ]
    body = home_control.HomeAction(action="switch_state", target="mbr-fan")
    result = asyncio.run(home_control.perform(body))
    assert result.status == "unverified" and "was on" not in result.message


@pytest.mark.parametrize("verified", [True, False])
def test_pending_chat_message_precedes_confirmation_and_retries_never_replay(verified):
    async def run():
        ready, release = asyncio.Event(), asyncio.Event()
        read = home_control.request.side_effect
        writes = []

        async def panel(path, payload=None):
            if payload is None:
                return await read(path)
            writes.append((path, payload))
            ready.set()
            await release.wait()
            return {"switches": [dict(ROWS[0], on=True, observed_at=time.time(), state_confirmed=verified)]}

        home_control.request.side_effect = panel
        body = main.RunRequest(command="shell", prompt="start mbr fan", session_id="app:synthetic:auto",
                               project="general", request_id="synthetic-ack")
        stream = (await main.run_stream(body)).body_iterator
        frames = []
        async for raw in stream:
            ev = json.loads(raw)
            frames.append(ev)
            if ev.get("automation") and "n" not in ev:
                break
        assert frames[-1]["label"].startswith("Turning mbr fan on")
        assert not any(e["type"] in {"step_result", "final"} for e in frames)
        await asyncio.wait_for(ready.wait(), 1)
        release.set()
        async for raw in stream:
            frames.append(json.loads(raw))
        assert [e["type"] for e in frames[-4:]] == ["step", "step_result", "completion", "final"]
        assert frames[-3]["ok"] is verified
        assert frames[-2]["status"] == ("completed" if verified else "unverified")
        assert ("device read confirmed" in frames[-1]["result"]) == verified
        replay = await main.run_stream(body)
        assert [json.loads(raw) async for raw in replay.body_iterator][0]["deduplicated"]
        assert writes == [("/api/switch", {"target": "mbr-fan", "state": True, "level": None})]
        assert [r["role"] for r in store.get_recent(body.session_id)] == ["user", "assistant"]
        assert not shell._haiku.called
        trace = agent_runs_store.get(next(e["run_id"] for e in frames if e["type"] == "run"))
        timing = trace["context"]["routing_timings"]
        assert timing["automation_route"] == "direct" and timing["model_calls"] == 0
        assert timing["automation_ack_ms"] >= 0
        assert playbook_review.build_report()["automation"]["direct"]["home"] == 1
    asyncio.run(asyncio.wait_for(run(), 4))


@pytest.mark.parametrize("prompt,tool,command,answer", [
    ("enable bluetooth on my mac", "mac", "bluetooth on", "Bluetooth ON."),
    ("disable flashlight", "device", "action.flashlight", "Flashlight off."),
    ("start a ten minute timer", "device", "action.timer", "Timer requested."),
    ("check phone battery", "phone", "device.status", "Phone battery 73% · charging."),
])
def test_automation_streams_one_action_and_one_reply(prompt, tool, command, answer):
    from server.skills.base import SkillResult
    async def run():
        async def fake_phone(sink, name, args, **kwargs):
            assert callable(sink) and name == command
            data = {"battery_pct": 73, "charging": True} if tool == "phone" else {"done": answer}
            return {"ok": True, "data": data}
        async def fake_mac(value, **kwargs):
            assert value == command
            return SkillResult("succeeded", answer)
        skills.registry["mac"].run.side_effect = fake_mac
        phone_bridge.request.side_effect = fake_phone
        body = main.RunRequest(command="shell", prompt=prompt, session_id="app:synthetic:auto",
                               project="general", request_id="synthetic")
        response = await main.run_stream(body)
        frames = [json.loads(raw) async for raw in response.body_iterator]
        assert frames[-1]["result"] == answer
        assert frames[-4]["tool"] == tool and frames[-3]["ok"]
        assert len([e for e in frames if e.get("automation") and not e.get("n")]) == 1
        assert not shell._haiku.called and not home_control.request.called
        assert skills.registry["mac"].run.await_count + phone_bridge.request.await_count == 1
        assert playbook_review.build_report()["automation"]["direct"][tool] == 1
    asyncio.run(run())


def test_review_reports_router_fallback_without_prompt_or_target():
    agent_runs_store.init()
    run_id = agent_runs_store.start(session_id="private", workspace="private", prompt="sensitive")
    agent_runs_store.annotate(run_id, routing_timings=dict(
        automation_route="router", automation_tool="mac", free_text="sensitive"))
    agent_runs_store.finish(run_id, stop_reason="done")
    report = playbook_review.build_report()
    assert report["automation"]["router"] == {"mac": 1} and "sensitive" not in json.dumps(report)
