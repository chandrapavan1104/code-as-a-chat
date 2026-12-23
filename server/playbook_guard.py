"""Reject known mismatches between a playbook request and a proposed side effect."""

import re

from server.home_control import normalized


_QUEUE_WRITES = {
    "add": r"add|queue|enqueue|create|move",
    "backlog": r"backlog|add|save",
    "refine": r"refine",
    "ship": r"ship|merge|apply",
    "apply": r"ship|merge|apply",
    "close": r"close|archive",
    "reopen": r"reopen|restore",
    "tag": r"tag|mark|make|set|change",
    "engine": r"set|change|pin|switch|use",
}
_HOME_READS = {"list", "status", "history", "automations", "switch_state"}
_HOME_PLAYBOOKS = {"home-switch", "home-schedule", "home-diagnose"}
_DELEGATES = {"claude", "codex", "antigravity", "fix", "qwen"}
_HOME_TARGET = r"\b(?:lights?|lamps?|fans?|dimmers?|thermostats?|garage|gogon|bedroom|mbr)\b"
_HOME_VERBS = r"turn|switch|power|start|stop|set|dim|open|close|schedule|reschedule|change|adjust|enable|disable"
_TIME_UNITS = r"(?:secs?|seconds?|mins?|minutes?|hrs?|hours?|days?|weeks?)"
_TIME_COUNT = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
HOME_TIMING = (
    r"\b(?:schedule|reschedule|recurring|not now|tonight|today|tomorrow|later|"
    r"(?:this|next) (?:morning|afternoon|evening|week|month)|one[- ](?:time|off)|once|"
    r"daily|nightly|weekdays?|weekends?|weekly|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?\b"
    r"|\b\d{1,2}[:.]\d{2}\b|\b\d{1,2}\s*(?:a\.?m\.?|p\.?m\.?)\b"
    r"|\b(?:at|for)\s+(?:0?[1-9]|1[0-2])(?:\s+o'clock)?(?=$|\s|[.!?])(?!\s*%)"
    r"|\b(?:after|before|around)\s+\d{1,2}\b"
    r"|\b(?:at|after|before|around)\s+(?:noon|midnight|sunrise|sunset|dawn|dusk|lunch|dinner)\b"
    rf"|\b(?:in|after|every)\s+(?:{_TIME_COUNT}|half an?|an?)\s*{_TIME_UNITS}\b"
    r"|\b(?:every|each)\s+(?:day|night|morning|evening)\b"
    r"|\b\d{4}-\d{2}-\d{2}\b"
)
_DAILY = r"\b(?:daily|nightly|(?:every|each) (?:day|night|morning|evening))\b"
_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DAY_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_ONE_OFF = r"\b(?:today|tonight|tomorrow|next|one[- ](?:time|off)|just once|only once)\b|\b\d{4}-\d{2}-\d{2}\b"
_MUSIC = r"\b(?:music|songs?|album|playlist|tracks?|playback|playing|spotify|youtube)\b"
_MUSIC_FAILURE = (
    r"\b(?:failed|wrong|didn't|did not|doesn't|does not|won't|not really|"
    r"no sound|doesn't work|unverified|never started|only opened)\b"
    r"|\bopened\b.{0,55}\b(?:search|music|app|instead)\b"
)
_READ_INTENT = (
    r"^(?:what|why|how(?:'s| is| did| was| do| are)|is|are|did|has|have|"
    r"still running|check|find|look|list|show|tell me|give me|any)\b"
    r"|\b(?:status|last update|latest update|did you|i see no|needs you)\b"
)
_COMMAND_PREFIX = (
    r"^(?:(?:gajala|mowa|actually|also|now|please|just|yes|okay)[,\s]+)*"
    r"(?:(?:(?:can|could|would|will) you|i want you to|i need you to)\s+)?"
    r"(?:please\s+)?"
)
_NEXT_COMMAND = (
    r"turn|switch|power|start|stop|set|dim|open|close|schedule|reschedule|change|adjust|"
    r"enable|disable|check|show|tell|give|find|read|add|queue|enqueue|"
    r"create|move|refine|ship|merge|apply|reopen|restore|archive|tag|"
    r"resume|continue|ask|play|pkay|retry|try|notify|send|wake|unlock|"
    r"lock|remind|fix|implement|debug|update|develop|deploy|please"
)


def _clauses(prompt: str) -> list[str]:
    prompt = prompt.lower().replace("’", "'")
    split = re.split(
        rf"[!?;\n]+|(?<!\d)\.(?=\s)|,?\s+(?:and\s+then|then|and|but)\s+"
        rf"(?=(?:{_NEXT_COMMAND})\b)|,\s+(?=(?:{_NEXT_COMMAND})\b)",
        prompt,
    )
    return [re.sub(_COMMAND_PREFIX, "", clause.strip()).strip() for clause in split if clause.strip()]


def _asks(clauses: list[str], pattern: str) -> bool:
    return any(re.match(rf"^(?:{pattern})\b", clause) for clause in clauses)


def _verb(args: str) -> str:
    return next(iter(args.lower().split(maxsplit=1)), "")


def _home_action(args: str):
    from server.skills.home import parse

    try:
        return parse(args)
    except ValueError:
        return None  # The existing tool validates its own syntax.


def _switch_rows(scratchpad: list[dict]) -> list[dict] | None:
    for step in reversed(scratchpad):
        if step.get("tool") != "home" or step.get("status") != "succeeded":
            continue
        action = _home_action(step.get("args", ""))
        if action is None or action.action not in {"list", "status"}:
            continue
        data = (step.get("structured") or {}).get("data") or {}
        catalog = data.get("switches") or {}
        if (
            isinstance(catalog, dict) and catalog.get("available") and catalog.get("loaded")
            and isinstance(catalog.get("switches"), list)
        ):
            return catalog["switches"]
    return None


def _mentions_home_target(clause: str, action, rows: list[dict] | None, *, shared_kind=False) -> bool:
    target = action.target or action.room
    if not target:
        return bool(re.search(r"\b(?:all|everything)\b", clause))
    key = normalized(target)
    names = [target]
    for row in rows or []:
        if action.room and normalized(str(row.get("room") or "")) == key:
            names.append(row["room"])
        elif action.target and key in (
            normalized(str(row.get("id") or "")), normalized(str(row.get("name") or ""))
        ):
            names.append(row.get("name") or "")
            if shared_kind and row.get("room"):
                names.append(row["room"])
    text = normalized(re.sub(r"\b(?:main|master) bedroom\b", "mbr", clause))
    return any(len(name := normalized(label)) >= 3 and name in text for label in names)


def _matches_home_state(clause: str, state: bool | None) -> bool:
    verb = re.match(r"(start|stop|enable|disable)\b", clause)
    if verb and state is not None:
        return state == (verb[1] in {"start", "enable"})
    power = re.search(r"\b(?:turn|switch|power|set)\b.*?\b(on|off)\b", clause)
    return power is None or state is None or state == (power.group(1) == "on")


def _requested_days(clause: str) -> set[str]:
    if re.search(_ONE_OFF, clause) or re.search(r"\b(?:every other|alternate|alternating)\b", clause):
        return set()
    if re.search(_DAILY, clause):
        return set(_WEEKDAYS)
    if re.search(r"\bweekdays\b", clause):
        return set(_WEEKDAYS[:5])
    if re.search(r"\bweekends\b", clause):
        return set(_WEEKDAYS[5:])
    if re.search(r"\b(?:every|each|weekly)\b", clause):
        return {day for day, full in zip(_WEEKDAYS, _DAY_NAMES)
                if re.search(rf"\b(?:{day}|{full})s?\b", clause)}
    return {day for day, full in zip(_WEEKDAYS, _DAY_NAMES)
            if re.search(rf"\b{full}s\b", clause)}


def _home_check(
    args: str, clauses: list[str], name: str | None, scratchpad: list[dict],
) -> str | None:
    action = _home_action(args)
    if action is None or action.action in _HOME_READS:
        return None

    command_clauses = [clause for clause in clauses if _asks([clause], _HOME_VERBS)]
    home_clauses = [clause for clause in command_clauses if re.search(_HOME_TARGET, clause)]
    if name == "home-diagnose" and not home_clauses and not _asks(
        command_clauses, r"(?:turn|switch) (?:it|them) (?:on|off)|(?:turn|switch) (?:on|off) (?:it|them)"
    ):
        return "Inspect home status and freshness. Do not change a device to diagnose it."

    timed = [
        clause for clause in clauses
        if (re.search(HOME_TIMING, clause) and clause in home_clauses) or (
            name == "home-schedule"
            and (re.search(HOME_TIMING, clause) or "same time" in clause)
            and not _asks([clause], r"wake|remind|set (?:an? )?(?:alarm|timer)")
        )
    ]
    rows = _switch_rows(scratchpad)
    if action.action == "schedule":
        recurring = [
            clause for clause in timed
            if _requested_days(clause) == set(action.days) and _matches_home_state(clause, action.state)
        ]
        # A separate recurring request must not authorize a one-time target.
        if not recurring or (
            len(timed) > 1 and not any(_mentions_home_target(clause, action, rows) for clause in recurring)
        ):
            return "Gogon's weekday rules repeat. Preserve the requested days, or explain the one-time limit and clarify missing recurrence."
    elif timed and (
        action.action != "automation" or not _asks(clauses, r"(?:enable|disable) (?:my |the )?.{0,60}(?:rule|automation|schedule)")
    ):
        immediate = [clause for clause in home_clauses if clause not in timed]
        if not any(
            _mentions_home_target(clause, action, rows) and _matches_home_state(clause, action.state)
            for clause in immediate
        ):
            return "Preserve the requested timing. Inspect home automations without operating the device now."

    shared_kind = [
        clause for clause in home_clauses
        if re.search(r"\b(?:and|as well as)\b.{0,40}" + _HOME_TARGET, clause)
    ]
    if (len(home_clauses) > 1 or shared_kind) and action.action in {"switch", "room", "all_off", "schedule"}:
        if rows is None:
            return "Read home list or status and resolve each distinct target before writing."
        if not any(
            _mentions_home_target(clause, action, rows, shared_kind=clause in shared_kind)
            and _matches_home_state(clause, action.state)
            for clause in home_clauses
        ):
            return "Resolve the proposed target against the requested devices. Do not substitute or expand the request."

    for step in scratchpad:
        if step.get("tool") != "home" or step.get("status") != "unverified":
            continue
        previous = _home_action(step.get("args", ""))
        if previous and previous.action == action.action and normalized(
            previous.target or previous.room or ""
        ) == normalized(action.target or action.room or ""):
            return "The earlier action is unverified. Inspect actual state before another attempt."
    return None


def _playback_command(tool: str, args: str) -> bool:
    words = args.strip().lower().split()
    if tool != "device" or not words:
        return False
    return words[0] == "play" or words[:2] in [
        ["media", "play"], ["media", "toggle"], ["media", "next"], ["media", "previous"],
    ]


def _playback_failed(step: dict) -> bool:
    if not _playback_command(step.get("tool", ""), step.get("args", "")):
        return False
    if step.get("status") in {"failed", "blocked", "unverified", "unsupported", "needs_permission", "unknown"}:
        return True
    return bool(re.search(
        r"\b(?:opened|opening|searching|unverified|timed out|could not verify)\b",
        step.get("result", "").lower(),
    ))


def check(prompt: str, name: str | None, tool: str, args: str, scratchpad: list[dict]) -> str | None:
    """Return a short replan instruction when the proposed call is unsupported."""
    clauses = _clauses(prompt)
    verb = _verb(args)
    text = prompt.lower().replace("’", "'")
    read_request = any(re.search(_READ_INTENT, clause) for clause in clauses)
    queue_inspect = (name == "queue-inspect" or re.search(
        r"\b(?:queue|night shift|worker|job|task\s+#?\d+)\b", text
    )) and read_request
    session_inspect = (name == "session-find" or re.search(
        r"\b(?:sessions?|(?:codex|claude|gemini) chats?)\b", text
    )) and read_request
    session_resume = _asks(
        clauses,
        r"(?:resume|continue|switch to|open) (?:that|this|the|my|a)?\s*"
        r"(?:[\w-]+ ){0,5}(?:session|chat|one)\b|(?:resume|continue) it|"
        r"send .{1,90} to .{0,35}(?:session|chat)|"
        r"ask .{0,55}(?:session|chat) to (?!report|tell|show|give|summarize)",
    )
    music_complaint = name == "music-recover" or bool(
        re.search(_MUSIC, text) and re.search(_MUSIC_FAILURE, text)
    )
    playback_requested = _asks(clauses, r"play|pkay|resume (?:the )?(?:music|playback)|unpause|retry|try (?:playing|again)|skip")
    notify_requested = _asks(
        clauses, r"notify|send (?:me )?(?:an? )?(?:alert|notification)|remind|"
        r"(?:read|show|check) (?:me )?(?:my |the )?notifications?"
    )
    human_alarm = bool(re.search(r"\bwake (?:me|us)(?: up)?\b", text))
    home_command = name in _HOME_PLAYBOOKS or any(
        _asks([clause], _HOME_VERBS) and re.search(_HOME_TARGET, clause) for clause in clauses
    )
    home_timing = name == "home-schedule" or any(
        _asks([clause], _HOME_VERBS) and re.search(_HOME_TARGET, clause) and re.search(HOME_TIMING, clause)
        for clause in clauses
    )

    if tool in _DELEGATES or (tool == "auth" and verb not in {"", "check", "status"}):
        for step in reversed(scratchpad):
            if step.get("tool") != "auth":
                continue
            if step.get("status") == "waiting_for_user" or re.search(
                r"waiting for .{0,40}(?:log ?in|sign[ -]?in)|sign in and approve",
                step.get("result", ""), re.I,
            ):
                return "Sign-in is pending. Wait for the owner to finish authentication before retrying."
            break
    if tool == "queue" and verb in _QUEUE_WRITES and queue_inspect:
        requested = [clause for clause in clauses if _asks([clause], _QUEUE_WRITES[verb])]
        if not requested:
            return "Inspect the existing queue item with show/list/review. A status question authorizes no queue changes."
        job_ids = {
            match.group(1)
            for clause in requested
            for match in re.finditer(r"(?:\b(?:job|task|item)\s+#?|#)(\d+)\b", clause)
        }
        proposed_job = re.match(r"^\s*\w+\s+(\d+)\b", args)
        if verb not in {"add", "backlog"} and job_ids and proposed_job and proposed_job.group(1) not in job_ids:
            return "Apply only the explicitly requested change to the specified job ID."
    if tool == "sessions" and verb in {"continue", "resume", "open"} and session_inspect and not session_resume:
        return "Read sessions show for the latest update. Keep the current session binding."
    if tool == "home":
        return _home_check(args, clauses, name, scratchpad)
    if tool == "mac" and verb in {"wake", "wakeup", "unlock"} and human_alarm and not _asks(
        clauses, r"(?:wake(?: up)?|unlock|turn on) (?:my |the )?(?:mac(?:book)?|computer|display|screen)"
    ):
        return "A request to wake the owner is a phone alarm. Use the requested time and clarify ambiguity."
    if home_timing and tool == "reminders" and verb not in {"", "list", "ls", "upcoming"} and not _asks(
        clauses, r"remind|(?:set|add|create) (?:an? )?reminder|(?:cancel|delete) (?:the |my )?reminder"
    ):
        return "A reminder cannot operate a home device. Preserve the requested action and timing."
    playback_failed = any(_playback_failed(step) for step in scratchpad)
    if music_complaint or playback_failed:
        if _playback_command(tool, args) and (not playback_requested or playback_failed):
            return "Diagnose the earlier handoff and report its observed result. Do not restart playback in this turn."
        if (
            (tool == "device" and verb == "notifications")
            or (tool == "mac" and verb in {"notify", "notification"})
            or (tool == "reminders" and verb not in {"", "list", "ls", "upcoming"})
        ) and not notify_requested:
            return "Report the playback findings in this chat without adding an unrequested notification."

    if tool in _DELEGATES:
        engineering = _asks(clauses, r"fix|debug|implement|develop|deploy|update (?:the )?(?:code|app|server)|write (?:the )?code")
        if not engineering and (
            queue_inspect
            or (session_inspect and not session_resume)
            or music_complaint
            or playback_failed
            or human_alarm
            or home_command
        ):
            return "Use the dedicated tools for this request. Do not delegate around the current permissions or intent."
    return None
