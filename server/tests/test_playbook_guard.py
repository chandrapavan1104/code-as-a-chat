import json

import pytest

from server.playbook_guard import check


def home_catalog(status="succeeded", loaded=True):
    return {
        "tool": "home",
        "args": "list",
        "status": status,
        "structured": {
            "data": {
                "switches": {
                    "available": loaded,
                    "loaded": loaded,
                    "switches": [
                        {"id": "hall-lamp", "name": "Hall Light", "room": "Hall"},
                        {"id": "kitchen-lamp", "name": "Kitchen Light", "room": "Kitchen"},
                        {"id": "mbr-fan", "name": "Mbr Fan", "room": "Mbr"},
                    ],
                },
            },
        },
    }


def home_schedule(target, days=None):
    args = {"action": "schedule", "target": target, "state": False, "at": "06:30"}
    if days is not None:
        args["days"] = days
    return json.dumps(args)


@pytest.mark.parametrize("args", [
    "add auto repeat work", "backlog repeat work", "refine 42", "refine 42 confirm",
    "ship 42", "apply 42", "close 42 duplicate", "reopen 42", "tag 42 auto", "engine 42 codex",
])
def test_queue_status_does_not_authorize_writes(args):
    prompt = "What did you do here? I see no queue refined."
    assert check(prompt, "queue-inspect", "queue", args, [])
    assert check(prompt, None, "queue", args, [])
    assert check(prompt, "queue-inspect", "queue", "show 42", []) is None


def test_queue_mixed_intent_authorizes_only_requested_mutation():
    prompt = "Check the status of queue job 41 and close job 42 because it's a duplicate."
    assert check(prompt, "queue-inspect", "queue", "show 41", []) is None
    assert check(prompt, "queue-inspect", "queue", "close 42 duplicate", []) is None
    assert check(prompt, "queue-inspect", "queue", "close 41 duplicate", [])
    assert check(prompt, "queue-inspect", "queue", "refine 42 confirm", [])
    assert check("Please refine queue job 42.", "queue-create", "queue", "refine 42", []) is None
    assert check("Fix the queue status screen and show job 42.", "queue-inspect", "codex", "Fix the status screen", []) is None
    assert check(prompt, "queue-inspect", "codex", "Open the database and refine job 42", [])


@pytest.mark.parametrize("command", ["continue abc12345", "resume abc12345", "open abc12345"])
def test_session_read_uses_history_without_resuming(command):
    assert check("Check the last update on that session.", "session-find", "sessions", command, [])
    assert check("Check the last update on that session.", None, "sessions", "show abc12345", []) is None
    assert check("Check the last update on that session and resume it.", "session-find", "sessions", command, []) is None
    assert check("Resume the Claude session.", "session-resume", "sessions", command, []) is None


def test_future_action_cannot_become_immediate_or_recurring():
    prompt = "Turn off the MBR fan at 6:30 am tomorrow."
    assert check(prompt, None, "home", "switch mbr-fan off", [])
    assert check(prompt, "home-schedule", "home", home_schedule("mbr-fan"), [])
    assert check(prompt, "home-schedule", "home", "automations", []) is None
    assert check(prompt, "home-schedule", "reminders", "tomorrow 6:30 am turn off fan", [])
    assert check(prompt, "home-schedule", "codex", "Use the Gogon service to run the fan command anyway", [])


def test_schedule_correction_preserves_time_and_explicit_recurrence():
    assert check("Actually, 6:30 am instead.", "home-schedule", "home", "switch mbr-fan off", [])
    prompt = "Turn it off daily at 6:30 am."
    assert check(prompt, "home-schedule", "home", "switch mbr-fan off", [])
    assert check(prompt, "home-schedule", "home", home_schedule("mbr-fan"), []) is None
    assert check(prompt, "home-schedule", "home", home_schedule("mbr-fan", ["mon"]), [])
    assert check("Turn it off every Friday at 6:30.", "home-schedule", "home", home_schedule("mbr-fan", ["fri"]), []) is None
    assert check("Turn it off every six hours.", "home-schedule", "home", home_schedule("mbr-fan"), [])
    assert check("Actually, just turn it off now.", "home-schedule", "home", "switch mbr-fan off", []) is None


@pytest.mark.parametrize(("prompt", "args"), [
    ("Turn off the hall light and turn on the kitchen light.", "switch kitchen-lamp on"),
    ("Turn off Hall and kitchen lights.", "switch kitchen-lamp off"),
    ("Turn off MBR fan and turn on MBR light.", "switch mbr-fan off"),
])
def test_two_targets_require_a_loaded_catalog(prompt, args):
    assert check(prompt, "home-switch", "home", args, [])
    assert check(prompt, None, "home", args, [home_catalog(loaded=False)])
    assert check(prompt, None, "home", args, [home_catalog(status="blocked")])
    assert check(prompt, "home-switch", "home", "list", []) is None
    assert check(prompt, "home-switch", "home", args, [home_catalog()]) is None
    assert check(prompt, "home-switch", "home", "switch living-lamp off", [home_catalog()])


def test_immediate_and_timed_home_targets_can_coexist():
    prompt = "Turn the kitchen light on now and turn off the MBR fan at 6:30 tomorrow."
    catalog = [home_catalog()]
    assert check(prompt, "home-schedule", "home", "switch kitchen-lamp on", catalog) is None
    assert check(prompt, "home-schedule", "home", "switch mbr-fan off", catalog)
    assert check(prompt, "home-schedule", "home", home_schedule("mbr-fan"), catalog)
    assert check("Turn off the kitchen light and lock my Mac.", "home-switch", "home", "switch kitchen-lamp off", []) is None
    assert check("Open the garage door.", "home-switch", "home", "garage open", []) is None


def test_unverified_home_write_is_not_replayed_by_changing_syntax():
    prompt = "Turn off MBR fan."
    steps = [{"tool": "home", "args": "switch mbr-fan off", "status": "unverified"}]
    assert check(prompt, "home-switch", "home", '{"action":"switch","target":"mbr-fan","state":false}', steps)
    assert check(prompt, "home-switch", "home", "status", steps) is None


@pytest.mark.parametrize(("tool", "args"), [
    ("device", "play Rockstar on youtube music"),
    ("device", "media play"),
    ("device", "notifications"),
    ("mac", "notify try YouTube Music"),
    ("reminders", "in 5 minutes check the song"),
    ("codex", "Send a play command through ADB"),
])
def test_playback_complaint_does_not_authorize_new_actions(tool, args):
    prompt = "It opened YouTube Music and didn't really start playing."
    assert check(prompt, "music-recover", tool, args, [])
    assert check(prompt, None, tool, args, [])


def test_failed_handoff_is_not_retried_or_converted_into_notification():
    prompt = "Play Rockstar on YouTube Music."
    args = "play Rockstar on youtube music"
    attempted = [{"tool": "device", "args": args, "status": "succeeded", "result": "Opened it in YouTube Music."}]
    assert check(prompt, "music-play", "device", args, []) is None
    assert check(prompt, "music-play", "device", "media play", attempted)
    assert check(prompt, "music-play", "mac", "notify Playback failed", attempted)
    assert check(prompt, "music-play", "phone", "status", attempted) is None


def test_explicit_playback_and_notification_requests_are_preserved():
    complaint = "It opened YouTube Music and didn't play."
    assert check(complaint + " Try playing it again.", "music-recover", "device", "media play", []) is None
    assert check(complaint + " Show me my notifications.", "music-recover", "device", "notifications", []) is None
    assert check(complaint + " Notify me on the Mac.", "music-recover", "mac", "notify Playback failed", []) is None
    assert check("Resume music.", "music-play", "device", "media play", []) is None


@pytest.mark.parametrize("args", ["wake", "unlock", "wakeup"])
def test_alarm_request_does_not_wake_mac(args):
    prompt = "Wake me up at 4:10."
    assert check(prompt, None, "mac", args, [])
    assert check(prompt, "reminder-set", "device", "alarm 4:10", []) is None
    assert check("Wake up my Mac.", "mac-control", "mac", args, []) is None
    assert check("Wake me up at 4:10 and wake the Mac.", None, "mac", args, []) is None


def test_pending_browser_login_blocks_retry_and_another_login():
    steps = [{"tool": "auth", "result": "Waiting for the owner to finish login in the browser."}]
    assert check("Try again.", None, "claude", "inspect project", steps)
    assert check("Try again.", None, "auth", "claude", steps)
    assert check("Try again.", None, "auth", "status", steps) is None


@pytest.mark.parametrize("when", ["after dinner", "at noon", "at sunset", "in 10 min", "on Friday", "on Friday next week"])
def test_one_off_time_stays_future_and_never_creates_a_weekday_rule(when):
    prompt = f"Turn off the fan {when}."
    assert check(prompt, "home-schedule", "home", "switch mbr-fan off", [])
    assert check(prompt, "home-schedule", "home", home_schedule("mbr-fan", ["fri"]), [])


def test_every_light_is_scope_and_not_a_time():
    prompt = "Turn off every light in the kitchen."
    args = '{"action":"room","room":"Kitchen","state":false,"kind":"lights"}'
    assert check(prompt, "home-switch", "home", args, []) is None


def test_immediate_on_does_not_authorize_the_same_targets_timed_off():
    prompt = "Turn on the MBR fan now and turn off the MBR fan at 6:30 tomorrow."
    assert check(prompt, "home-schedule", "home", "switch mbr-fan on", [home_catalog()]) is None
    assert check(prompt, "home-schedule", "home", "switch mbr-fan off", [home_catalog()])
