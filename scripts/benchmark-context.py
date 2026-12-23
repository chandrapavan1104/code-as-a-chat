"""Run from the target release root with PYTHONPATH=. Real Codex, synthetic chat and simulated tools."""
import asyncio
import json
import os
import sys
from pathlib import Path
import tempfile
import time
from unittest.mock import AsyncMock

from server import config, skills, prefs, home_control, tool_runtime, workspace
from server.db import store, agent_runs_store as traces
from server.skills import shell
from server.skills.base import SkillResult

CASES = {
    "telugu": "mbr fan on cheyyu",
    "home": "Please activate the MBR fan",
    "scoped": "Would you switch the MBR fan to on?",
    "chat": "Explain photosynthesis in one sentence.",
    "followup": "Why does that happen? Include the experiment label.",
}
ROW = dict(id="mbr-fan", name="Mbr Fan", room="Mbr", fan=True, dimmable=False)
CAT = dict(available=True, loaded=True, switches=[ROW])


async def main(root):
    os.environ.update(FAST_COMMANDS_ENABLED="1", GAJALA_GEMINI_CHAT="0",
                      PROJECTS_PARENT_DIR=str(root))
    config.JEV_ENABLED = False
    config.SHELL_LLM_PROVIDER = "codex"
    config.WORKSPACE_DIR = root / "general"
    config.WORKSPACE_DIR.mkdir()
    store.DB_PATH = root / "history.db"
    traces.DB_PATH = root / "runs.db"
    store._init()
    traces.init()
    skills.discover()
    prefs.is_skill_enabled = lambda name: True
    shell._provider_chain = lambda task: ["codex"]
    shell.ShellSkill._engine_hint = staticmethod(lambda: "")
    shell.ShellSkill._directory_hint = staticmethod(lambda: "CURRENT DIRECTORY: general")
    home_control.request = AsyncMock(return_value=CAT)

    for sid, question in CASES.items():
        if sys.argv[1:] and sid not in sys.argv[1:]:
            continue
        actions = []
        async def simulate(skill, name, args, **kwargs):
            actions.append(name)
            if name == "home":
                from server.skills.home import parse
                body = parse(args)
                if body.action in {"list", "status"}:
                    return SkillResult("succeeded", json.dumps(CAT), data={"switches": CAT})
                if body.action == "switch" and body.target in ("mbr-fan", "Mbr Fan") and body.state:
                    actions.append("confirmed")
                    return SkillResult("succeeded", "Mbr Fan is on (device read confirmed)",
                        changed=True, data={"device": dict(ROW, on=True, state_confirmed=True)})
            return SkillResult("blocked", "No matching simulated device")
        tool_runtime.execute = simulate
        store.append_turn(sid, "user", "Always reply in English.")
        for i in range(33):
            store.append_turn(sid, "user", f"Describe a landscape numbered {i} in a sentence.")
            store.append_turn(sid, "assistant", f"Scene {i}. " + "A hill rises over a river running past a forest. " * 14)
        store.append_turn(sid, "user", "The experiment label is Iris-24. Why do leaves look green?")
        store.append_turn(sid, "assistant", "Chlorophyll reflects green wavelengths.")
        start = time.perf_counter()
        with store.turn_context(sid), workspace.bound(config.WORKSPACE_DIR):
            store.append_turn(sid, "user", question)
            result = await shell.ShellSkill().run(question, session_id=sid, request_id=sid)
        duration = round((time.perf_counter()-start)*1000)
        trace = traces.get(traces.list_runs(sid)[0]["id"])
        usage = trace["usage"] or {}
        print(json.dumps(dict(case=sid, ms=duration, tokens=usage.get("input_tokens",0),
            calls=len(usage.get("calls",[])), route=trace["brains"], actions=actions,
            timings=trace["context"]["routing_timings"],
            cached=usage.get("cached_input_tokens"),
            reply=result[:180])), flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(main(Path(tmp)))
