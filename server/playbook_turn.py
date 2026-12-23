"""Bind one reviewed procedure to one chat turn. Advice never authorizes execution."""
from dataclasses import dataclass, field
import os
import re

from server import playbooks, playbook_guard
from server.db import store


def mode():
    configured = os.getenv("GAJALA_PLAYBOOK_MODE", "live").lower().strip()
    return configured if configured in {"live", "shadow"} else "off"


def _previous(recent, reply):
    # A quoted exchange overrides recency. Never borrow an unrelated subject
    # when the quoted source is missing or has no user ancestor.
    if reply:
        if not isinstance(reply, dict):
            return ""
        rows = [reply, *reply.get("ancestors", [])]
    else:
        current = store.current_turn_ids().get("user_message_id")
        rows = [row for row in reversed(recent) if not current or row.get("id") != current]
    return next((r["content"] for r in rows if r.get("role") == "user"), "")


@dataclass
class PlaybookTurn:
    mode: str
    name: str | None = None
    source: str = "none"
    guards: list[str] = field(default_factory=list)
    correction: bool = False
    requested: bool = False

    @classmethod
    def prepare(cls, prompt, recent, reply):
        setting = mode()
        if setting == "off" or not playbooks.allows_selection(prompt):
            return cls("off")
        key = playbooks.select(prompt, _previous(recent, reply))
        correction = bool(re.search(
            r"\b(?:i (?:asked|meant)|not what i|still (?:broken|not)|wrong (?:one|song|device)|"
            r"did(?:n't| not) (?:work|play)|try (?:that |it )?again|not now)\b", prompt, re.I))
        return cls(setting, key, "local" if key else "none", correction=correction)

    def instructions(self):
        if self.mode != "live":
            return ""
        if self.name:
            return "\n" + playbooks.guidance(self.name)
        if self.requested:
            return ""
        return (
            "\nOptional read-only routing aid: when a user paraphrases one of these "
            "workflows, call tool 'playbook' with its exact name as the args string "
            "to read its procedure once before acting. Skip for general conversation "
            "and unrelated questions. Reading a procedure performs no requested work.\n"
            + playbooks.catalog() + "\n"
        )

    def load(self, key):
        if self.mode != "live" or self.requested or self.name:
            return False
        self.requested = True
        if key not in playbooks.names():
            return False
        self.name = key
        self.source = "model"
        return True

    def arguments(self, prompt, tool, args):
        # A bare playback request has no search title. Explicit players and
        # named tracks keep the original handoff.
        if (self.mode == "live" and self.name == "music-play" and tool == "device"
                and re.fullmatch(r"(?:gajala[, ]+)?(?:please )?play (?:some )?(?:music|songs)[.!?]*", prompt, re.I)
                and args.lower().startswith("play ")):
            return "media play"
        return args

    def check(self, prompt, tool, args, steps):
        if self.mode == "off":
            return None
        reason = playbook_guard.check(prompt, self.name, tool, args, steps)
        if reason:
            self.guards.append(tool)
            if self.mode == "live":
                return reason
        return None

    def missing_read(self, prompt):
        """Recover premature replies with a bounded read. Never synthesize a write."""
        if self.mode != "live" or self.source != "local":
            return None
        if self.name in {"home-switch", "home-diagnose", "home-schedule"}:
            return "home", "status" if self.name == "home-diagnose" else "list"
        if self.name == "deploy-check":
            return "project.deployment", "{}"
        if self.name == "auth-diagnose":
            # This alias only reads native status. Codex's alias starts a device login.
            if re.search(r"\bclaude\b", prompt, re.I) and re.search(r"\b(?:log ?in|sign ?in|auth)\b", prompt, re.I):
                return "auth", "claude"
            if re.search(r"\b(?:available|working now|signed in|logged in)\b", prompt, re.I):
                return "auth", "status"
        if self.name == "queue-inspect":
            ids = set(re.findall(r"(?:#|\bjob\s+|\btask\s+)(\d+)\b", prompt, re.I))
            if len(ids) == 1:
                return "queue", "show " + ids.pop()
        return None

    def verify(self, steps, text, status):
        """Validate physical actions against the executor, including partial results."""
        if self.mode != "live":
            return text, status
        if steps and steps[-1].get("status") == "waiting_for_user":
            return text, "waiting_for_user"
        physical = {"home-switch": "home", "home-schedule": "home",
                    "music-play": "device", "music-recover": "device", "phone-call": "device"}
        tool = physical.get(self.name)
        if not tool:
            return text, status
        actions = []
        for step in steps:
            if step["tool"] != tool or not step.get("structured"):
                continue
            if tool == "home":
                from server.skills.home import parse
                try:
                    if parse(step["args"]).action in {"status", "list", "history", "automations", "switch_state"}:
                        continue
                except ValueError:
                    continue
            elif not step["args"].lower().startswith(
                    ("call ",) if self.name == "phone-call" else ("play ", "media ")):
                continue
            actions.append(step)
        unresolved = {s.get("status") for s in actions} - {"succeeded"}
        if unresolved:
            # Keep executor evidence even when the model glosses over a partial failure.
            outcome = "unverified" if unresolved <= {"blocked", "unverified"} else "failed"
            return "\n".join(s["result"] for s in actions), outcome
        if actions or status in {"failed", "waiting_for_user"}:
            return text, status
        # Other integrations (for example TV playback) own their own evidence.
        if steps and not any(s["tool"] == tool for s in steps):
            return text, status
        claimed = re.search(
            r"\b(?:I(?:'ve| have)? (?:turned|switched|scheduled|played|called|opened|closed)|"
            r"(?:music|song|track) is (?:now )?playing|(?:fan|lights?|garage door) "
            r"(?:is|are) (?:now )?(?:on|off|open|closed)|call (?:placed|started))\b", text, re.I)
        if claimed:
            return "I couldn't verify that action. No matching device confirmation was recorded.", "unverified"
        return text, status

    def diagnostics(self, outcome):
        if self.mode == "off":
            return {}
        return {"playbook": dict(mode=self.mode, name=self.name, source=self.source,
                                 guards=self.guards, correction=self.correction, outcome=outcome)}
