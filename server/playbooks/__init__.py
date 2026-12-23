"""Select one reviewed, advisory procedure for a shell turn."""

from __future__ import annotations

import re
from pathlib import Path

from server.playbook_guard import HOME_TIMING


def _load_playbooks() -> dict[str, tuple[str, str]]:
    books = {}
    for path in sorted(Path(__file__).parent.glob("*/SKILL.md")):
        _, front, procedure = path.read_text(encoding="utf-8").split("---", 2)
        fields = dict(line.split(": ", 1) for line in front.strip().splitlines())
        name = fields["name"]
        if name != path.parent.name:
            raise ValueError(f"Playbook name does not match its folder: {path}")
        books[name] = (fields["description"], procedure.strip())
    return books


_BOOKS = _load_playbooks()
_MAX_INPUT = 8000

_PRIVATE = re.compile(
    r"\b(?:diar(?:y|ies)|journals?|journaling|anna|passwords?|passcodes?|secrets?|"
    r"otp|credentials?|bearer|api[ _-]?keys?|private keys?|access tokens?|"
    r"refresh tokens?|session tokens?)\b"
)
_NEGATED_ACTION = re.compile(
    r"\b(?:don't|do not|never|no need to|without)\s+(?:(?:actually|ever|just)\s+)?"
    r"(?:turn|switch|call|dial|play|open|close|lock|unlock|wake|sleep|add|create|"
    r"set|start|stop|enable|disable|power|delete|remove|cancel|resume|continue|queue|apply|deploy|clone|send|"
    r"research|rewrite|log in|sign in|restart|run|touch|operate|control|change|do)\b"
)
_OUTSIDE_SCOPE = re.compile(
    r"^/?trad(?:e|ing)\b|\b(?:badminton|gym|fitness|training|workout|therapy) sessions?\b|"
    r"^play (?:a game|with me)\b|\b(?:show|tell) me how to\b|^how (?:do|can|should) i\b"
)
_CONFIRMATION = re.compile(r"(?:yes|no|ok(?:ay)?|confirm(?:ed)?|go ahead|do it|sounds good)")
_HOME = (
    r"\b(?:gogon|ultrasync|mbr|main bedroom|bedroom|garage|lights?|fans?|dimmers?|"
    r"thermostats?|home (?:panel|devices?|automation))\b"
)
_QUEUE = r"\b(?:queue|night shift|queued (?:job|task)|(?:job|task) #?\d+|worker backend)\b"
_ENGINE = r"\b(?:claude|codex|gemini|cli|engine)\b"
_SESSION = (
    rf"\b(?:sessions?|{_ENGINE} (?:chats?|threads?)|(?:coding|native) (?:chats?|threads?)|"
    rf"(?:chats?|threads?) (?:in|for|with) {_ENGINE})\b"
)
_PLAYER = r"\b(?:youtube(?: music)?|spotify|music|songs?|albums?|playlists?|playback|tracks?)\b"
_PLAY_TITLE = re.compile(
    r'^(?i:(?:please )?play) (?:["“][^"”\n]+["”]|'
    r"[A-Z][\w’'-]*(?: (?:the|a|of|in|and|to|for|with) [A-Z][\w’'-]*)+)[.!?]?$"
)
_LIMIT = r"\b(?:usage limit|quota|rate limit)\b"
_AUTH = (
    rf"\b(?:oauth|logged out|{_LIMIT}|auth(?:entication|orization)?|log ?in|sign ?in|"
    r"available|working now)\b"
)
_FOLLOWUP_STATUS = re.compile(
    r"^(?:what (?:happened|did you do)|(?:check |show me )?(?:the )?(?:last update|status|progress)|"
    r"still running|(?:check )?(?:it|that|this) again|check again)\b"
)

# Prefer distinguishing verbs and objects to incidental domain nouns.
_RULES = tuple(
    (name, re.compile(pattern))
    for name, pattern in (
        (
            "reminder-manage",
            r"\b(?:cancel|delete|remove|list|edit|reschedule|snooze|show)\b.{0,45}"
            r"\b(?:reminders?|alarms?|timers?)\b|\b(?:reminder|alarm|timer)\b.{0,65}"
            r"\b(?:cancel|delete|remove|edit|reschedule|snooze)\b",
        ),
        (
            "reminder-set",
            r"\b(?:remind me|wake me|set (?:me )?(?:(?:an?|the|my) )?"
            r"(?:alarms?|timers?|reminders?))\b|^/(?:remind|reminders?)\b",
        ),
        (
            "queue-inspect",
            rf"^/?queue(?: (?:show|list|status|review)\b|$)|"
            rf"\b(?:what|status|progress|why|inspect|check|list|show|still running|stuck|"
            rf"result|output)\b.{{0,65}}{_QUEUE}|"
            rf"{_QUEUE}.{{0,45}}\b(?:status|progress|stuck|done|finished|running|failed|"
            rf"result|output)\b",
        ),
        (
            "queue-create",
            r"^/?queue\s+(?:add|backlog)\b|\b(?:add|move|put)\b.{0,45}"
            r"\b(?:to|into|in) (?:the |my )?(?:queue|night shift)\b|\bqueue (?:up|this|that|it)\b",
        ),
        (
            "writing-revise",
            r"\b(?:rewrite|rephrase|revise|shorten|polish|tighten|edit|redraft)\b.{0,55}"
            r"\b(?:draft|post|email|essay|message|copy|wording|tone|paragraph|text|letter)\b",
        ),
        (
            "session-resume",
            rf"^/?sessions? (?:continue|resume)\b|\b(?:resume|continue|switch to|open)\b"
            rf".{{0,45}}{_SESSION}",
        ),
        (
            "session-find",
            rf"^/?sessions?(?:$| (?:show|list|count|claude|codex|gemini)\b)|"
            rf"\b(?:find|list|locate|show|inspect|last update|browse|read|search|check|which)\b"
            rf".{{0,50}}{_SESSION}",
        ),
        (
            "music-recover",
            rf"{_PLAYER}.{{0,55}}\b(?:failed|didn't|did not|wrong|not playing|instead)\b|"
            rf"\b(?:wrong|only opened|just opened|didn't (?:play|start)|did not (?:play|start)|"
            rf"not playing)\b.{{0,32}}{_PLAYER}",
        ),
        (
            "notes-manage",
            r"\b(?:make|take|keep|save|add|list|find|restore|show|capture)\b.{0,30}"
            r"\b(?:notes?|to[- ]?dos?|brain dump)\b|\bnote this\b|^/?notes\b|"
            r"\b(?:notes?|to[- ]?dos?)\b.{0,45}\b(?:bring (?:it|them) back|restore|recover)\b",
        ),
        (
            "home-diagnose",
            rf"\b(?:status|offline|unreachable|not working|didn't (?:turn|switch)|stale|"
            rf"troubles?|check|diagnose)\b.{{0,45}}{_HOME}|{_HOME}.{{0,45}}"
            rf"\b(?:status|offline|unreachable|not working|didn't (?:turn|switch)|stale|"
            rf"troubles?)\b|\bpanel is offline\b",
        ),
        (
            "home-switch",
            rf"\b(?:turn (?:on|off|up|down)|switch (?:on|off)|power (?:on|off)|start|stop|enable|disable|set|dim|brighten|open|close)"
            rf"\b.{{0,75}}{_HOME}|^/?home (?:switch|room|all-off|garage)\b|"
            rf"\b(?:turn|switch)\b.{{0,45}}{_HOME}.{{0,15}}\b(?:on|off)\b",
        ),
        (
            "deploy-check",
            r"\b(?:is|was|were|has|have|did|check|verify|confirm)\b.{0,65}"
            r"\b(?:deployed|in prod(?:uction)?|released|shipped|gone live)\b|"
            r"\b(?:deployment|release|rollout) status\b",
        ),
        (
            "auth-diagnose",
            rf"^/?auth\b|{_AUTH}.{{0,50}}{_ENGINE}|{_ENGINE}.{{0,50}}{_AUTH}|"
            rf"\b(?:check|show|why|my)\b.{{0,35}}{_LIMIT}",
        ),
        (
            "project-clone",
            r"\b(?:git clone|clone (?:this|the|that|an?) (?:repo(?:sitory)?|project)|"
            r"clone https?://|clone git@)",
        ),
        (
            "project-review",
            r"\b(?:review|compare|rank|evaluate|assess)\b.{0,45}\b(?:all (?:my |our |the )?"
            r"projects|projects|repos(?:itories)?|portfolio)\b|\bportfolio review\b",
        ),
        (
            "project-locate",
            r"\b(?:list|find|locate|show|switch to|open)\b.{0,45}\b(?:projects?|workspace|"
            r"repo(?:sitory)?)\b|\b(?:which (?:project|repo)|current (?:project|workspace)|"
            r"go to ~/projects)\b|^/?projects(?: (?:list|current)\b|$)",
        ),
        (
            "phone-call",
            r"^(?:please )?(?:call|dial) (?!out\b|off\b|attention\b|"
            r".{0,40}\b(?:api|endpoint|function|method)\b)\S|"
            r"\b(?:place|make)\b.{0,40}\b(?:phone call|a call to)\b",
        ),
        (
            "mac-control",
            r"^(?:please )?(?:lock|unlock|wake|sleep)(?: (?:it|(?:my |the )?mac(?: mini)?))?$|"
            r"\b(?:lock|unlock|wake|sleep|screenshot|bluetooth|speak|say|volume)\b.{0,35}"
            r"\b(?:mac(?: mini)?|display)\b|"
            r"^/?mac (?:lock|unlock|wake|sleep|screenshot|bluetooth|say)\b",
        ),
        (
            "mac-health",
            r"\b(?:how(?:'s| is) (?:my |the )?mac|system status|uptime|"
            r"list (?:open |listening )?ports|why (?:did|is|was) (?:my |the )?mac)\b|"
            r"\bmac(?: mini)?\b.{0,25}\b(?:health|offline|crash(?:ed)?|shut ?down)\b",
        ),
        (
            "music-play",
            rf"\b(?:play|pkay|resume|put on|start)\b.{{0,75}}{_PLAYER}|"
            r"^(?:please )?play .{1,55} by .+",
        ),
        (
            "research-report",
            r"^(?:please )?(?:research|compare|investigate|look up|find out about)\s+\S|"
            r"\b(?:sourced report|research (?:report|task|job))\b",
        ),
        (
            "files-send",
            r"\b(?:send|share|download|attach|read|find|list)\b.{0,70}"
            r"\b(?:files?|directory|folder contents|\w+\.(?:pdf|md|png|apk|zip|docx))\b|"
            r"^/?files (?:share|list|read)\b",
        ),
        (
            "engineering-change",
            r"^(?:please )?(?:implement|refactor|debug)\s+\S|"
            r"\b(?:fix|patch|update|change|add|implement)\b.{0,65}"
            r"\b(?:code|bug|tests?|endpoint|feature|handler|widget|implementation)\b|"
            r"\b(?:webpage|website|highlighting)\b.{0,40}\b(?:not working|offline|isn't working)\b",
        ),
    )
)


def _normalize(prompt: str) -> str:
    return " ".join(prompt[:_MAX_INPUT].lower().replace("’", "'").split()).strip(" .?!")


def private_request(prompt: str) -> bool:
    return bool(_PRIVATE.search(prompt.lower()))


def allows_selection(prompt: str) -> bool:
    """Exclude sensitive or explicitly declined work from any playbook selection."""
    text = _normalize(prompt)
    return bool(
        text
        and len(prompt) <= _MAX_INPUT
        and not _PRIVATE.search(text)
        and not _NEGATED_ACTION.search(text)
        and not _OUTSIDE_SCOPE.search(text)
        and not _CONFIRMATION.fullmatch(text)
    )


def _home_action(text: str) -> bool:
    return bool(re.search(r"\b(?:turn|switch|power|start|stop|enable|disable|set|dim|schedule|run|open|close)\b|^not now\b", text))


def select(prompt: str, previous: str = "") -> str | None:
    """Match independently clear intent or a read/schedule follow-up with a referent."""
    if not allows_selection(prompt):
        return None
    text = _normalize(prompt)
    prior = _normalize(previous) if allows_selection(previous) else ""
    home_target = re.search(_HOME, text) or (
        re.search(r"\b(?:it|that|them|same)\b|^not now\b", text)
        and re.search(_HOME, prior)
        and _home_action(prior)
    )
    for name, pattern in _RULES:
        if name == "home-switch" and home_target and re.search(HOME_TIMING, text) and _home_action(text):
            return "home-schedule"
        if pattern.search(text):
            return name
    if _PLAY_TITLE.fullmatch(prompt.strip()):
        return "music-play"
    if _FOLLOWUP_STATUS.match(text):
        if re.search(_QUEUE, prior):
            return "queue-inspect"
        if re.search(_SESSION, prior):
            return "session-find"
    if re.search(r"^(?:it|that) (?:didn't|did not|won't|only opened|isn't playing)\b", text):
        if re.search(_PLAYER, prior):
            return "music-recover"
    return None


def names() -> list[str]:
    """Return the valid playbook names."""
    return list(_BOOKS)


def catalog() -> str:
    """Describe the choices without exposing procedure text or conversation data."""
    return "\n".join(f"- {name}: {title}" for name, (title, _) in _BOOKS.items())


def guidance(name: str | None) -> str:
    """Render exactly one advisory procedure from the bundled library."""
    if name not in _BOOKS:
        return ""
    title, procedure = _BOOKS[name]
    return (
        f"\n<playbook name=\"{name}\">\n"
        "Advisory only. Use this when it fits the current request. Preserve existing "
        "permissions, approvals and corrections. History supplies context only. "
        "Use existing tool verification and report ambiguous or unverified outcomes.\n"
        f"{title}\n\n{procedure}\n</playbook>"
    )
