import os
from pathlib import Path
from dotenv import load_dotenv


def _load_env() -> str | None:
    """Find `.env` even when the server runs from a managed deployment worktree.

    Deployments run the server out of ~/.codeasachat/deploy_worktrees/deploy-N,
    which is a git worktree — and `.env` is gitignored, so it simply is not
    there. A bare `load_dotenv()` searches upward from this file, finds nothing,
    and the process comes up with NO configuration at all: this is exactly how
    production ended up without an OPENAI_API_KEY, silently losing the backup
    brain and leaving the local 3B model as the only alternative to Claude.

    Order: an explicit override, then the checkout we are running from, then the
    canonical copy in ~/.codeasachat/ which every worktree can reach.
    """
    candidates: list[Path] = []
    explicit = os.getenv("CODEASACHAT_ENV_FILE", "").strip()
    if explicit:
        candidates.append(Path(explicit).expanduser())
    candidates.append(Path(__file__).resolve().parent.parent / ".env")
    candidates.append(Path.home() / ".codeasachat" / ".env")
    for candidate in candidates:
        try:
            if candidate.is_file():
                load_dotenv(candidate)
                return str(candidate)
        except OSError:
            continue
    load_dotenv()   # last resort: dotenv's own upward search
    return None


ENV_FILE: str | None = _load_env()

ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
GOOGLE_API_KEY: str = os.getenv("GOOGLE_API_KEY", "")

TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_ALLOWED_USERS: list[int] = [
    int(uid.strip())
    for uid in os.getenv("TELEGRAM_ALLOWED_USERS", "").split(",")
    if uid.strip().isdigit()
]

DEFAULT_SKILL: str = os.getenv("DEFAULT_SKILL", "claude")

# The "home base" — the default workspace for general, non-project work, and the
# baseline you're in whenever you haven't deliberately switched into a project.
# General/non-project asks live here so they never pollute a real project's
# session; project work happens after you switch (or confirm a switch). Override
# with HOME_BASE_DIR; defaults to ~/Projects/general.
HOME_BASE_DIR: Path = Path(
    os.getenv("HOME_BASE_DIR", str(Path.home() / "Projects" / "general"))
).expanduser()


def ensure_home_base() -> Path:
    """Create the home base + a starter CLAUDE.md if missing, so there's always a
    safe default workspace to land in. Never overwrites an existing CLAUDE.md."""
    try:
        HOME_BASE_DIR.mkdir(parents=True, exist_ok=True)
        claude_md = HOME_BASE_DIR / "CLAUDE.md"
        if not claude_md.exists():
            claude_md.write_text(
                "# General — home base\n\n"
                "Default workspace for anything that isn't a specific project: "
                "general questions, brainstorming, quick asks, and standing "
                "preferences. Notes/reminders/diary live in the central store "
                "(`~/.codeasachat/`), not here.\n\n"
                "## About me / standing preferences\n"
                "<!-- Durable, cross-project preferences load into every general chat. -->\n"
            )
    except OSError:
        pass
    return HOME_BASE_DIR


_workspace_env = os.getenv("WORKSPACE_DIR", "")
# Default to the home base (created on first use) rather than the bare home dir,
# so non-project asks land somewhere dedicated instead of ~/.
WORKSPACE_DIR: Path = (
    Path(_workspace_env).expanduser() if _workspace_env else ensure_home_base()
)

ORCHESTRATOR_URL: str = os.getenv("ORCHESTRATOR_URL", "http://localhost:8000")


def _load_or_create_api_token() -> str:
    """Shared secret guarding the /run and /skills endpoints.
    Priority: API_TOKEN env → persisted token file → freshly generated.
    Server and bot both read this so they agree on the token automatically."""
    env = os.getenv("API_TOKEN", "").strip()
    if env:
        return env
    token_file = Path.home() / ".codeasachat" / "api_token"
    if token_file.exists():
        existing = token_file.read_text().strip()
        if existing:
            return existing
    import secrets
    token = secrets.token_urlsafe(32)
    token_file.parent.mkdir(parents=True, exist_ok=True)
    token_file.write_text(token)
    try:
        token_file.chmod(0o600)
    except OSError:
        pass
    return token


API_TOKEN: str = _load_or_create_api_token()

# Model for tasks that select the Claude CLI.
# 'haiku' is fast and cheap; override to 'sonnet' / 'opus' / full model name if you want.
SHELL_MODEL: str = os.getenv("SHELL_MODEL", "haiku")
TYPESAFE_API_KEY: str = os.getenv("TYPESAFE_API_KEY", "")
JEV_ENABLED: bool = os.getenv("JEV_ENABLED", "0").lower() in ("1", "true")

# The main router uses the signed-in Codex CLI. Other skills keep their own
# provider order. CODEX_MODEL below controls delegated coding jobs separately.
CODEX_SHELL_MODEL: str = os.getenv("CODEX_SHELL_MODEL", "gpt-6-luna")
SHELL_LLM_PROVIDER: str = os.getenv("SHELL_LLM_PROVIDER", "auto")
# OpenAI model used for that fallback. gpt-4o-mini is cheap, fast, and plenty
# for routing + short mobile replies; override to taste.
OPENAI_SHELL_MODEL: str = os.getenv("OPENAI_SHELL_MODEL", "gpt-4o-mini")

# Model the codex skill passes to `codex exec --model`.
CODEX_MODEL: str = os.getenv("CODEX_MODEL", "")

# Before resuming, reconcile our stored session id with the CLI's own newest
# session for that folder (see server/db/native_sessions.py). Keeps ONE session
# per (project, engine) even when you use the CLI directly on the Mac. Set to 0
# to trust only the server's pointer (old behaviour).
SESSION_FOLLOW_NATIVE: bool = os.getenv("SESSION_FOLLOW_NATIVE", "1") not in ("0", "false", "False")

# ── local Qwen (Ollama) ───────────────────────────────────────────────────────
# A local model the shell brain (and notes/diary/reminders) can run on — free,
# offline, and the default for Gajala so it stops spending Claude on routine
# routing/formatting. Needs Ollama running with the model pulled.
OLLAMA_URL: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
# 3B (~1.9GB) is the brain default: routing/notes/formatting don't need 7B, and
# the smaller footprint keeps this 16GB host off swap. 7B stays available as the
# `qwen` chat engine. keep_alive pins it in memory so there's no reload churn.
QWEN_MODEL: str = os.getenv("QWEN_MODEL", "qwen2.5:3b")
QWEN_KEEP_ALIVE: str = os.getenv("QWEN_KEEP_ALIVE", "30m")
# Tasks that run on Qwen as PRIMARY (local first, Claude/OpenAI as fallback).
# Every other task uses Qwen only as the LAST fallback — so an empty list means
# "Qwen is a backup brain, never the first choice".
#
# Default is EMPTY, deliberately. Running a 3B model as the primary agent router
# cost more than it saved: it emitted off-schema decisions ({"switch":"x"} as a
# tool argument), copied a placeholder path out of its own system prompt into a
# real tool call, omitted "action" entirely, and produced garbled persona
# replies. Each of those burned real steps and, worse, reached the user. Qwen
# still earns its place as the LAST fallback: when Claude and OpenAI are both
# exhausted, a degraded local answer beats no answer at all.
#
# Set e.g. QWEN_TASKS=notes,diary to put simpler formatting work back on it.
QWEN_TASKS: str = os.getenv("QWEN_TASKS", "")

# ── self-healing / fix agent ──────────────────────────────────────────────────
# This repo (the app the fix agent edits). Derived from this file's location so
# it works wherever the project lives; override with REPO_DIR if needed.
REPO_DIR: Path = Path(os.getenv("REPO_DIR", str(Path(__file__).resolve().parent.parent)))
# The buildable Flutter copy (has the gitignored google-services.json / signing).
# The build skill syncs the repo's tracked app sources here before building.
FLUTTER_APP_DIR: Path = Path(os.getenv("FLUTTER_APP_DIR", str(Path.home() / "dev" / "gajala")))
FLUTTER_BIN_DIR: str = os.getenv("FLUTTER_BIN_DIR", str(Path.home() / "dev" / "flutter" / "bin"))
# Where the built APK is served from, and the URL to hand back to the phone.
APK_DEST: Path = Path(os.getenv("APK_DEST", str(Path.home() / "apk-share" / "gajala.apk")))
APK_URL: str = os.getenv("APK_URL", "http://100.93.9.34:8765/gajala.apk")
# Engine the fix agent uses for the actual code changes (codex conserves Claude).
FIX_ENGINE: str = os.getenv("FIX_ENGINE", "codex")
# Hard wall-clock ceiling for one fix attempt (seconds) — a loop/hang guard.
FIX_TIMEOUT: int = int(os.getenv("FIX_TIMEOUT", "600"))

# How many recent turn-pairs the shell pulls from memory into Haiku's context.
# Higher = better continuity, more tokens per call.
# Bumped from 5 to 12 after losing project-priority context across long chats.
MEMORY_TURNS: int = int(os.getenv("MEMORY_TURNS", "12"))
# Roll back derived context without reverting conversation-owned native sessions.
CONVERSATION_CONTEXT_ENABLED: bool = os.getenv('CONVERSATION_CONTEXT_ENABLED', '1') != '0'

# Daily token budgets used by the /usage skill to compute a "% used today"
# for providers that don't expose a real rate-limit snapshot locally.
# Defaults are rough heuristics — tune to your actual subscription tier.
#   Claude Pro: ~5M billable tokens/day is a heavy day
#   Gemini free: extremely generous; 10M is a reasonable headroom marker
USAGE_BUDGET_CLAUDE: int = int(os.getenv("USAGE_BUDGET_CLAUDE", "5000000"))
USAGE_BUDGET_GEMINI: int = int(os.getenv("USAGE_BUDGET_GEMINI", "10000000"))

# After each claude/codex/gemini run, converge the shared context files
# (AGENTS.md / CLAUDE.md / GEMINI.md) so whichever agent updated its file
# propagates to the others. Disable with CONTEXT_AUTO_SYNC=false.
CONTEXT_AUTO_SYNC: bool = os.getenv("CONTEXT_AUTO_SYNC", "true").lower() in ("1", "true", "yes")

# When switching into a project that has no context files yet, auto-create the
# template (AGENTS.md + mirrors) so every workspace is context-ready.
# Disable with CONTEXT_AUTO_INIT=false.
CONTEXT_AUTO_INIT: bool = os.getenv("CONTEXT_AUTO_INIT", "true").lower() in ("1", "true", "yes")

# ── Agent persona ─────────────────────────────────────────────────────────────
# Name + personality of the shell agent. Persona affects only the user-facing
# reply text — tool routing stays precise English under the hood.
AGENT_NAME: str = os.getenv("AGENT_NAME", "Gajala")
# Set AGENT_PERSONA=professional to switch back to a plain assistant voice.
AGENT_PERSONA: str = os.getenv("AGENT_PERSONA", "telugu-bestie")

# Model for the diary/Anna mentor skill. Mentor judgment is worth a better
# model than the fast shell router; entries are low-frequency.
DIARY_MODEL: str = os.getenv("DIARY_MODEL", "sonnet")

# ── Background scheduler (reminders + battery alerts) ─────────────────────────
SCHEDULER_INTERVAL: int = int(os.getenv("SCHEDULER_INTERVAL", "60"))   # seconds
# Battery alerts only make sense on a laptop; disable on an always-plugged
# desktop (e.g. Mac Mini) with BATTERY_ALERTS=false. Machines with no battery
# are skipped automatically regardless.
BATTERY_ALERTS: bool = os.getenv("BATTERY_ALERTS", "true").lower() in ("1", "true", "yes")
BATTERY_THRESHOLD: int = int(os.getenv("BATTERY_THRESHOLD", "20"))     # percent
BATTERY_ALERT_COOLDOWN: int = int(os.getenv("BATTERY_ALERT_COOLDOWN", "1800"))  # seconds

# ── Night Shift (overnight autonomous build queue) ────────────────────────────
# Opt-in: while enabled and inside the night window, the runner keeps up to one
# job per engine in flight so all three coding subscriptions build in parallel on
# isolated `night/*` branches; `auto` jobs use the verified deploy coordinator.
NIGHT_SHIFT_ENABLED: bool = os.getenv("NIGHT_SHIFT_ENABLED", "false").lower() in ("1", "true", "yes")

# Gajala Terminal (server/shell_api.py). Token + paired-device key gated; 0 turns it off.
REMOTE_SHELL_ENABLED: bool = os.getenv("REMOTE_SHELL_ENABLED", "true").lower() in ("1", "true", "yes")
NIGHT_START: str = os.getenv("NIGHT_START", "23:00")   # HH:MM local
NIGHT_END: str = os.getenv("NIGHT_END", "07:00")       # HH:MM local (may wrap midnight)
NIGHT_ENGINES: str = os.getenv("NIGHT_ENGINES", "claude,codex,gemini")
# Bench an engine for this cycle once it's at/over this % of its rate-limit
# window (Codex 5h/weekly %, Claude/Gemini computed vs their daily budget). It
# re-enters automatically as the window resets — that's the "keep filling" logic.
NIGHT_QUOTA_STOP_PCT: int = int(os.getenv("NIGHT_QUOTA_STOP_PCT", "85"))
NIGHT_JOB_TIMEOUT: int = int(os.getenv("NIGHT_JOB_TIMEOUT", "1800"))  # 30 min/job
NIGHT_MAX_JOBS: int = int(os.getenv("NIGHT_MAX_JOBS", "12"))          # per-night ceiling
NIGHT_TOKEN_BUDGET: int = int(os.getenv("NIGHT_TOKEN_BUDGET", "0"))   # 0 = unlimited
NIGHT_TICK: int = int(os.getenv("NIGHT_TICK", "120"))                 # dispatch cadence (s)

# Immediate read-only research launched by the conversational research tool.
RESEARCH_ENGINE: str = os.getenv("RESEARCH_ENGINE", "gemini").lower()
RESEARCH_TIMEOUT: int = int(os.getenv("RESEARCH_TIMEOUT", "1800"))

# ── Trading desk (server/trading/) ────────────────────────────────────────────
# Off by default. In paper mode nothing leaves this machine: fills are simulated
# in ~/.codeasachat/trading.db. Live mode needs a registered live broker and is
# only ever switched on by the owner.
TRADING_ENABLED: bool = os.getenv("TRADING_ENABLED", "false").lower() in ("1", "true", "yes")
TRADING_MODE: str = os.getenv("TRADING_MODE", "paper").strip().lower()      # paper | live
# When false (the default) every ticket waits for an explicit approve.
TRADE_AUTO_APPROVE: bool = os.getenv("TRADE_AUTO_APPROVE", "false").lower() in ("1", "true", "yes")
TRADE_MAX_ORDER_USD: float = float(os.getenv("TRADE_MAX_ORDER_USD", "25"))
TRADE_MAX_DAILY_USD: float = float(os.getenv("TRADE_MAX_DAILY_USD", "50"))
TRADE_TICKET_TTL_HOURS: float = float(os.getenv("TRADE_TICKET_TTL_HOURS", "24"))
TRADE_PAPER_START_CASH: float = float(os.getenv("TRADE_PAPER_START_CASH", "100"))
# Last four digits of the only brokerage account the live broker may use.
TRADE_ACCOUNT_LAST4: str = os.getenv("TRADE_ACCOUNT_LAST4", "").strip()
FINANCE_PROJECT_DIR: Path = Path(
    os.getenv("FINANCE_PROJECT_DIR", str(Path.home() / "Projects" / "finance-agent"))
).expanduser()
TRADE_TICK: int = int(os.getenv("TRADE_TICK", "300"))                    # runner cadence (s)
# Model for the short, tool-restricted runs that read quotes and place an order.
TRADE_CLI_MODEL: str = os.getenv("TRADE_CLI_MODEL", "sonnet")
# Scheduled read-only research runs in FINANCE_PROJECT_DIR (separate opt-in).
FINANCE_ROUTINES_ENABLED: bool = os.getenv(
    "FINANCE_ROUTINES_ENABLED", "false").lower() in ("1", "true", "yes")
FINANCE_RESEARCH_MODEL: str = os.getenv("FINANCE_RESEARCH_MODEL", "opus")
FINANCE_ROUTINE_TIMEOUT: int = int(os.getenv("FINANCE_ROUTINE_TIMEOUT", "2700"))
FINANCE_DAILY_CHECK_AT: str = os.getenv("FINANCE_DAILY_CHECK_AT", "16:30")     # weekdays
FINANCE_WEEKLY_SCREEN_AT: str = os.getenv("FINANCE_WEEKLY_SCREEN_AT", "09:00")  # Saturday
FINANCE_WEEKLY_REPORT_AT: str = os.getenv("FINANCE_WEEKLY_REPORT_AT", "18:00")  # Sunday

# The Claude CLI this server shells out to can carry a brokerage connector, and
# the coding and night runs use bypassPermissions. Without a deny list, any of
# those runs (including one steered by text it read on the web) could place or
# cancel an order. Order tools are therefore denied for every Claude run this
# server starts, except the trading desk's own narrowly scoped executor.
BROKER_TOOL_PREFIX: str = os.getenv("BROKER_TOOL_PREFIX", "mcp__claude_ai_Robinhood__")
BROKER_ORDER_TOOLS: tuple[str, ...] = (
    "place_equity_order", "place_option_order", "place_crypto_order", "place_advanced_order",
    "cancel_equity_order", "cancel_option_order", "cancel_crypto_order", "cancel_advanced_order",
    "exercise_option", "cancel_option_exercise", "decline_trade_approval",
)
CLAUDE_ALLOW_BROKER_ORDERS: bool = os.getenv(
    "CLAUDE_ALLOW_BROKER_ORDERS", "false").lower() in ("1", "true", "yes")


def connector_login_env() -> dict[str, str]:
    """Environment for a Claude run that needs claude.ai connectors (Robinhood).

    `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) keeps the server's many
    Claude runs off the Mac's shared keychain login, whose single-use refresh
    token was being revoked when several runs renewed it at once. That token is
    inference-only, though: claude.ai connectors do not load under it. Runs that
    need the broker connector therefore drop it and use the keychain login.
    """
    import os as _os
    env = dict(_os.environ)
    env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
    return env


def claude_deny_args(cwd: Path | str | None = None) -> list[str]:
    """CLI arguments that remove broker order tools from a general Claude run:
    the configured connector's order tools by name, plus any other brokerage
    connector found on this Mac or in `cwd`'s .mcp.json, denied whole
    (server/broker_guard.py). Unattended runs should also pass
    --strict-mcp-config, which loads no connector at all."""
    if CLAUDE_ALLOW_BROKER_ORDERS:
        return []
    from server import broker_guard
    denied = [BROKER_TOOL_PREFIX + t for t in BROKER_ORDER_TOOLS]
    denied += broker_guard.denied_servers(cwd)
    return ["--disallowedTools", ",".join(denied)]

# ── FCM push (Gajala Android app) ─────────────────────────────────────────────
# Service-account key downloaded from Firebase console; lets the server send
# pushes to registered devices via the FCM HTTP v1 API. If the file is absent,
# push is silently skipped (Telegram still works).
FCM_SERVICE_ACCOUNT: Path = Path(
    os.getenv("FCM_SERVICE_ACCOUNT", str(Path.home() / ".codeasachat" / "fcm-service-account.json"))
).expanduser()

# ── Gajala voice: offline on-phone model ──────────────────────────────────────
# The phone downloads this LiteRT-LM file once from the Mac (never from a third
# party), then answers voice turns on-device when it cannot reach the Mac.
# Fetch it with scripts/fetch-voice-model.
VOICE_MODEL_PATH: Path = Path(
    os.getenv("VOICE_MODEL_PATH", str(Path.home() / ".codeasachat" / "models" / "Qwen3-0.6B.litertlm"))
).expanduser()


# Apply any persisted workspace override (from /projects switch …).
# Done inside a function so the import order stays clean.
def _apply_persisted_state() -> None:
    import json as _json
    state_file = Path.home() / ".codeasachat" / "state.json"
    if not state_file.exists():
        return
    try:
        state = _json.loads(state_file.read_text())
    except (OSError, _json.JSONDecodeError):
        return
    saved = state.get("workspace_dir")
    if not saved:
        return
    p = Path(saved).expanduser()
    if p.exists() and p.is_dir():
        global WORKSPACE_DIR
        WORKSPACE_DIR = p


_apply_persisted_state()
