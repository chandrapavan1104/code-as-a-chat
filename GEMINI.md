# Project Context — Code-as-a-chat

> UNIVERSAL CONTEXT for all AI agents (Claude, Codex, Gemini).
> This file is mirrored to AGENTS.md, CLAUDE.md, and GEMINI.md — keep it as the
> single source of truth for what this project is and where it stands.
>
> AGENTS: when you make a meaningful change to this project, UPDATE the
> "Current State" and "Changelog" sections below before you finish.

## Overview
Code-as-a-Chat turns an always-on Mac into a headless personal dev server you
control from your phone in natural language. A FastAPI orchestrator exposes
"skills" (run Claude/Codex/Gemini CLIs on projects, notes, diary, reminders,
system stats, ports, sessions, Mac control, etc.); an LLM `shell` agent
routes/chains them and formats replies for mobile, streaming live progress
for long turns. Clients are a Telegram bot and a native Flutter Android app
("Gajala"). Local-first: data stays in `~/.codeasachat/`; only the AI CLIs the
user already uses talk to the outside.

## Tech Stack
- **Server:** Python 3.11+, FastAPI, Uvicorn, Pydantic, httpx, psutil,
  python-telegram-bot, python-dotenv. Push: google-auth (FCM HTTP v1).
- **Storage:** SQLite files in `~/.codeasachat/` (notes, diary, reminders,
  conversation memory, devices) + `state.json`, `api_token`.
- **App:** Flutter (Riverpod, dio, flutter_secure_storage, google_fonts,
  firebase_messaging, flutter_local_notifications). Android + web targets.
- **Ops:** macOS launchd (`scripts/codechat`), Tailscale Serve for phone access.

## Architecture / Key Files
- `server/main.py` — FastAPI app, lifespan, mounts `api_v2` router + scheduler;
  `/run` (single-response) and `/run/stream` (NDJSON step-by-step) entrypoints.
- `server/api_v2.py` — structured `/api/*` JSON backend for the app.
- `server/orchestrator.py`, `server/skills/` — routing path; skills self-register
  from a manifest (`claude_code.py`, `codex.py`, `antigravity.py` wrap the three
  CLIs via `cli_base.py`). `shell.py` is the LLM agent loop (routing + tool
  chaining), with an optional `on_event` callback for live progress.
- `server/workspace.py` — **the single authority on which project a turn runs
  in.** A ContextVar, so concurrent turns never share one mutable global. Use
  `workspace.active()`; reading `config.WORKSPACE_DIR` inside a skill is a bug
  (it is only the default for new threads). See `docs/flows/project-switching.md`.
- `server/db/agent_runs_store.py` — durable trace of every agent turn: each tool
  call, where it ran, how long it took, whether it was charged, and why the turn
  stopped. `GET /api/runs/{id}`.
- `server/scheduler.py` — background reminders + (optional) battery alerts.
- `server/notify.py` (Telegram push) / `server/fcm.py` (FCM push to the app).
- `server/db/` — SQLite stores. `server/config.py` — all env config.
- `clients/telegram_bot.py` — Telegram client. `clients/gajala/` — Flutter app
  (dashboard, chat, notes/diary/reminders/projects/usage/mac/system screens).
- `scripts/codechat` — launchd install/start/stop/logs.

## Conventions
- Match surrounding style; concise module docstrings explaining the "why".
- Skills subclass `Skill`; set `expose_to_agent`/`passthrough`/`final_output`
  flags rather than editing the router. New skills need no wiring.
- Secrets never committed: `.env`, `*service-account*.json`, `google-services.json`
  are gitignored. Server auto-generates `~/.codeasachat/api_token`.
- Auth: `/run`, `/run/stream`, and `/api/*` require `X-API-Token`; `/health` is open.
- After changing server code, restart cleanly (bootout + pkill + bootstrap) to
  avoid duplicate-uvicorn races.

## Current State
**Reply voices · Android 1798063100.** Settings → Voice and wake word offers
Orus by default, Charon, Puck and Offline only. Play previews locally without
saving. The previous Android voice remains the lock-screen and fallback voice.
The authenticated /api/voice/speech endpoint uses the existing Mac Gemini key
and Gemini 3.8 Flash TTS for short, matching standalone Gemini answers and a
small allowlist of fixed phrases. Only fixed phrases are cached in memory.
Orus flashlight-on audio ships locally. Private conversations, tool results
outside that list, calls and offline replies use Android. Quota, timeout or
invalid audio falls back to local speech. The free key reported 10 requests
per day during testing. Verify availability before relying on cloud speech.
Physical phone playback remains an acceptance check.

**Gajala design and Codaur release 1798061185.** Notes now places Move to queue, Close
and Reopen in the card header with long-press tooltips. Shared light/dark surfaces, bundled
Plus Jakarta Sans, a speech-bubble G launcher mark and high-contrast outgoing
messages unify Chat, Notes, Work, Alerts, Settings and Codaur. Conversation
history and the Mac project picker now explain what each selection changes.
Codaur requests background Claude quota refresh, displays stale and sign-in
states and reads both percentages from the same native capture. Older clients
wait up to eight seconds for the shared refresh. The existing live login was
restored separately. Check the deployment ledger and /api/appversion for rollout status. Physical phone verification remains pending.
Sample screens are in `docs/previews/gajala-style/` and can be regenerated
with `flutter test --dart-define=DESIGN_PREVIEW=/absolute/output test/design_test.dart`
from clients/gajala. Run `flutter test tool/render_brand.dart` for launcher icons.


**Phone navigation (December 23).** Tools replaces Library in the
same tab. Chats displays the first four available pins when the keyboard is
closed. Search, pinned order and the quick access sheet share one catalog.
Saved pins survive offline operation. The earlier dashboard remains under
Overview. 237 Flutter tests passed. Signed build 1798058174 is published. The local and
Tailscale updater APIs and full download digest passed. Physical phone
acceptance remains pending. See `docs/phone-navigation.md`.

**Project chat handoff (December 22).** An explicit project or matching
session slug activates the project fallback. Automation and specialist skills
still run first. An unmatched first decision passes the original request and
compiled conversation to the selected engine, with its existing model and
session binding. The backend answer returns without router rewriting. Auto
honors the router's enabled backend choice or prefers Claude, Codex, then
Gemini. Qwen remains chat-only. Protected playbooks, disabled pins and
attempted tools cannot silently trigger fallback. Per-request measurement
questions can skip the router, keeping quoted commands out of automation
matching. This path asks the agent to investigate and still consumes backend
tokens. See server/project_handoff.py and server/tests/test_project_handoff.py.

**Progressive context and multilingual routing (December 22).** Exact
automation routing now has a local nearest-example fallback for selected
Telugu, Hindi and English phrases with deterministic action and target checks.
Focused device requests load the relevant catalog and verified single actions
can return their receipts. Ordinary drafts can omit unrelated older material.
Replies, corrections, active tasks and tool escalation retain full context.
No stored history is removed. Per-call usage tracks component character counts
and cached input when reported. Disable with GAJALA_PROGRESSIVE_CONTEXT=0.
1,014 server tests passed. Synthetic results, limitations and reproduction
instructions are in `docs/progressive-context.md`.

**Fast device commands (December 22).** General chat now recognizes
start/stop and enable/disable across named switches, groups, Mac Bluetooth,
flashlight and Do Not Disturb, plus common timer, media, app, Mac and phone
phrases. A bounded cache reuses compiled Hassil grammars. Cached home targets
are resolved again against the live catalog before execution. Unambiguous
phone requests still require the live app and its permission checks. Switch
status reports show the age of a confirmed device reading and label the
current state unverified after 45 seconds. Readings over one day old, from
unreachable devices or without confirmation are withheld. Write success still
requires a fresh matching observation after that command. Startup preloads
the local matcher without contacting devices. Release #98 localhost checks
showed 80 ms to first status progress after restart, then 30 ms and 18 ms
on later requests. This prompted moving compilation to startup.
The existing asynchronous stream worker sends a pending label first, then
the tool trace and one final reply after the executor returns. Acknowledgement
is never proof of completion. Disconnects preserve the worker and operation
receipts still prevent replay. Run diagnostics distinguish acknowledgement,
matching and execution time. The playbook review endpoint aggregates direct,
contextual and regular automation routes without copying prompts. Review
fallbacks manually before expanding supported actions. Keep confirmation and
planning for sensitive, compound or scheduled requests.
928 server tests passed. Read-only routing against 48 live switches matched
288 individual and 108 room commands with zero wrong targets. Median single
switch match was 0.23 ms with a warm cache. These timings exclude physical
device operations. Simulations verified progress, uncertainty and deduplication.
Physical device and phone display checks remain separate. Disable the direct
route with FAST_COMMANDS_ENABLED=0 and restart.

**Follow-up latency (December 22).** Release #96's live synthetic chat
routed two standalone questions to Gemini in 1.9 and 2.1 seconds. The
intervening follow-up used Codex twice in 15.2 seconds. Questions referring
back with words such as “that” now resolve continuity before drafting.
Confirmed continuations, corrections and retries go straight to full context.
861 server tests passed including one-call coverage for that exchange.

**Automatic Gemini answers in General (December 22).** On the owner's Mac,
`GAJALA_GEMINI_CHAT=1` opts into Gemini 3.1 Flash-Lite for short standalone
knowledge questions. The key is stored separately by `scripts/set-gemini-chat-key`.
Only the current question and fixed instructions go to Google's API. Local
filters are heuristic and cannot detect every private detail. Contextual turns,
quoted replies, files, coding and actions retain the usual routing. In chats
with history the continuity check runs before transmission. Gemini can answer
or defer to the full router. It cannot supply executable tool calls.
Quota errors pause requests for 60 seconds. Transport failures pause for
30 seconds. A four-second deadline bounds the attempt. Codex takes over with
the original chat context. Run diagnostics include `gemini_status`, `gemini_ms`
and the fallback category. Set the flag to 0 and restart to disable automatic
routing. Explicit `/quick` stays answer-only and isolated on both providers.
The prior synthetic benchmark measured a 1.052 s median for seven Gemini
answers and three successful handoffs. It did not assess factual accuracy.
857 server tests passed with simulated HTTP errors and cooldown recovery.

**General chat latency (December 22).** Straightforward conversation in
General uses the configured model with the same conversation package, persona
and a smaller answer-only prompt. Jev continuity runs alongside the draft.
Corrections, continuations and tool requests discard that draft and go through
the full router. Quotes, continued work, project chats and known tool requests
keep normal routing. Standalone presence checks only acknowledge receipt.
Set `GAJALA_COMPACT_CHAT=0` and restart to disable. Run context records
`compact` and `compact_fallback` in routing timings when applicable.
Model and continuity timings may overlap.

782 tests passed. Alternating eight synthetic questions without Jev reduced
median input from 13,207 to 6,895 tokens with similar latency (3.81 vs 3.83 s).
Six paired synthetic conversations with Jev had medians of 8.12 vs 7.08 s.
Provider timing varies. Results exclude phone transport. The optional
`scripts/benchmark-gemini-chat.py` only sends fixed synthetic examples.
`python3 scripts/set-gemini-chat-key` stores a separate private benchmark key.
Saving a key alone never changes ordinary chat routing.

**Routing latency improvements (December 22, based on release 93).**
Exact standalone requests for reminder lists, queue views, project information,
ports, Mac stats and deployment history use existing tools and operation receipts
directly. The fast-command setting and confidence threshold apply. Quoted or
ambiguous lookups retain normal routing. The Mac CPU sample runs off the event
loop. Defined project handoffs skip a discarded routing call. Conversation
extracts share source text across labels, and Jev checks continuity only when
there is prior history. Run context includes `routing_timings` in milliseconds
and a routing call count, with tool durations still recorded per step.

735 tests passed. In an isolated shell benchmark using disposable data, the
release 93 Luna baseline ran once per prompt. The new route ran 15 times each.
Deployment status went from 13.79 s to 14.7 ms median, reminder list from 4.44 s
to 3.7 ms, current project from 7.32 s to 2.8 ms. Queue lookup previously
reported unavailable after 7.03 s and now read an empty queue in 3.7 ms median.
All 60 new reads returned the expected result with zero routing model calls.
These samples exclude app/network transport and do not measure open-ended chat.

**Gajala playbooks (December 22).** Interactive shell turns can use one of
24 reviewed procedures from `server/playbooks`. Local selection considers the
request and quoted or recent user context. On a miss the router can read one
named procedure. Fast commands retain their direct path. Known intent conflicts
are checked before dispatch, and partial device results retain executor evidence.
Existing permissions and confirmations still apply. The read-only
`project.deployment` tool distinguishes verified runtime releases from merges.
Authenticated `/api/assistant/capabilities` includes mode and catalog.
`/api/assistant/playbooks/review` aggregates routing, failures and correction
signals for manual review. Suggestions never edit procedures. Set
`GAJALA_PLAYBOOK_MODE` to `live` (default), `shadow` (record local choices and
would-block events only, existing execution continues) or `off`, then restart.
695 server tests pass. Device actions were simulated. Routing replays measure
first choices only and live task completion still needs observation.

**Claude login stability (December 15).** The Mac's shared Claude CLI login kept
being revoked. Many server-started Claude runs (coding, trading, catalog, quota,
Night Shift) renewed the same single-use refresh token, and parallel renewals
can cancel the login. Server runs now use a long-lived `CLAUDE_CODE_OAUTH_TOKEN`
(`claude setup-token`, in `.env`). That token is inference-only and loads no
claude.ai connectors, so broker runs (trading reads/orders, research routines,
broker_guard discovery, and the `/usage` quota refresh) drop it via
`config.connector_login_env()` and use the
keychain login, one broker run at a time. A real token request passed; the cause
is inferred from evidence, not proven. 560 server tests pass.

**Save files to the phone (December 14).** Files from the Mac (Library → Files,
chat file cards, Work results) previously downloaded only into Gajala's private
storage: viewable in the app, invisible to the Files app and other apps. The
file viewer now has View and **Save to phone**, which copies the file into the
public `Download/Gajala` folder through Android's MediaStore (Android 10+, no
storage permission). Native `FileSaver.kt` on the `gajala/files` channel only
exports files inside Gajala's own storage. 2 new app tests; 232 pass.

**Codex routing (December 3).** The default main orchestrator uses the signed-in
Codex CLI with GPT-6 Luna and low reasoning effort. OpenAI API and local Qwen
remain backups. Routing calls use ephemeral sessions and a private scratch
directory. Coding session bindings and notes, reminders and diary preferences
are independent. Codex shell decisions use a strict call-or-reply output schema.
Both model-status endpoints report the configured router.
**Owner Buy button (November 24).** Library → Trading shows Buy on each
confirmed, research-eligible name (Remove OK moved to its ⋮ menu); chat has
`/trade buy <SYMBOL> <dollars>`. The Mac prices the amount at the live ask into
whole shares and creates an ordinary ticket through the same gate (caps, cash
floor, mood ceiling, confirmation); the Approve sheet opens next, and live
orders still need the fingerprint + paired-phone key. `POST /api/trade/buy`
requires the paired phone's key. The shell agent still cannot reach trading.
10 server + 3 app tests; 556 server and 230 Flutter tests pass (the known
`test_notification_reply_approves_through_the_api` failure predates this).

**Widget, Terminal, and phone file transfer (November 19).** Mac Lock and
Wake use explicit background widget actions; only Ask and Brain dump open the
app. Codaur has compact rows and separate stale indicators. Terminal keeps
Enter beside the editor and supports paired, masked submission at Claude's code
prompt. Private exchanges are withheld from the replay buffer and audit.
Android share and Files picker transfers go to the Mac's Phone inbox with
bounded streaming, immutable receipts, and explicit chat attachment.
Release #85 and signed build 1795118760 are live. Server checks and the
Tailscale transfer smoke test pass. Physical-phone acceptance is pending.

**Personalized wake word (November 17).** Voice settings → Teach my voice
uses three pronunciation examples and replaces only unusable clips. A pretrained
openWakeWord speech encoder and LiteRT compare local speech features against
the saved examples. No recordings are retained. Profiles are versioned, stored
outside Android backups, and enabled by enrollment for unlocked wake only.
Optional practice, add-example, and reset flows are available. The legacy
detector remains the locked and failure fallback. Synthetic near-match checks,
native clip quality checks, and 225 Flutter tests pass. Real-phone wake
accuracy, false wakes over two hours, delay, and battery still need measurement.

**Voice assistant upgrade (November 17).** The voice sheet keeps a 20-second
first-command and 12-second follow-up window across early silence callbacks.
Confirmations require fresh final speech. Voice settings rank installed offline
Indian English voices and separate audition from saving. Passing 15 local
enrollment samples switches the active wake phrase from “Hey Gajala” to “Gajala.”
Opt-in locked voice uses a separate Android activity and on-device recognition.
It accepts a fixed set of phone commands and confirmed calls to selected
contacts. Allowed results archive through the voice journal after unlock.
Phone commands include named countdowns, battery, exact media volume, and
verified media-session controls. 223 Flutter tests and native command policy
checks pass. Lock-screen compatibility, wake accuracy, battery impact, and
call and timer delivery on a physical phone remain unverified.

**Markdown reading view (November 17).** Coding and research results, trading
reports and memos, and authenticated Markdown file previews use a shared native
reader. It supports GitHub Flavored Markdown, selectable text, horizontally
scrollable tables and code, and source copying. Inline worker attachment markers
still open file cards. Embedded images show their descriptions. The file reader
labels the 128 KiB preview limit and keeps the full local file available to open.
219 Flutter tests pass. Physical phone acceptance remains pending.

**Conversation authority and widget recovery (November 17).** Conversation-bound
coding sessions now use conversation + canonical workspace + engine, cannot follow
newer Mac sessions, and reject cross-chat native-session attachment. Legacy shared
pointers and all transcripts remain readable; ambiguous bindings start fresh with
saved context. One bounded, source-labeled context package follows router fallback
and coding delegation. Extractive user-source state, historical coverage and typed
observations preserve corrections without promoting assistant prose to facts.
Interactive turns serialize before message insertion; task snapshots and revision
checks protect newer corrections from older completions. Explanations no longer
fail keyword-only execution checks. Shared Quick access opens Terminal/Trading
from all four tabs. Live acceptance found Claude quota wording `5-hour`, now
recognized with its reset time instead of a generic provider failure. Widgets use an awaited app-owned worker with interrupted-job
non-replay, duplicate coalescing, queued launch routing, explicit stale/failure
states and copyable bounded diagnostics. 543 server and 216 Flutter tests pass
(one previously documented trading test excluded); release APK compiles. Physical-phone
background/launcher acceptance remains pending. See `docs/conversation-authority.md`.

**Reliability incident repair (November 17).** Diagnosed project-chat failures:
expired/unrefreshable Claude OAuth credentials, unsupported Gemini CLI presented
as a login problem, raw resumed-session telemetry mistaken for a fresh bill, and
typed slash commands entering the model loop. Native Claude status can report
saved sign-in while a real tool-free request fails OAuth refresh. Auth checks now
separate saved credentials from provider verification; failures do not trigger a
same-provider model retry. CLI errors retain the diagnostic without cumulative
session telemetry, including historical context; explicit slash commands dispatch
to their registered skills, and partial recovery retains useful coding reports.
524 tests pass with one trading test failure reproduced unchanged on live #78.
Claude was updated to 2.1.326; after owner-completed sign-in, a real tool-free
provider request passed. Recurring token invalidation is not claimed resolved.
Mac sleep is disabled, power schedules are empty, autorestart is off and requires
owner/admin activation. November 17 ResetCounter records undervoltage-named boot
faults; exact physical cause is unproven. See `docs/reliability-incident-2026-11-17.md`.

**Gajala Trading screen (November 13).** Library → Trading is the owner's
view of the desk: mode/pause switch, account and today's spend against the cap,
tickets with plain-language Approve/Reject (live: fingerprint + paired-phone key),
holdings, the watchlist with one-tap owner confirmation, research memos and
reports (read-only, `memos/` and `reports/` only), recent activity with the
rule that stopped a ticket, and the safety rules. Trade alerts open the ticket
sheet; pushes open the screen. Backed by `GET /api/trade/overview` (account read
cached 60 s, last value kept on a slow read), watchlist confirm, pause/resume and
`/api/trade/doc`. When the desk is off the screen explains how to start in paper.

**Trading desk (November 13).** Built on `feat/trading-desk`; not merged or
deployed, off by default (`TRADING_ENABLED=false`), paper mode by default. The
desk (`server/trading/`) takes order proposals from a separate research project
(`FINANCE_PROJECT_DIR`, default `~/Projects/finance-agent`) through three small
JSON files, checks each against coded rules (`risk.py`: stocks only, whole-share
limit orders, per-order and daily caps, 5 positions, 25% per name, 20% cash
floor, market-mood ceiling, drawdown brakes, watchlist name must be marked
ELIGIBLE) and stores it as a ticket (`server/db/trading_store.py`, audit trail).
The owner approves with `/trade approve <id>` or a reply to the ticket alert;
the gate runs again at approval. `trade` is not exposed to the shell agent.
Paper mode simulates fills. Live mode submits through a tool-restricted headless
Claude run against the Robinhood connector (`robinhood_cli.py`) and has only
ever run against a stub: the first real order is an owner action. Quotes come
through a read-only restricted run and are bounds-checked. Coding and Night
Shift Claude runs are now denied broker order tools (`config.claude_deny_args`).
Not built: Approve/Reject buttons in Gajala, a direct market-data feed.
Review hardening (`fix/trading-desk-review`): a buy also needs the owner's
`/trade watchlist confirm SYM`, not only research's ELIGIBLE; live tickets are
approved only with the paired phone's key (`X-Shell-Device`), so Telegram and
`/trade approve` work in paper only; TRADE_AUTO_APPROVE is ignored in live; the
research run's files are confined to its project with a broker read allowlist;
Night Shift runs with `--strict-mcp-config`; other brokerage connectors found by
`server/broker_guard.py` are denied whole to coding runs; the executor pauses if
another recent order in the same name appears; only "approve"/"yes" approves.
`test_scheduler_daily_delivery_advances_across_dst` fails when run between
midnight and 09:00 local; that predates this branch.

**Confidence-gated command execution (October 30).** Implemented and tested on
`codex/confidence-command-router`; production activation awaits explicit approval
after automatic deployment review blocked it. The prepared HassIL fast path
executes reviewed, uniquely matched commands strictly above a configurable
0.80 policy-score threshold; unresolved/contextual/sensitive cases retain the
regular assistant. Scores are conservative routing tiers, not calibrated model
probabilities. Live-catalog named and room lights/fans, Mac controls/verified
volume, and supported streamed phone actions reuse durable receipts and traces.
Failed/uncertain execution never falls through into a second attempt. Both paths
reject lights-to-fan substitutions; room actions preserve requested categories.
401 server regressions pass; read-only historical replay yields 19/67 fast
candidates. Physical command latency remains an acceptance check. Configuration
and scope: `docs/confidence-command-router.md`.

**Gajala Terminal (October 14).** Library → Terminal runs live zsh sessions on
the Mac with streamed, resumable output (`/api/shell`, `server/remote_shell.py`).
Gated by the API token plus a new single-device pairing key (trust on first
use with a push alert; other clients refused), `REMOTE_SHELL_ENABLED`, a
biometric prompt on open, and an input audit log that omits echo-off input.
Interactive prompts: the Mac reports line / keys / secret input mode, and the
phone switches to a key pad (arrows, Enter, Esc, Ctrl) or a masked field;
pagers are off. Not a skill, so the agent/Telegram cannot reach it. Mac admin:
`scripts/remote-shell`. Details: `docs/remote-shell.md`.

**Project picker repair (October 12).** Projects load independently of model
and session discovery and appear first, with accurate loading/error/retry states.
Model refresh no longer delays or disables project selection. Chat startup uses
lightweight model settings without CLI discovery. Explicit project-picker taps
open that project's history and persist the selected chat, including from an
independent conversation; automatic context changes retain independent chats.
Six navigation/loading regressions pass; 351 deployed server tests and 179
Flutter tests pass. Clean restart health passed; lightweight settings returned in
0.02 seconds and all 33 projects loaded. Signed APK 1791866981 is published.
Details: `docs/project-picker-regression.md`.
Switching from Library → Projects now opens that project's chat in every open
Gajala chat (the Chats tab no longer keeps the previous thread), and a chat that
followed an agent's mid-turn switch is saved and no longer dragged back to the
old project on resume; resume follows only a real change to the server default.

**Live model catalogs (October 12).** Gajala discovers coding choices from
signed-in Claude/Codex/Gemini CLIs and installed Ollama models, with fifteen-minute
refresh, manual refresh, explicit stale failures and resolved Claude aliases.
Removed static Codex injections and Gemini 2.5-only choices; exact Gemini IDs
are preserved. Coding choices and everyday routing are labelled separately.
The recent fan request succeeded; its fallback was consistent with the former
60-second routing timeout, now 120 seconds with explicit timeout diagnostics.
Future releases still require provider account access and compatible CLI updates.
Updated installed Codex/Gemini CLIs; fresh catalogs now include GPT-6.1 Sol
and Gemini 3.8 Flash. Signed APK 1791843632 is published. All four live catalogs
refresh successfully; existing pins remain intact. Details: `docs/model-catalog-sync.md`.

**Gogon home integration (October 11).** The `home` skill routes chat and voice
requests through Gogon's existing local service, preserving its single panel
session and keeping the panel PIN outside Gajala. Library → Home provides rooms,
lights/fans, dimmers, thermostat forms, status/troubles and garage controls.
Device names resolve from live catalogs with ambiguity checks. Lighting schedules
execute in Gogon in local time, with deterministic equivalent-schedule IDs.
Garage movement requires fresh on-phone physical-presence confirmation; direct
UI tickets expire after 30 seconds and are consumed before execution. Final
position requires a newer door-sensor report, otherwise it remains unverified.
Offline voice home commands report no action sent instead of using the text
model to invent completion. No alarm arm/disarm, sensor bypass or door locks
are exposed. Gogon now reports
actual read timestamps separately from optimistic command acknowledgement.
Stale panel data blocks commands; unknown/unreachable/partial results stay visible.
341 server, 173 Flutter and 3 simulated driver tests pass; Home analysis is clean.
Live catalogs and read provenance verified; physical actions were not exercised.
Usage and phone acceptance steps: `docs/gogon-home-integration.md`.

**Widgets and Claude quota refresh (October 9).** Codaur's home-screen widget
separates token activity from 5-hour/weekly quota meters, shows unavailable values
and refresh failures explicitly, and includes relative update age. Mac controls
use a compact labeled 2x2 layout. Claude's old statusLine-only snapshot stopped
updating during headless runs; the server now refreshes through a bounded native
Claude `/usage` terminal without sending model prompts or reading credentials.
Only rounded native quota percentages, available reset times and capture time
are saved. Refreshes coalesce for five minutes; stale capture values are hidden,
and trust/login/CLI failures are visible. The Codaur app shows quota freshness.
The terminal parser is pyte; deployment requires the updated requirements.
Native quota refresh and both resulting API windows verified on the Mac.
Validation: 315 server tests and 158 Flutter tests pass; changed Dart analysis
is clean. Signed Android build 1791564026 compiles the Kotlin/resources.
Physical-phone launcher appearance remains an acceptance check.

**Native Library controls (October 8).** Library uses compact grouped cards with
48-pixel icon rows and intentional ordering. Ports has filtering, process details
and confirmed SIGTERM with live listener/PID revalidation. Reminders supports
schedule presets, editing, cancellation, daily recurrence, explicit IANA timezone
and linked-note stop conditions; new schedules default to the server timezone.
Files browses folders and stages durable authenticated previews/downloads on tap.
Sessions filters CLI histories, displays bounded transcripts and continues the
exact native session in a new independent conversation with its original engine.
Context, Errors, Auth, Firebase and Fix have explicit action forms; coding engines
use task forms with project selection and streamed results. Existing native Work,
project/model, phone settings and system screens are reused. Server regressions:
310 passed; Flutter regressions: 153 passed; changed-screen analysis clean.
Physical-phone ergonomics remain an acceptance check.

**WhatsApp-style quoted replies (October 8).** Quotes now render inside the
reply bubble with a colored left bar, separate sender name and bounded two-line
preview; the composer uses the same treatment. Old saved research replies split
the embedded question into this quote at display time without rewriting history.
New research replies rely on their stored source-message relation instead of
repeating the question in the body. Existing delivery receipts stay immutable.
14 focused Flutter gesture/layout/quote tests and 11 research tests pass;
physical-phone appearance remains an acceptance check.

**Chat comfort and visible Work results (October 8).** Gajala opens Chats first,
with Work / Library / Alerts destinations and consolidated Settings. Right-swipe
Reply preserves long-press selection; fenced-code messages expose Reply explicitly
so horizontal code scrolling stays intact. The compact composer uses Message…,
one attachment/dictation menu and mic/Send switching, with bounded multiline input.
Work separates Running / Needs you / Results / All and opens full reports, partial
outputs, immutable downloadable files and attempt timelines. Diagnostics are bounded,
redacted and retained for 30 days / 20 attempts. Queue creation accepts idempotent
request IDs and exact conversation/message origins; receipt-guarded background
results return to that message. Repository preflight and recovery explanations are
honest for Mine/Auto and legacy escalations. Alerts become read individually; exact
result notification links survive cold launch. Existing updater discovery is retained.
291 server tests and 139 Flutter tests pass plus final cold-start routing checks;
failure finalization also retains captured stdout/stderr (9 focused tests pass);
signed build 1791504833. Physical-phone acceptance remains. Delivery details and
remaining general offline-cache work: `docs/gajala-ux-and-work-plan.md`.

**Conversation baseline implementation (October 8).** Gajala now opens/restores
an independent General chat, offers New conversation and a history picker,
and preserves legacy project chats. Reply carries a server message ID,
quoted source, and reply relation through queued/offline retries. Assistant and
background research replies link to their originating user message. Text and
voice share the selected conversation; project changes update execution context
without moving independent chats. Local FTS search, exact message/file sources,
and provenance-aware reply context feed routing. Separate domain procedures and
typed context tools are exposed at `/api/assistant/capabilities`; legacy skills
remain compatible adapters. Durable operation leases/receipts block uncertain
replays rather than repeating side effects. YouTube Music now probes its actual
browser/session capabilities before direct playback requests, keeps connections
through verification, requires advancing playback position, and retains bounded
last-attempt diagnostics on the phone. Official-app catalog search and real-phone
playback remain unverified; no companion player is silently substituted.

Substantial public research now uses immediate durable background jobs, with
30-minute default/60-minute maximum runtime, stop/restart recovery, and a later
reply linked to the original question in the same chat. Research cards refresh
while chat is visible. Attachment jobs preserve refs and wait for explicit
provider-handoff approval. YouTube Music now offers optional package-scoped
Accessibility control to search/select a matching song or collection and press
Play, followed by media-session verification. Other apps are excluded; phone
UI compatibility remains unverified. Wake-word enrollment records five positive
clips, two negatives, and a holdout locally to choose a bounded safe sensitivity
profile. Clips are memory-only; this calibrates the existing detector rather
than retraining weights or authenticating a speaker. Mac Lock uses macOS's actual
lock shortcut and reports fallback honestly; widget tool failures no longer show
success. Wake keeps the display awake for a minute but macOS still requires its
normal password/Touch ID when locked.

Local voice commands now have a durable on-phone transcript journal and are
shown in the same project chat, including spoken confirmation exchanges and
outcomes. Completed logs sync through an idempotent storage-only API; reconnect
never replays calls/music. Interrupted turns remain visible, and offline logs
are retained without the command outbox expiry. Named-contact confirmation
speaks the name once; number suffixes are used for ambiguous contact selection.
Music requests visibly launch the targeted app with the original query again,
with a best-effort search fallback and no unverified playback success claim.
Real-phone behavior remains an acceptance check.

Playback diagnostics now distinguish notification-access approval from Android
media-session availability, expose the reason in voice settings, and recheck on
resume. A failed session query no longer claims permission is missing.

**Hands-free voice completion (October 6).** Voice calls resolve contacts locally,
ask spoken confirmation, and use Android CALL only after a fresh yes; permission
prompts require confirmation again. Voice mode listens for follow-ups and cancels
pending actions on close/background. YouTube Music receives a playback request,
with success reported only when matching changed playback is observed through
optional notification access; unsupported/unverified handoffs stay explicit.
Indian English TTS voices can be previewed and saved; male is preferred only when
the installed engine supplies gender metadata. Real-phone acceptance is pending.

**Phone actions, Google-Assistant style.** The `device` skill
(`server/skills/device.py`) parses one short command into a validated
`action.*` request sent over the phone bridge, so typed chat, voice and
multi-step agent plans can: set alarms/timers (with labels), play music by
search (Spotify / YouTube Music / YouTube), send media keys, change volume,
open any installed app, compose an SMS or WhatsApp message (owner taps send),
send an SMS directly, dial a contact, add a calendar event (confirmed on
screen), toggle the flashlight, open Wi-Fi/Bluetooth/internet/volume/NFC
panels, navigate (incl. saved home/work), toggle Do Not Disturb, read the
notification shade, and open the camera. The phone side is
`lib/core/device_actions.dart` plus native `DeviceActions.kt` (flashlight,
media keys, volume, DND, `GajalaNotificationListener`, SMS, app list,
settings panels, play-from-search). Direct SMS, DND and reading notifications
are off until enabled in Phone abilities (DND/notifications also need Android
access, opened automatically). Voice mode parses the simple phrases on-phone
and runs them through the same module, so they work offline. Contact names
are resolved to numbers on the phone. Adds SEND_SMS and
ACCESS_NOTIFICATION_POLICY.

**Per-reply token and cost details (from OpenClaw's message info).** Each
shell turn tallies every model call it makes — the routing brain (Claude CLI,
OpenAI, Qwen), nested reviews, and the coding CLIs — in a per-turn ContextVar
(`server/run_usage.py`), stored as `runs.usage` and returned by
`/api/runs/{id}`. Gajala's expanded "What it did" strip shows totals, cost
where the provider reports it (Claude CLI; Qwen = 0) with "+ unpriced calls"
when some are not priced, and one line per call.

**Optional app lock (from OpenClaw's biometric lock).** Dashboard menu → App
lock on/off. When on (`lib/core/app_lock.dart`), `AppLockGate` wraps the whole
navigator, so chats, voice mode and the wake-word sheet are covered; it asks
for fingerprint/face/screen PIN on cold start and after >1 min in the
background, and the unlock dialog itself never re-locks. Turning it on needs
one successful unlock first. `MainActivity` is now a `FlutterFragmentActivity`
(local_auth requirement).

**Question cards (from OpenClaw's native question cards).** When the shell
needs the owner to pick between 2–6 concrete options it ends the reply with
`[[ask:{"question","options","multi"}]]`; `server/ask_cards.py` keeps one valid
card and drops malformed ones. Gajala renders it as tappable chips (multi:
tick then Send; "Other…" focuses the composer); only the newest unanswered
card is live. `/run` (Telegram, widgets) and push previews get a numbered
plain-text list instead.

**Phone abilities for the Mac agent (from OpenClaw's Android "node").** The
`phone` skill can ask the owner's phone for location, calendar events
(today/tomorrow/week, read-only), contact lookup by name, a photo the owner
takes, or battery status. No permanent connection: during a Gajala app chat
the turn sends a `phone_request` frame down the live `/run/stream`
(`server/phone_bridge.py`), the app answers via `POST /api/phone/result/<id>`.
Only `/run/stream` passes `phone_stream=True`, so Telegram/Night Shift/plain
`/run` turns are told the phone needs the app open instead of hanging. Each
ability is off until enabled (Dashboard menu → Phone abilities), Android asks
permission on first use, and every use leaves a note above the reply. Adds
location, READ/WRITE_CALENDAR (plugin requirement; never writes) and
READ_CONTACTS; no background location.

**Change review on the phone (from OpenClaw's `sessions.diff`).** The Gajala
chat's "Review changes" button opens `DiffScreen` over
`GET /api/projects/diff?project=` (`server/project_diff.py`): uncommitted and
untracked changes of the chat's project, per file with status, +/- counts and
numbered lines; binary files and renames are labelled. Long-press a line, tap
another to extend, then "To chat" drops `In \`path\` lines a–b:` plus a diff
block into the composer, or Copy. Read-only git with optional locks off; each
file and the whole response are capped by serialized size (≤400 KB) and
omitted files are counted, not hidden.

**Durable chat outbox (borrowed from OpenClaw's Android app).** Every Gajala
message, including ones queued behind a running turn, is written to
`<app support>/outbox/outbox.json` (`lib/core/outbox.dart`) before any network
attempt and removed when the server's first stream frame arrives. Connectivity
failures leave it as a "waiting for connection" bubble; it is replayed with the
same request id (server dedupe makes that safe) on chat open, app resume, and
every 30 s for all threads. Photos are copied into the outbox so they survive
restarts. Bounds: 50 messages, 48 h (expired ones are reported, not silently
dropped). HTTP error responses are not retried.

**Continue a specific CLI session from Gajala.** `sessions continue <id>
[message]` moves the chat to that session's own folder and pins that exact
session (`cli_session_pins`), so the engine resumes it even when it is not the
folder's newest; with a message it is sent there in the same step. The pin is
spent after one run. A coding CLI that is out of quota now returns a failed
`SkillResult` reading "<Engine>'s usage limit is reached. It resets around
<local time>…" (`server/usage_limits.py`) instead of `[claude error code 1]`,
the shell prompt forbids routing quota errors to `auth`, and the fallback note
names the real reason. A reply that claims a project/session switch when
nothing was rebound this turn is prefixed with a correction
(`outcomes.false_switch_claim`).

**Gajala voice (queue #25, phases 1–3 + on-device routing + offline).** The chat
composer has a dictation mic; dictated messages get their reply spoken. A voice
sheet (chat app-bar button, or long-press home once Gajala is the phone's
Digital assistant app) listens, routes, answers and speaks. Alarms, timers,
dialing numbers, maps and web search run as on-device Android intents; named
calls and "ask Google …" hand off to the Google app; anything touching Gajala's
world (notes, queue, projects, Mac…) goes to the same per-project shell thread
as the chat, so voice shares its memory. When the Mac is unreachable, an
on-phone Qwen3 0.6B (LiteRT-LM via flutter_gemma) answers general questions; the
phone downloads it once from the Mac (`GET /api/voice/model/file`, fetched onto
the Mac by `scripts/fetch-voice-model`), never from a third party. Because the
assistant role also makes Gajala the system speech recognizer,
`GajalaRecognitionService` forwards recognition to Google's recognizer so voice
typing keeps working phone-wide. Not yet built: TTS persona voice.
Unverified on a real phone.
**Hands-free "Hey Gajala" (queue #26)** is opt-in from voice settings.
`WakeWordService` is a microphone foreground service (persistent notification,
Android 14+ rules: startable only while Gajala is on screen, not restarted by
the system; every app open restarts it) that owns a headless Flutter engine
running `wakeWordMain` (`lib/core/wake_word.dart`) with sherpa-onnx keyword
spotting — open-source, on-device, no account or key. The phoneme-based zh-en
3M model (`android/app/src/main/assets/wakeword/`, ~5 MB) spells "Hey Gajala"
in eleven ARPAbet pronunciations, including the stressed "ga-ZIL-a" form the
owner actually uses (Google transcribed it as "Godzilla"/"gazella"). It releases the mic when the screen is off or
locked, in Battery Saver, and while Gajala itself listens or speaks. On
detection it opens voice mode directly when Gajala is on screen, via the
assistant session when Gajala is the default assistant, and otherwise posts a
"tap to talk" notification (Android blocks background activity starts).
64-bit ARM only. Synthetic-voice tests: 29/30 detections, ~1 false trigger per
6 min of deliberately similar speech; accuracy drops in background noise.
Unverified on a real phone.

Gajala chat now renders shared-file cards and fenced code with a Copy action.
`/files share <path>` stages readable files up to 200 MB in authenticated uploads,
so downloads survive project switches. Text/code and images preview on the phone;
other formats open through Android viewers. The update banner rechecks on resume,
pull-to-refresh, and every minute, so new builds appear while Home stays open.
Reliability hardening now preserves original requests and accepted corrections in
durable work packages, retains all request IDs for retry deduplication, and
classifies corrections separately from unrelated queued messages. Queued photos
retain attachments. Conversation memory supports scoped search and exact retrieval
(up to 40,000 characters with explicit truncation). Every ordinary shell exit
reports a completion state; unverified claims and exhausted loops cannot silently
complete work. Provider authentication failures are visible and cooled down;
Claude remains primary with OpenAI/Qwen fallback and optional Jev review.
Research jobs preserve current attachments and distinguish complete reports from
missing input, blocked, and unverified outcomes. Daily reminders retain timezone
and recurrence, deduplicate equivalent schedules, and may stop against an explicit
linked note. General Mac/browser automation and real-phone acceptance remain
separate follow-up stages, not capabilities claimed by this release.
The legacy APK download URL is served by a persistent launchd APK-share service,
bound to its configured tailnet address. Restore/install it with
`.venv/bin/python scripts/install-apk-share.py` when provisioning the Mac.
Optional Jev judgments support shell continuity hints and review shell-composed
completion claims against tool observations. Low confidence retains the existing
assistant; API errors/timeouts/quota failures open a 60-second fallback circuit.
Jev receives bounded recent conversation and observation excerpts; it does not
execute tools or replace the main brain. Shell passthrough exits also undergo completion review; direct slash commands
retain their existing text interface. Enable with JEV_ENABLED=1 and TYPESAFE_API_KEY in .env.
The first **Gajala continuous-assistant** slice is implemented: everyday shell
requests have durable work/event records and idempotent request IDs; corrections
steer the same work, Stop cancels it, restarts recover orphaned work visibly, and
the chat shows a compact status/action card. Tools can return structured outcomes;
legacy failure text is treated conservatively. Repository cloning is now a real,
verified Projects action (path + origin + HEAD) with deterministic routing and
optional activation. Failed actions cannot be rewritten as success. Run traces
record exact routing model IDs. Claude Sonnet is restored as the primary shell
brain, with OpenAI and Qwen fallback. The complete design and remaining Mac/
browser, research-handoff, and writing stages are in
`docs/gajala-experience-redesign.md`.

Working: full skill set (CLI runners, notes, diary, reminders, projects, ports,
sessions browser, filemanager, sysmon, usage, Mac control incl. Bluetooth +
wake/unlock). Shell agent with one-retry resilience + partial-result fallback,
plus an **OpenAI backup brain** (`SHELL_LLM_PROVIDER` auto|claude|openai) so it
keeps working when Claude usage runs out. Live-progress streaming over
`/run/stream`. **One pinned coding agent + one active native thread per project**
for claude/codex/gemini, with cross-model `.md` sync. Agent choice is stored per
workspace; Gajala resolves the newest thread from each CLI's own session store,
fallback models stay in that thread, and `scripts/project-agent` opens the same
agent/session interactively on the Mac (`SESSION_FOLLOW_NATIVE`); `general` home
base is the default workspace;
**per-directory app conversations** whose thread follows the active project
everywhere (incl. agent-driven switches) with confirm-to-move; pinned coding
engine **+ per-engine model** (claude opus/sonnet/haiku, codex gpt-6-astra/…,
gemini 2.5-pro/flash), switchable from the app or in chat ("switch to opus").
**Images** send + receive (screenshots to the agent, images back).
Telegram bot; Flutter app "Gajala" (light/dark) with FCM push end-to-end and
**15-second heartbeats on long `/run/stream` turns** so silent CLI work does not
lose the phone's HTTPS stream through an idle connection;
**shell tool-action compatibility** so model replies that put a registered tool
name directly in `action` execute it instead of surfacing an unknown-action error;
**10-minute coding turns** for Claude/Codex/Gemini so active build/deploy work
is not killed by the former generic 5-minute CLI timeout;
**polished, adaptive Android home-screen widgets** using launcher-safe
`RemoteViews` elements: a two-row Mac Mini remote
(Lock / Wake / Ask / Brain-dump) and a full Codaur widget with four provider
rows, quota meters, dedicated refresh, and local Qwen tokens. Ollama's exact
prompt/generated counts are persisted without prompt/reply content and exposed
through Codaur. **Codaur usage refreshes every 30 seconds while visible**, bypasses
caches, drops expired quota snapshots instead of presenting stale limits, and
avoids overlapping CLI requests when the screen first opens.
Night Shift jobs now use **versioned work orders** (outcome, approved plan,
policy, acceptance, phone-test handoff, and scope), explicit dependencies, and
recoverable Close/Reopen with history instead of permanent deletion.
Dependencies remain satisfied after a shipped/completed prerequisite is
archived, including repeated Close/Reopen cycles; collapsed task cards show IDs.
Rough queue utterances are saved as visibly distinct, non-runnable **Drafts**;
a Claude Sonnet **Refine** action expands them into complete work orders,
preserves the original wording + assumptions, and returns them held for review.
Gajala requires per-refinement confirmation and sends only the rough text—never
repo files or paths—to Claude.
That confirmation accepts optional owner instructions, and every active job has
a full manual editor for source text, type, structured fields, dependencies,
project, and engine; saving always returns it held for review.
Each active job also has a direct engine picker: Auto lets the queue orchestrator
choose from live quota/availability, while Claude/Codex/Gemini pin the job.
Refinement classifies coding vs research: research jobs bypass Git and return a
sourced, read-only report (`completed`) without contacting anyone.
Coding jobs run in managed, isolated Git worktrees, so your active checkout may
have uncommitted work without blocking the queue; Night Shift never switches,
cleans, or stashes your live files.
`auto` now authorizes the complete lifecycle: successful coding jobs merge,
deploy, restart when needed, verify localhost + authenticated APIs + the actual
Tailscale endpoint, and push without waiting for the owner. A durable deployment
ledger serializes releases and exposes `merging/restarting/verifying/live` or a
precise failure state. Merge and runtime use managed deployment worktrees; the
owner checkout's files, index, HEAD, and branch ref are never used or changed.
Rollback switches launchd to the previous verified runtime without resetting the
owner repository. Persisted `running` jobs with no live worker are failed clearly
at startup and by the queue watchdog. The fix agent uses the same coordinator
and an isolated repair worktree.
An always-on **Queue Supervisor** now audits work every minute, independently of
the overnight build window. It recovers orphaned workers, classifies failures,
rotates recoverable retries across installed engines with a three-attempt budget,
and rebuilds failed Auto deployments against the live base. Only exhausted
recovery or genuine decisions escalate. Every task exposes `Why paused`, `Next
action`, attempts, and retry timing; Gajala refreshes Tasks every 20 seconds and
shows working, recovering, held, and genuinely blocked counts.
The supervisor also maintains a durable **Project Awareness registry** from the
live skill manifest, authenticated API surface, Gajala screens, test evidence,
completed queue work, and verified deployment commits. New, edited, and refined
work is compared locally before execution and labelled New, Extension, Overlap,
Duplicate, or Already Live. Exact duplicates are recoverably closed with their
evidence; overlapping Auto work waits behind its owning task and reassesses when
that task ships instead of asking the owner to coordinate it. Evidence-only
sources inform refinement but cannot independently close a task. Gajala exposes
the decision, confidence, closest match, evidence, action, and registry count.
Brain Dump now uses compact cards and an app-bar Add action, so controls are
never covered by a floating button. **Move to queue** is fully wired: a todo
becomes one linked, held Draft work order ready for refinement, while the source
note closes recoverably to prevent duplicate conversion. Linked queue state is
shown on the note. The supervisor also recoverably archives exact feature/todo/
bug notes when Project Awareness has high-confidence evidence they are live.
Deployed on a Mac Mini via launchd + Tailscale. Battery alerts disabled on this
always-plugged host. **Self-healing `fix` agent** (codex-powered): describe a
bug from the phone → it diagnoses + makes a minimal fix on a branch, auto-builds
app-side fixes (`build` skill → APK link) and gates server changes for your OK;
`/fix ship` merges, and a detached `restart_guard` health-checks + auto-rolls-back
so a bad server change can't lock you out.
**Night Shift** (overnight autonomous build queue, opt-in via `NIGHT_SHIFT_ENABLED`):
queue coding tasks from the phone (`/queue add [auto|mine] [engine] <project>: <task>`);
while inside the night window the runner keeps one job per engine in flight so all
three subscriptions build in parallel on isolated `night/*` branches, quota-gated
by the live codaur read (an engine at/over `NIGHT_QUOTA_STOP_PCT` sits out until its
window resets). `auto` changes continue through merge, deploy, verification, and
push; `mine` changes stage for `/queue ship`; decision-heavy tasks self-flag
`needs_you`. A morning FCM/Telegram report summarizes what
was built, what needs shipping, and tokens spent per engine. Four brakes: the
window, `NIGHT_MAX_JOBS`, an optional `NIGHT_TOKEN_BUDGET`, and the per-job timeout;
a per-repo lock keeps parallel same-repo jobs from colliding.
Gajala drives it from a **bottom-nav shell (Home / Tasks / Alerts)**: the **Tasks**
tab splits Active/Closed work, opens the complete work order, and provides
run-now / stop / ship / close / reopen / retag actions, plus an in-app Night
Shift toggle + window/max-jobs. When a job needs
a decision it pushes a **question** to the phone (status `awaiting_input`); you
answer inline in the **Alerts** inbox and the job re-runs with your answer appended.
Every inbox-worthy event (needs-input, job deployed/failed, night report, "new
build ready", fired reminders) is logged **and** pushed through one helper
(`server/notifier.py` + `notifications_store`) so the Alerts tab (with an unread
badge) and the FCM push always agree. Endpoints: `/api/queue*`, `/api/notifications*`.

The deployment ledger now uses one canonical repo identity across owner checkouts
and worktrees. A rejected Git push remains `push_failed` (never falsely
`shipped`); the supervisor reopens and serially retries it by replaying only the
job's own delta onto the newest published base. An independent launchd watchdog
restores the Gajala API if the server service is unexpectedly unloaded, while a
restart grace window avoids racing verified deployments.

**Qwen is a backup brain, not the primary.** `QWEN_TASKS` now defaults to empty,
so routing runs `claude → openai → qwen`. A 3B local model as the primary router
cost more than it saved: off-schema decisions, a placeholder path copied out of
its own system prompt into a real tool call, omitted `action`, garbled replies.
It stays LAST so nothing dies when Claude and OpenAI are exhausted. Escalation
is enforced by `_is_usable_decision`, which accepts only a real decision
(`done`, `call`+tool, a bare tool, or a registered tool name as the action) —
accepting "any non-empty action" was what let bad output reach the user. Levers:
`SHELL_LLM_PROVIDER=openai` to conserve Claude, `QWEN_TASKS=notes,diary` to put
simpler work back on it. The run trace names the brains used
(`qwen:rejected -> claude`).

**The thread owns the project.** A turn resolves its project once (explicit
`project` field → the session id's `::<slug>` suffix → the persisted default) and
may change it **at most once, irreversibly**, via `projects switch` — which
rebinds only that turn and emits `[[switch:<name>]]` so the app moves the thread.
Only an explicit user switch moves the default for new threads. A turn gets 10
**productive** steps: repaired args, unknown tools, no-op switches and exact
duplicates are executed or corrected but not charged. Every turn writes a trace
that Gajala shows under each reply as an expandable
`4 steps · 38s · <project>` strip — the same widget that renders the live
progress, so what you watch is what you can reopen. Projects lists show real
paths, git branch and remote, and a failed switch fails loudly.

## Changelog (most recent first)

- **Reply voices (1798063100)** — Added three bundled previews, a persistent
  selection independent of Android TTS, guarded Gemini speech, in-memory
  Android playback and cancellation. Tests cover voice changes, stale replies,
  private content, quota errors, cached phrases and offline fallback.


- **Compact Notes cards** — Removed the action footer and kept confirmation
  dialogs and linked queue status. All 13 design checks passed. Android build
  1798061185 includes these changes and the Codaur redesign.

- **Gajala design preview** — Added note search and filters, clearer queue
  status and result actions, grouped settings, unread and reply filters,
  shared typography and branding. Coalesced Claude quota refreshes, guarded
  incomplete native displays and retained zero readings. See the design
  fixtures in `clients/gajala/test/design_test.dart` and server quota tests.


- December 23 — Published navigation build 1798058174 for all three Android
  architectures. Verified signing continuity and saved the previous APK.

- December 23 — Consolidated Library, Quick access and the dashboard skill
  picker into searchable Tools. Added customizable Chat shortcuts, alias
  search and offline recovery. Kept the existing screen routes and guards.

- December 22 — Route unmatched project turns to the selected backend.
  Keep the original request in the trace without copying the context package.
  Exclude the active message from historical retrieval and avoid duplicate
  Qwen history. Added 15 handoff regressions including quoted automation,
  native session reuse, disabled engines, timeout and specialist priority.

- 2026-12-22 — **Progressive context.** Added selective ordinary chat
  history, focused tool loading, local multilingual command proposals,
  validated completion replies, usage diagnostics and a synthetic benchmark.

- 2026-12-22 — **Automation startup and status.** Preloaded local rules,
  separated uncertain outcomes from failures and retained the last confirmed
  reading with an explicit age when an up-to-date reading is unavailable.

- 2026-12-22 — **Automation latency.** Expanded command grammar, bounded
  timer parsing and compiled grammar caching. Added live target revalidation,
  pending status in chat and aggregate fallback counts. Added 61 regressions.

- 2026-12-22 — **Contextual question latency.** Avoided a discarded Codex
  draft on likely follow-ups. Preserved the ordinary compact route when
  continuity is uncertain and retained prior Gemini replies in Codex context.

- 2026-12-22 — **Automatic standalone questions.** Added opt-in Gemini
  routing in General, Codex fallback and rate-limit recovery. Covered
  conversation continuity, request isolation, rollback and tool boundaries.

- 2026-12-22 — **Optional public questions via Gemini.** Added a
  single-question transport, explicit quick command, Gemini error handling
  and 28 tests using simulated responses.

- 2026-12-22 — **General chat latency.** Added parallel continuity checks,
  compact conversation prompts, direct presence acknowledgements and fallback
  coverage. Included a synthetic-only Gemini API comparison script.

- 2026-12-22 — **Faster standalone lookups and project handoffs.** Added
  bounded direct reads, timing diagnostics and source deduplication. See
  `server/tests/test_routing_latency.py` for the routing and safety checks.

- 2026-12-22 — **Reviewed playbooks for interactive turns.** Added 24
  procedures, pre-dispatch checks, physical outcome handling, recorded release
  lookup and aggregate review. No phone update or database migration required.

- 2026-12-15 — **Long-lived Claude token for server runs.** Stops server runs
  racing on the shared keychain login; connector runs keep the keychain login
  (the token loads no claude.ai connectors) and are serialized.

- 2026-12-14 — **Save to phone for Mac files.** "Download" kept files in app
  storage only; added Save to phone (Download/Gajala via MediaStore).

- **December 3** — Switched everyday orchestration to Codex Luna, with validated
  decisions, measured token usage, fallback traces and a separate routing model
  setting (`CODEX_SHELL_MODEL`).

- 2026-11-24 — **Buy button for the owner.** Trades could only start from
  research proposals; the owner can now pick a confirmed name and an amount.
  Same gate and approval as any ticket; nothing is ordered until Approve.

- **November 19** — Fixed Mac widget routing and compacted Codaur. Added fixed
  Terminal Enter with private code paste and authenticated phone-to-Mac files.

- 2026-11-17 — Added opt-in three-recording personalized “Gajala” detection
  with local LiteRT inference and a legacy fallback.
- 2026-11-17 — Extended voice listening, added offline voice selection and
  “Gajala” enrollment, and added opt-in locked voice and local phone commands.
- 2026-11-17 — Added a native Markdown reader to Work reports, Trading documents,
  and Markdown previews from Files, chat attachments, and Work artifacts.
- 2026-11-17 — Conversation-owned context/session isolation, reliable explanations,
  shared Terminal/Trading quick access, and widget background-worker recovery.
- 2026-11-17 — Diagnosed chat/provider/power failures; fixed deterministic slash
  dispatch, OAuth status/error semantics and misleading session-error telemetry.
- 2026-11-13 — **Trading screen and Approve/Reject in Gajala.** Fixed the gap
  where a trade alert opened nothing (so live tickets could not be approved at
  all). New overview/confirm/pause/doc endpoints; ticket header shows the real
  maximum cost (whole shares); readable report titles; alert text points to the
  app. 8 server + 13 app tests, incl. a 360-pt large-text layout check.
- 2026-11-13 — **Trading desk review fixes (`fix/trading-desk-review` → PR #50).**
  Verified against the real CLI: the research run could read and write outside
  its project (canary read, file written outside); now confined, and a buy needs
  owner confirmation of the name. Live approval required only the shared token,
  which can also start a coding run that writes proposal files; it now needs the
  paired phone. Auto-approve is paper-only. Night Shift loads no connectors
  (strict MCP; checked via the CLI's init message), coding runs deny other
  brokerage servers whole (whole-server deny verified). Executor checks for a
  duplicate order. 22 new tests; 103 trading tests pass.
- 2026-11-13 — **Trading desk (branch `feat/trading-desk`, not deployed).** New
  `server/trading/` (risk gate, desk, paper broker, Robinhood adapters, runner),
  `trading_store`, `trade` skill, `/api/trade/*` and a `trade_ticket` branch in
  the notification respond hook. Proposals enter only from the research
  project's outbox; there is no API to create a ticket. Found while building:
  bypass-mode Claude runs started by this server could reach the brokerage
  connector's order tools; they are now denied for the coding skill and Night
  Shift (verified against the CLI). Also verified live: read-only quotes through
  a restricted run, and one paper trade end to end. Short runs sometimes start
  before the connector is ready, so a run that made no tool call is retried and
  a timed-out run is killed; an unclear executor outcome pauses trading. 81 new
  tests. The live order path was never run.
- 2026-10-30 — Added confidence-gated production fast commands with safe normal
  fallback, room/category validation, original request receipts and scored traces.
- 2026-10-16 — **YouTube Music plays the song itself.** Every route so far only
  reached YouTube Music's search results: its play-from-search session is kept
  for Google's own clients, and the media-session nudge had been switched off
  for it. The Mac now looks the request up on YouTube Music's public web search
  (`server/music_lookup.py`, songs only, no account; `GET /api/music/lookup`)
  and the phone opens `music.youtube.com/watch?v=<id>` in the app, which starts
  playback the way a shared song link does, then verifies against the song's
  own title. Spoken nicknames (DSP, ARR, SPB) are expanded; vague requests and
  failed lookups keep the old search handoff. Unverified replies now quote what
  the player shows. 4 server + 3 app tests; real-phone playback unverified.
- 2026-10-16 — **Remote shell handles interactive prompts.** `gh auth login`'s
  arrow-key picker trapped the line-based input. The server now reads the
  terminal mode (canonical/echo) and the program in front, streaming `mode`
  frames; Gajala switches to a key pad with a send-as-you-type field for raw
  programs and a masked, history-free field for password prompts, with ordered,
  batched input and a manual Keys override. Pagers print through and
  GIT_EDITOR=true. The audit log no longer marks raw-mode keys as hidden: it
  records key names and character counts, never raw-mode text. 11 server and
  9 terminal widget tests; live check: gh picker navigated with ↓ and cancelled.
- 2026-10-14 — **Remote shell in Gajala.** Pty-backed zsh sessions (persistent
  cwd/env, Ctrl-C, prompts) streamed as resumable NDJSON with heartbeats, a
  Terminal screen with session picker, project start folder, quick keys and
  history. There was no device binding before; added one for the shell only
  (hashed per-phone key, one device, unpair from phone or Mac). 8 server tests,
  8 app tests, and a live end-to-end run on an isolated server (auth refusals,
  streaming, Ctrl-C, audit, no orphan shells after shutdown).
- 2026-10-12 — **Simpler chat settings sheet.** The project/model sheet's long
  project list and rows of engine/model/backup chips are now four labelled
  dropdowns (Project, Coding engine, model with inline refresh, backup), plus a
  collapsed "Continue on Mac". Routing/catalog prose removed; only stale or
  failed catalog states are shown. 9 picker widget tests, 182 Flutter tests pass.
- 2026-10-12 — **Chats follow project switches everywhere.** Library → Projects
  only moved the server, so the Chats tab kept showing the old project's thread;
  resume compared the server default with the open chat, and because agent
  switches never move that default it dragged a followed chat back to the old
  project (which was also never saved for a cold start). Explicit switches now
  broadcast to every open Gajala chat, followed threads persist, and resume acts
  only on a changed default. Codex's deployed-but-uncommitted catalog/diary/
  picker edits are committed so the next deploy cannot revert them. 2 widget
  regressions (fail before, pass after); 181 Flutter and 355 server tests pass.
- 2026-10-12 — **Repair project picker and visible chat switching.** Decoupled
  project/session/catalog loading, moved projects above model choices, added honest
  loading/retry states and restricted model refresh to model data. Added lightweight
  engine metadata for chat startup. Explicit picker navigation now opens/persists
  the project's chat, refreshes its engine label and dismisses after navigation.
  Six widget regressions pass, including history replacement and reopening;
  351 deployed server tests and 179 Flutter tests pass. Health and lightweight
  authenticated settings/projects verified; signed APK 1791866981 published.
- 2026-10-12 — **Synchronize native model catalogs.** Added prompt-free CLI
  discovery, bounded caching, stale/error metadata and manual phone refresh.
  Displayed resolved Claude versions and separate routing/backup configuration;
  preserved exact Gemini IDs and let unpinned Codex use its native default.
  Extended routing timeout and recorded timeout duration. Validation: 157 checkout
  server tests, 45 checkout Flutter tests and seven deployed catalog tests pass;
  checkout changed-file analysis is clean. All 348 deployed server tests and 173
  deployed Flutter tests pass; signed APK 1791843632 is published. Backend health
  and authenticated model API passed after clean restart.
- 2026-10-11 — **Integrated Gogon home controls.** Added home routing, native
  controls, lighting schedules and guarded garage approvals over the existing
  local service. Added actual device-read provenance to Gogon, conservative
  completion states, stale/unknown handling and a household voice-routing guard.
  341 server/173 Flutter/3 driver tests pass; read-only live catalogs verified.
- 2026-10-09 — **Redesigned widgets and repaired Claude quotas.** Added separate
  quota meters, unknown/stale states, update age and clearer Mac action tiles.
  Replaced dependence on old interactive statusLine captures with bounded native
  `/usage` refresh, preserving login credentials and avoiding model prompts.
  Added capture freshness, failure throttling, reset expiry and widget label
  regressions; native refresh and Codaur 5-hour/weekly output verified.
- 2026-10-08 — **Compact Library and skill-specific controls.** Replaced roomy
  Library rows and generic chat fallbacks with native Ports/Files/Sessions,
  a full reminder editor, and explicit command/task forms. Added authenticated
  bounded Library APIs, exact engine/session pinning, staged file previews,
  safe port termination and reminder validation. 310 server and 153 Flutter
  tests pass; changed screens analyze cleanly.
- 2026-10-08 — **Reply quotes moved inside the message.** Added a compact sender
  and preview block with a colored side bar to sent replies and the composer.
  Already saved research-question prefixes render as quotes without changing
  receipt/history data; future reports use the explicit source-message link.
  Focused Flutter and research regression checks pass.
- 2026-10-08 — **Preserve failure diagnostics at finalization.** Failure handling
  now leaves already captured worker stdout/stderr intact when no replacement
  logs are supplied. A regression exercises timeout output through finalization;
  the focused queue-result suite passes all nine tests.
- 2026-10-08 — **Chat comfort and visible Work results implemented.** Added
  swipe Reply, responsive composer and Chats/Work/Library/Alerts navigation;
  grouped settings and preserved updater visibility. Work now opens saved reports,
  downloadable immutable result files, partial output and bounded attempt logs.
  Fixed repository-preflight failure explanations and stale Mine/recovery states;
  added idempotent queue capture, source-message result delivery, exact result push
  links and individual alert read behavior. Server/Flutter regression suites pass;
  phone ergonomics and device-action acceptance remain separate checks.
- 2026-10-08 — **Implemented conversation baseline.** Added explicit quoted replies,
  independent conversations with persisted selection and legacy history access,
  shared voice/text chat identity, exact reply context and local full-text search.
  Fixed cross-installation memory scope and request retarget/duplicate research
  receipts. Added separate domain guidance/typed tool contracts and durable
  operation observation leases. Direct YouTube Music probing now tests advertised
  commands, holds the browser through playback verification, and requires advancing
  position; last-attempt diagnostics persist locally. Server/Flutter regressions
  cover reply isolation, queued project snapshots, recovery and deduplication.
  Real-device playback and UI acceptance remain required.
- 2026-10-08 — Reworked long research into durable background execution and
  original-chat result delivery, with cancel/restart recovery and bounded runtime.
  Added optional YouTube Music semantic UI control, actual playback verification,
  and on-phone wake-word sample calibration. Corrected Mac lock semantics,
  widget false-success reporting, and exposed Wake in the Mac screen. Real-phone
  music UI, recordings, and Mac Accessibility permission remain acceptance checks.
- 2026-10-07 — **YouTube Music actually plays.** The MEDIA_PLAY_FROM_SEARCH
  intent only opened YouTube Music's search results. Android's media guidance
  delivers play-from-search through the app's MediaSession
  (`onPlayFromSearch`, which must start playback immediately), so after the
  visible launch `VoiceActions.playMusic` now calls
  `transportControls.playFromSearch` on YouTube Music's session (needs the
  existing notification access) and keeps verifying the matching track.
  "X by Y" is sent as a structured song request (title + artist).
- 2026-10-07 — **Remote wake keeps the display on for 60 s.** The Mac had to
  be unlocked twice: Wake asserted user activity for 1 s, then the lock screen
  turned the display off ~10 s later, mid-password (pmset log: woken 13:28:01,
  Universal Control keys 13:28:09, display off 13:28:12). Wake now runs a
  detached `caffeinate -d -u -t 60`.
- 2026-10-07 — Reworked voice regressions: journal direct phone/offline turns in
  chat and sync logs without rerunning actions, including confirmation replies.
  Calls to saved contacts ask by name without reciting the full number twice.
  Restored visible music-app query handoff, removed the silent transport-only
  path and package-resolution precheck, and retained honest fallback status.
- 2026-10-06 — Fixed misleading music-permission diagnostics: check Android
  notification approval directly and report session-read errors separately.
  Voice settings show live status and refresh after returning from Android.
  Bare “Gajala,” prefixes now retain local voice routing. Phone verification
  remains pending; no claim that permissions alone ensure music playback.
- 2026-10-06 — **Hands-free calls, music completion, and Indian English voice.**
  Added local contact disambiguation and spoken call confirmation, permission
  retry confirmation, bounded listening and lifecycle cancellation. YouTube Music
  is the default voice music target; playback is verified through media sessions
  when access is available instead of claiming success after opening search.
  Per-turn phone handlers preserve voice confirmation for server-planned calls.
  Added installed en-IN voice preview/selection and regression tests. Device
  permissions, actual playback, and voice quality still need a phone walkthrough.
- 2026-10-06 — Fixed `phone`/`device` skills hanging for their full timeout
  when called through plain `/run` (Telegram, widgets): that path passes an
  event sink that never reaches the phone. Skills now use the sink only when
  the turn is marked `phone_stream`, so they fail fast with a clear message.
- 2026-10-06 — **Google-Assistant-style phone actions.** New `device` skill and
  phone module for alarms, timers, music, media keys, volume, apps, messages,
  direct SMS, calls, calendar events, flashlight, settings panels, navigation
  (saved places), Do Not Disturb, notifications and camera, from voice, chat or
  the agent. Sensitive ones are opt-in. 48 server + 25 app tests.
- 2026-10-06 — Collapsed run traces show "· N failed" in red, so a turn with
  failed steps no longer looks clean until expanded (from OpenClaw's
  "Worked for…" row). 1 app test.
- 2026-10-06 — **Token/cost per reply.** Usage tallied per turn and shown under
  each reply; cost only where providers state it. 4 server + 2 app tests.
- 2026-10-06 — **App lock.** Opt-in biometric/PIN lock over the whole app. The
  boot test now uses the secure-storage mock (the gate reads its setting before
  first paint, so a locked app never flashes content). 2 new app tests.
- 2026-10-06 — **Question cards in chat.** The agent can ask a multiple-choice
  question that the owner answers with one tap. 5 server + 3 app tests.
- 2026-10-06 — **Phone abilities.** The agent can read location, calendar,
  contacts, a photo or battery from the phone mid-chat, each owner-enabled and
  noted in the chat. device_calendar pinned to 4.x (3.9 uses removed
  `jcenter()`); the chat now finds its live bubble by role, not a fixed index,
  so notes can be inserted mid-turn. 9 server + 2 app tests.
- 2026-10-06 — **Review uncommitted changes from Gajala.** New diff endpoint
  and review screen with line selection that hands exact ranges to the agent.
  Size caps measure the JSON actually sent (budgeting on raw patch text let a
  real repo return 1.3 MB). 5 server + 2 app tests.
- 2026-10-06 — **Durable outbox for Gajala chat.** Messages that cannot reach
  the Mac (Tailscale drop, timeout, app killed mid-send) are kept on the phone
  and delivered automatically with their original request id instead of being
  lost. 8 new tests; existing controller tests now use a temporary outbox.
- 2026-10-02 — **Claude session access from Gajala fixed.** On 10-01 a request
  to use a Claude desktop session failed: Claude was out of quota (shown only as
  `[claude error code 1]`, then misrouted to `auth`), the fallback model's call
  went to `general`'s session instead of the named one, and it claimed "Switched
  to the UltraSync session" after only reading it. Added `sessions continue
  <id> [message]` with a one-shot session pin, plain usage-limit reporting with
  the reset in local time, CLI errors as failed `SkillResult`s (they were traced
  as ok), and a guard against unsupported switch claims. 14 regression tests.
- 2026-09-30 — **Wake word matched to the owner's pronunciation.** Real use
  woke ~1 in 10; the owner's attempts transcribed as "Hey Godzilla/Gisela/
  gazella", i.e. stress on a "ZIL/ZEL" middle syllable, which none of the five
  "JAH" spellings covered (0/30 on synthetic clips of that style). Added six
  such spellings: 17-18/30 on that style, 28/30 on the original, no added
  false triggers. Still synthetic-only; real-voice enrollment is the next step.
- 2026-09-30 — **"Hey Gajala" wake word (queue #26).** Microphone foreground
  service with a headless Flutter engine running sherpa-onnx keyword spotting;
  pauses on screen-off/lock, Battery Saver and Gajala's own mic use; opens voice
  mode via the app, the assistant session, or a tap-to-talk notification.
  Model/threshold chosen from TTS-voice tests (the gigaspeech BPE models failed:
  the mobile export crashes on sherpa-onnx 1.13.8, the standard one caught ~55%).
  Non-arm64 sherpa libraries excluded from the APK (+32 MB instead of ~100 MB).
  Not yet exercised on a device.
- 2026-09-29 — **Gajala voice assistant (queue #25).** Dictation mic and spoken
  replies in chat; a voice sheet with on-device intent routing (alarm, timer,
  dial, maps, web search, Google handoff) and Gajala-domain requests kept on the
  shared per-project thread. Registered `VoiceInteractionService` + session so
  Gajala can be the default digital assistant, with a forwarding
  `RecognitionService` so taking the role does not break phone-wide voice input.
  Offline fallback: Qwen3 0.6B on the phone, served from the Mac via
  `/api/voice/model*` (`VOICE_MODEL_PATH`). Router + speech cleanup unit-tested,
  endpoints tested; not yet exercised on a device.
- 2026-09-22 — **Files and code on the phone.** Added authenticated durable file
  sharing from Mac paths, phone download/preview/open cards, and copyable fenced
  code snippets. Binary files no longer render as garbled text. Download auth is
  restricted to the API origin, and authenticated redirects are rejected. Update
  checks now refresh on resume, dashboard refresh, and periodically.
- 2026-09-22 — **Reliability hardening across conversation and execution.**
  Preserved original requests/revisions in delegated work, historical request
  deduplication, exact searchable memory, classified continuations and queued
  attachments. Added explicit unverified completion, bounded duplicate recovery,
  provider health/cooldown diagnostics, and process-group cancellation. Research
  handoffs retain attachments and report honest completion states. Daily reminders
  validate dates/timezones, deduplicate schedules, and support explicit linked-note
  completion. Regression coverage exercises the audited failure classes; phone
  behavior still requires a real-device walkthrough.
- 2026-09-21 — Fixed update-button connection refusal: the APK existed but its
  port-8765 download service was absent. Added a repeatable launchd installer
  with automatic startup/restart, retaining compatibility with installed apps.
- 2026-09-21 — Added opt-in Jev continuity and completion review, pinned to
  jev-1.13.0, with bounded requests, automatic fallback and a quota/error circuit
  breaker. A rejected success claim gets one verification/revision opportunity.
  Tests cover unavailable, malformed, uncertain and successful decisions plus
  shell claim repair without repeating tool execution.
- 2026-09-11 — **Gajala begins carrying outcomes instead of isolated turns.**
  Added durable assistant work/events, request deduplication, correction steering,
  Stop, restart recovery, and a phone-visible work card. Added structured tool
  outcomes and conservative legacy failure detection so help/error text cannot
  become a success claim. Projects can now clone Git URLs, verify path/origin/HEAD,
  and activate the result in one action; the historical false-clone flow is a
  regression test. Traces name exact models, shell routing uses Claude Sonnet
  first again, and queue model confidence now accounts for task clarity, quota
  exhaustion, framework signals, and architecture needs. Full server and Flutter
  suites pass; real-phone verification remains.
- 2026-09-11 — **Gajala experience audit and redesign proposal.** Reviewed recent
  repeated requests and all 35 available app traces. Confirmed false clone
  claims, unsupported TV commands mistaken for attempts, untested permission
  explanations, lost research-to-queue scope, and weak writing revisions.
  Documented a continuous assistant design with durable work, typed outcomes,
  full context, bounded recovery, Mac/browser execution, and concrete phone
  acceptance cases. Proposal only; no service or app behavior changed.
- 2026-09-11 — **Codex upgraded to GPT-6 Astra.** Updated the Mac's Codex CLI
  from 0.144.5 to 0.154.0 and verified a real `gpt-6-astra` turn succeeds.
  Astra is now the default and first Gajala Codex preset, with its 1.05M context,
  128K output, reasoning tiers, and current token prices represented in the
  routing registry. GPT-5.6 Sol remains the lower-cost fallback; the lightweight
  shell router stays on its purpose-fit inexpensive model.
- 2026-08-17 — **Project switching made unambiguous, and every turn made
  legible.** "Switch to the deaf terminal project and check the status" spent all
  7 steps switching back and forth and answered none of it. Four defects:
  `shell.py` built its routing hints once before the loop, so after a mid-turn
  switch every later iteration still read "CURRENT DIRECTORY: general" and
  switched back; `_decision_text` json.dumps'd a dict arg so `{"switch":"x"}`
  reached the skill verbatim; the duplicate guard only fired for calls that had
  *timed out*, so an identical failing call was re-issued; and the system
  prompt's attachment example contained a literal `/path/img.jpg` that the local
  router copied into a real call. New `server/workspace.py` binds each turn to
  one project via a ContextVar and allows a single irreversible rebind, making
  the thrash structurally impossible. New `agent_runs_store` +
  `GET /api/runs/{id}` + `widgets/run_trace.dart` keep a reviewable record of
  what each turn did — previously the live step bubble was destroyed when the
  reply landed and nothing was persisted. `/api/projects` now reports real paths
  and git state; `/api/projects/switch` 404s with suggestions instead of
  returning 200 with the OLD name; `_resolve_project_path` no longer silently
  falls back to the active workspace (which could run a queued job against the
  wrong repo). **Qwen demoted to backup-only** (`QWEN_TASKS` defaults to empty):
  it was the common cause behind all four defects, and the decision validator was
  tightened so its off-schema output escalates instead of surfacing. The trace
  records which brains ran. Docs: `docs/flows/project-switching.md`.
- 2026-08-13 — **Gajala availability and truthful queue recovery.** Restored an
  unexpectedly unloaded API service; fixed false `shipped`/`live` states after
  rejected pushes, unified relative/worktree deployment ledger identities, and
  made retries replay only the queued job delta onto the published base, one per
  supervisor audit. Added a launchd watchdog outside the server process and
  prohibited Night Shift agents from invoking service/restart commands. Queue
  delta replay ignores mirrored agent-context changelog edits when product files
  are present, preventing stale documentation conflicts from blocking clean code.
- 2026-08-12 — **Brain Dump cleanup, real queue conversion, and awareness.**
  Replaced the overlapping floating Add button with an app-bar action and made
  cards/actions denser. “Convert to Queue” is no longer a placeholder: it moves
  a todo into a linked held Draft, closes the source recoverably with the queue
  ID, refreshes both screens, and prevents repeat conversion. Notes expose their
  linked task state. The minute supervisor now closes exact already-implemented
  feature/todo/bug captures with capability evidence; the existing Dynamic
  Skills Marketplace capture is therefore reconciled automatically.
- 2026-08-11 — **Evidence-backed Project Awareness for the Queue Supervisor.**
  A local capability registry now inventories registered skills, real API
  routes, Gajala screens, smoke-test evidence, completed work orders, and their
  verified deployment commits. Queue capture, editing, Claude refinement, and
  the minute supervisor audit classify semantic overlap before work runs. Exact
  duplicates/already-live requests close recoverably with evidence; extensions
  remain runnable; overlapping Auto tasks gain an automatic dependency and are
  reassessed after it ships. Registry failures fail open so capture/recovery
  never stops. Tasks now show awareness badges and full evidence on the phone.
  Deployment worktrees resolve to their owner repository identity, and versioned
  decisions automatically recheck existing tasks when awareness logic changes.
  A coding job counts as shipped evidence only when its deployed commit is in
  the current verified history, preventing stale/failed-push ledger claims.
- 2026-08-11 — **Always-on Queue Supervisor and phone-visible queue health.**
  Queue monitoring is no longer tied to the Night Shift execution window.
  Recoverable worker loss, timeout, CLI failure, merge conflict, and safe rollback
  outcomes retry automatically on another installed engine with durable attempt
  and backoff metadata. `/api/queue` now returns queue health plus per-task
  blocker/next-action explanations; Gajala refreshes every 20 seconds and can
  nudge an audit. Also repaired an existing notes-provider app compile break.
- 2026-08-11 — **Fixed stuck Building jobs and truly isolated queue merges.** A
  server restart could orphan SQLite `running` claims forever because worker
  ownership existed only in memory; startup and each Night Shift cycle now fail
  orphaned claims with a clear reason, and every worker has a final-state guard.
  Deployment previously checked/checked-out the owner's live repo and rejected
  overlapping dirty files. It now creates the merge commit in a detached managed
  worktree, runs the server from that verified worktree, and pushes by commit ID;
  owner files/index/HEAD/branch refs are never touched. Rollback only restores
  launchd's prior runtime. CLI timeout cleanup now also reaps killed processes.
- 2026-08-09 — **Autonomous safe deployment coordinator.** Queue and fix-agent
  shipping now share one durable, serialized deployment transaction. Automatic
  jobs merge and deploy end-to-end, with branch/overlap preflight, idempotent
  launchd restart, localhost + authenticated API + Tailscale verification,
  push-on-health, safe rollback that preserves unrelated edits, durable status,
  and Gajala's new `deploying safely` state. Fix attempts no longer require a
  clean live checkout because they run in their own managed worktree.
- 2026-08-09 — **Dirty live repos no longer block queued coding jobs.** Night
  Shift now runs each coding task in a clean managed worktree and keeps the
  resulting `night/<id>-...` branch while removing the temporary checkout. The
  owner's branch and uncommitted files remain untouched; app-only jobs build
  their APK from the isolated source tree as well.
- 2026-08-09 — Fixed Night Shift's false `waiting for #8` block. #8 had shipped
  successfully, but two Close/Reopen archive cycles left its current state
  `closed`/previous `held`; dependency checks ignored the durable earlier
  `shipped` history. Shipped/completed work now remains dependency-satisfying
  after archival. Gajala also shows `#ID` prominently on every collapsed task
  card and marks satisfied dependencies in detail.
- 2026-08-08 — **Direct per-job engine picker.** Task actions now expose Auto,
  Claude, Codex, and Gemini without opening the full editor. Auto clears any
  previous runner and lets the queue orchestrator choose using configured
  engines plus live quota/availability; explicit choices pin the job. Matching
  API and `/queue engine <id> ...` commands reject running/closed jobs safely.
- 2026-08-07 — **Refinement guidance + editable work orders.** Claude's consent
  dialog now accepts optional per-run instructions (for example, “research only”
  or “keep the existing API”). Active jobs gain a full Edit work order sheet for
  source text, coding/research type, outcome/context/plan/policy/acceptance,
  phone handoff, assumptions, scope, dependencies, project, and engine. The API
  validates IDs/type/engine, regenerates the worker prompt, records manual
  authorship, and safely returns every edit held for review.
- 2026-08-07 — Fixed queue #7's repeat failure: Gajala had hidden Refine once a
  job already said Refined, so the old Qwen classification could only be run
  again. Refine/Re-refine is now available for every non-running active job.
  Migration also recognizes unmistakable pre-work-type Qwen research specs and
  routes them through the read-only research pipeline instead of Git.
- 2026-08-07 — **Draft → Refine queue workflow.** Natural, incomplete queue
  captures are now Drafts and are forced held: workers cannot claim/run them or
  mark them automatic. `/queue refine <id>` and `POST /api/queue/{id}/refine`
  use Claude Sonnet to classify and create a complete work order from only the
  rough capture (no repo files/paths), preserving source and assumptions; the
  result stays held for owner review. Gajala distinguishes Draft/Refined cards,
  adds quick capture and one-tap Refine, and still supports manual structured
  work orders. Existing v1 rows migrate conservatively by completeness.
- 2026-08-07 — **Research queue execution + explicit failure reasons.** Refine
  now classifies coding versus research. Research jobs bypass the Git/branch
  pipeline, run as strictly read-only investigations, store their sourced report
  as `completed`, and never contact or mutate external systems. Failed cards,
  details, and notifications label the exact reason. Queue #7's old coding run
  failed because `Projects/general` is not a Git repository; its next confirmed
  refinement classifies it as research.
- 2026-08-07 — **Durable Night Shift work orders.** Queue rows now carry a
  versioned structured spec plus explicit job dependencies; workers claim a job
  only after every prerequisite is shipped. Legacy free-text rows migrate
  without losing their original task. Permanent deletion was removed from the
  queue API, agent command, and Gajala: closing requires a reason, keeps history,
  and reopening restores the item as held. Gajala adds Active/Closed tabs,
  complete expandable detail, dependency state, and a structured composer that
  requires outcome, plan, acceptance, and phone testing for automatic work.
- 2026-08-07 — **Gajala cockpit for Night Shift + a notifications inbox.** New
  `notifications_store` + `server/notifier.py` (one call logs an inbox row AND
  pushes, so the app's Alerts tab and FCM never drift); reminders + night events
  route through it. Human-in-the-loop: a night job that hits a decision now goes
  `awaiting_input` and pushes a `queue_input` question — answering (`/api/
  notifications/{id}/respond`) appends your answer to the task and re-runs it.
  `night_shift` gains `run_now` (dispatch any time, even outside the window),
  `stop_job` (kill the build, park `stopped`), and runtime settings via
  `prefs.night_settings()` (in-app toggle/window/max-jobs, no .env edit). New
  `/api/queue*` + `/api/notifications*` endpoints. App: a bottom-nav shell
  (Home/Tasks/Alerts), `tasks_screen.dart`, `notifications_screen.dart`, models +
  providers + FCM routing for the new push types.
- 2026-08-07 — Fixed the post-Qwen Gajala `HttpException`/permanent
  “Reconnecting…” regression. `/run/stream` now emits an immediate body frame,
  beating the phone/proxy's 15-second connection race while local inference is
  silent; recovery polls immediately and describes a real interruption instead
  of claiming it is reconnecting. Concurrent screen/dashboard/widget Codaur
  refreshes are coalesced with a bounded last-good fallback, eliminating the
  intermittent `/api/usage` 502s recorded by the app.
- 2026-08-07 — **Night Shift: overnight autonomous build queue (#52).** New
  `server/night_shift.py` runner (its own lifespan task) claims queued jobs and
  builds them overnight across claude/codex/gemini in parallel, one per engine,
  quota-gated via the codaur usage read. `server/db/night_queue_store.py` is the
  durable job list with an atomic `claim_next` (BEGIN IMMEDIATE) so parallel
  workers never double-claim; `server/night_exec.py` runs each job isolated (no
  session pointer, no resume → never forks your phone threads) reusing each CLI's
  own token parser. The `queue` skill drives it from chat/app (add/list/review/
  ship/drop/tag/backlog/status). Every job runs on a throwaway `night/*` branch;
  app-only changes to this repo auto-deploy the APK, server/other changes stage
  for `/queue ship` (server ships still go through `restart_guard`). Queue-empty +
  quota-left pulls from per-project `~/.codeasachat/backlogs/<name>.md`. Off by
  default; config `NIGHT_*` in `.env.example`.
- 2026-08-07 — Reworked Codaur into a dense midnight telemetry panel after
  launcher testing showed too much empty space. Removed weighted row stretching,
  introduced compact fixed-height provider strips, higher-contrast token/quota
  hierarchy, neon provider accents, and explicit live-sync labeling.
- 2026-08-07 — Fixed Codaur's launcher-level “Could not load widget” failure.
  The redesigned provider dots used plain Android `View` elements, which are
  rejected inside `RemoteViews`; they now use supported `ImageView` elements.
  Added a smoke test that rejects unsupported tags in every widget layout.
- 2026-08-06 — Added exact local Qwen/Ollama usage end to end. Every Qwen
  response records only its metrics envelope (input/generated tokens, model,
  project, source, duration) in `qwen_usage.jsonl`; prompts and replies are not
  stored. Codaur 0.2.0 consumes it as a first-class no-quota provider. Rebuilt
  both Android widgets as launcher-adaptive application widgets: Codaur now has
  four structured provider rows, quota meters, timestamp and separate open/
  refresh actions; Gajala Remote now has a clear status header and roomy 2×2
  Mac/Ask/Brain-dump controls.
- 2026-08-06 — Completed the one-project/one-agent/session contract. Coding-agent
  choice is now per workspace instead of one global toggle; fallback models
  resume the existing thread and only create a replacement when the CLI
  explicitly says the saved session is invalid; the active-sessions API
  reconciles native stores immediately; and `scripts/project-agent [path]`
  resumes the pinned project thread from a Mac terminal. Coding CLI attempts now
  write source + token counts to `~/.codeasachat/cli_runs.db`, enabling exact
  Gajala-origin monitoring for new turns.
- 2026-08-06 — Hardened recent Gajala project workflows: all three coding CLIs
  now get 10-minute turns; `/files` resolves relative paths against the active
  workspace and recognizes bare sibling-project names; new-project "idea passed
  / build it" handoffs deterministically read project context then use the
  pinned coding agent; short repeat-update requests return the actual last reply;
  identical timed-out tool calls are not launched twice; and Qwen uses Ollama
  JSON mode for structured shell/notes/reminder decisions.
- 2026-08-06 — **One session per (project, engine), shared with the Mac.** Session
  reuse previously trusted only `cli_sessions.db`, a server-side pointer that
  only server-driven turns ever wrote — so running `claude`/`codex`/`gemini`
  yourself in a project opened a session Gajala never saw, and the next app turn
  resumed the older id and forked the thread. New `server/db/native_sessions.py`
  reads each CLI's own store (claude `~/.claude/projects/*/<id>.jsonl` matched on
  the in-file `cwd`, since the dir encoding is version-unstable; codex
  `session_meta.payload`; gemini `projectHash` = sha256 of the path) and returns
  the newest session for a folder. `cli_base._resume_id()` now resumes that,
  falling back to the stored pointer only when discovery finds nothing. Backup-
  model retries now remain on that same thread; a fresh thread is created only
  when the CLI explicitly rejects the stored session. Costs 4–13 ms per run.
  Escape hatch: `SESSION_FOLLOW_NATIVE=0`.
- 2026-08-02 — **Qwen as a first-class model + the default Gajala brain.** `_haiku`
  now routes through a per-task provider chain (`QWEN_TASKS`, default
  `shell,notes,diary`): those run on local Qwen first with Claude+OpenAI as
  fallback; other tasks (reminders) keep Qwen as the LAST fallback so nothing dies
  when Claude+OpenAI are exhausted. A `validate` callback escalates unparseable
  Qwen JSON to Claude automatically (graceful). Qwen is a switchable engine like
  claude/codex/gemini (`prefs` + `/api/model` + the `model` skill + the app's
  engine chips, now rendered from the API's options); its `_engine_hint` is honest
  (local chat/reasoning, no file access — use claude/codex for file work). Config:
  `OLLAMA_URL`, `QWEN_MODEL`, `QWEN_TASKS`.
- 2026-08-02 — Local **`qwen`** chat skill: talk directly to a local Qwen2.5-7B
  via Ollama (localhost:11434) — no quota, fully offline. Conversational (replays
  session history into Ollama's chat API so it follows context). Also a **`auth`**
  skill: check each coding CLI's login and re-authenticate **Codex from the phone**
  via its device-code flow (surfaces the one-time code; the user approves in their
  own browser — passwords never touch the server). Shell agent now stops
  **parroting stale errors** (a past "OAuth expired" in history is not the current
  state — it re-calls the tool and, on any auth/401 failure, routes to `auth`).
  Dashboard gains icons/colours for both.
- 2026-07-29 — Fixed shell errors such as `unknown agent action: 'filemanager'`
  when the routing model emitted a registered tool name directly as its action;
  the shell now normalizes that valid shorthand into a normal tool call.
- 2026-07-22 — Raised Codex's subprocess allowance from the generic 5 minutes
  to 10 minutes after a healthy portfolio logo build/deploy was killed while
  Sites was still publishing. Other CLI skill timeouts remain unchanged.
- 2026-07-19 — Fixed "Gajala typing…" stuck forever on long turns: the reply was
  completing + persisting server-side, but a dropped mobile/Tailscale stream left
  the app hanging (and the FCM ping is suppressed while foregrounded). The app now
  recovers — on an abnormal stream end it polls chat history for the persisted
  reply and shows it. Also tightened the fix agent's repair prompt: trace the exact
  symptom's code path, and be honest that UI/behavioural fixes are UNVERIFIED
  hypotheses (say how to confirm) instead of implying they're fixed.
- 2026-07-19 — In-app updater: the build skill stamps a fresh versionCode via
  `--build-number=<epoch>` (no pubspec churn) and writes `apk_version.json`;
  `GET /api/appversion` serves it; the app compares its own buildNumber and shows
  an "Update available" banner on the dashboard that downloads the APK and
  launches the system installer (open_filex, REQUEST_INSTALL_PACKAGES). Closes
  the self-heal loop on the phone — no more copy-paste APK link.
- 2026-07-19 — Added 15-second NDJSON heartbeats to `/run/stream`; long silent
  coding/repair calls now keep the HTTPS response alive instead of surfacing
  Dart's `Connection closed while receiving data` error.
- 2026-07-18 — Fixed an intermittent Codaur 502 on screen open: the provider's
  initial load and a redundant post-frame refresh were launching overlapping
  Codaur CLI requests. The normal initial load now runs once; manual, resume,
  and 30-second refreshes are unchanged.
- 2026-07-17 — Per-engine BACKUP model: each engine (claude/codex/gemini) can
  have a fallback model; if a coding run fails on the primary, `cli_base` retries
  once on the backup with a fresh session (codex `_failed` also catches a
  turn.failed that exits 0 — e.g. model version skew). Stored in prefs
  (`coding_backup_models`), set via `/api/model` (`backup` field), the `model`
  skill ("codex backup gpt-5.5"), or the app's context sheet. Defaults set:
  claude opus→sonnet, codex gpt-5.6-sol→gpt-5.5, gemini→2.5-flash.
- 2026-07-17 — Self-healing fix agent (MVP): `fix` skill runs codex on this repo
  to diagnose + minimally fix reported bugs, gated by a git diff — app-only
  changes auto-build via the new `build` skill (rebuild + deploy APK), server
  changes are quarantined on a branch until `/fix ship`. `restart_guard` runs
  detached so server restarts health-check + auto-roll-back (no lockout).
  Guardrails: one bounded codex run (FIX_TIMEOUT), triage prompt that stops +
  asks on non-code / out-of-scope issues.
- 2026-07-16 — Per-engine model switching: pick the model within each engine
  (claude opus/sonnet/haiku, codex gpt-5.6-sol/terra/…, gemini 2.5-pro/flash).
  `prefs` stores a model per engine (codex presets read live from its model
  cache); CLI wrappers pass `--model`; `/api/model` GET/POST carries models +
  presets; new `model` skill lets the shell agent actually switch from chat
  ("switch to opus") instead of hallucinating it; app context sheet gains a
  per-engine model picker.
- 2026-07-15 — Fixed stale Codaur usage end-to-end: repaired Claude's status-line
  capture path after the Desktop → Projects migration, added foreground polling
  every 30 seconds, cache-busting/no-store responses, expired-window filtering,
  and a generic limit fallback for the Android usage widget.
- 2026-07-13 — Android home-screen widgets via `home_widget` (Gajala quick
  actions: Lock / Wake / Ask / Brain-dump; Codaur usage glance) + remote mac
  **wake/unlock** action (`caffeinate -u`). Honest limit: macOS blocks typing a
  password into a truly-locked screen, so "unlock" = wake (real unlock only when
  no password is required after sleep / within the grace window).
- 2026-07-13 — Backup brain for the shell agent: `_haiku` (used by
  shell/notes/diary/reminders) falls back to the OpenAI API when Claude fails,
  via `SHELL_LLM_PROVIDER` (auto | claude | openai) + `OPENAI_SHELL_MODEL`.
  Keeps the assistant working when Claude usage runs out.
- 2026-07-09 — App chat follows the active project everywhere: server reports
  `workspace` after each turn so the header + thread key stay synced even when an
  agent switches projects mid-turn; skill tabs now persist + get per-engine
  threads; reliable scroll-to-latest. Codaur/usage screen auto-refreshes on open
  + app-resume.
- 2026-07-05 — Per-directory conversations + confirm-to-move; `general` home base
  as the default workspace; shared-context (`.md`) pre-run sync guard.
- 2026-07-04 — Session reuse per (workspace, engine) for all three engines
  (claude/codex/gemini) with cross-model `.md` sync; chat `dir · model` header +
  switcher; pinned coding engine. Image send + receive (upload → agent, images
  back). Repo story-log under `docs/story/`.
- 2026-07-04 — Live progress for long agent turns: `/run/stream` NDJSON
  endpoint, `shell.py` on_event callback, app renders a live status bubble
  instead of a silent wait; chat-reply completion pushes to Gajala as a
  fallback if the stream drops.
- 2026-07-01 — FCM push (app+server) end-to-end; Bluetooth device control; shell
  agent retry/partial-result; open-source prep (LICENSE, README, .env.example,
  app moved to clients/gajala, removed old Expo client + internal docs).
- 2026-06-08 01:42 — context initialized

## TODO / Next Steps
- Night Shift follow-ups (#52 core landed): schedule heavy jobs right after a
  Codex 5h reset, per-job retry/backoff, a test-gate before app auto-deploy, job
  dependency chaining, and a Gajala "Night Shift" screen over a `/api/queue`
  endpoint (today it's driven through the `queue` skill / chat).
- Push from more places (note/diary nudges).
- CI for the Flutter app; publish app as needed.
- Rotate any credentials shared during setup.
- At-rest security: FileVault is OFF and `.env` is world-readable — consider
  enabling FileVault (mind the headless unlock caveat) and `chmod 600 .env` +
  the SQLite stores.
- Optional widget follow-ups: Sleep tile, Wake-on-LAN (wake from full sleep),
  light-theme widget styling.
