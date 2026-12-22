"""Verify advisory selection with synthetic shell requests."""

import pytest

from server import playbooks


@pytest.mark.parametrize(
    ("prompt", "previous", "expected"),
    [
        ("Turn off the hall and kitchen lights.", "", "home-switch"),
        ("Turn off every light.", "", "home-switch"),
        ("Turn off the bedroom fan and turn on the light.", "", "home-switch"),
        ("Open the garage door.", "", "home-switch"),
        ("The home panel is offline.", "", "home-diagnose"),
        ("Turn off the bedroom fan tomorrow at 6:30 am.", "", "home-schedule"),
        ("Turn off the kitchen lights at noon.", "", "home-schedule"),
        ("Switch off the bedroom fan after dinner.", "", "home-schedule"),
        ("Turn it off daily at 6:30 am.", "Turn on the bedroom fan.", "home-schedule"),
        ("Not now, do it tomorrow.", "Turn on the bedroom fan.", "home-schedule"),
        ("Check the last update on that session.", "", "session-find"),
        ("Check the last update.", "We were looking at the last Codex session.", "session-find"),
        ("Resume the last Codex session.", "", "session-resume"),
        ("Wake me at 7 am.", "", "reminder-set"),
        ("Set a timer on the phone.", "", "reminder-set"),
        ("Remind me to turn off the kitchen lights at noon.", "", "reminder-set"),
        ("Make a note to turn off the kitchen lights at noon.", "", "notes-manage"),
        ("Remove my morning alarm.", "", "reminder-manage"),
        ("I have a recurring alarm for an errand, remove that.", "", "reminder-manage"),
        ("Wake the Mac.", "", "mac-control"),
        ("The Mac again shut down.", "", "mac-health"),
        ("How is my Mac?", "", "mac-health"),
        ("Is task #10 still running?", "", "queue-inspect"),
        ("What did you do here? I see no queue refined.", "", "queue-inspect"),
        ("What happened?", "Check the worker backend for task #10.", "queue-inspect"),
        ("Add the report to the queue.", "", "queue-create"),
        ("Is the update deployed?", "", "deploy-check"),
        ("Is Claude available?", "", "auth-diagnose"),
        ("Claude working now?", "", "auth-diagnose"),
        ("Do the Claude authorization on my Mac.", "", "auth-diagnose"),
        ("Play a piano playlist.", "", "music-play"),
        ("Play A Song for Winter.", "", "music-play"),
        ("It opened YouTube Music and didn't start playing.", "", "music-recover"),
        ("It didn't start.", "Play a piano playlist.", "music-recover"),
        ("Save a note about the research.", "", "notes-manage"),
        ("I dropped some notes by mistake. Can you bring them back?", "", "notes-manage"),
        ("Call the dentist.", "", "phone-call"),
        ("Clone this repo.", "", "project-clone"),
        ("Find the main project.", "", "project-locate"),
        ("Rank my open source projects.", "", "project-review"),
        ("Find the manual.pdf and send it here.", "", "files-send"),
        ("Rewrite the draft in a shorter style.", "", "writing-revise"),
        ("Research local first search libraries.", "", "research-report"),
        ("Implement the settings fix.", "", "engineering-change"),
    ],
)
def test_selects_for_current_intent(prompt, previous, expected):
    assert playbooks.select(prompt, previous) == expected


@pytest.mark.parametrize(
    "prompt",
    [
        "",
        "Don't turn off the lights.",
        "Do not call the office.",
        "Never wake the Mac.",
        "Without playing a song, tell me the time.",
        "How do I open a garage door?",
        "Call the status endpoint.",
        "Show tomorrow's badminton sessions.",
        "Play a game of chess.",
        "What is a flash drive used for?",
        "Please start my private diary.",
        "Save the access token in a note.",
        "Okay, confirm.",
        "Yes.",
        "Hello there!",
    ],
)
def test_unclear_or_excluded_prompt_does_not_inherit_previous_action(prompt):
    assert playbooks.select(prompt, "Turn on the kitchen lights.") is None


@pytest.mark.parametrize(
    "prompt",
    ["My diary mentioned the gym.", "Don't set an alarm.", "Yes", " " * 8100 + "Wake the Mac."],
)
def test_semantic_selection_observes_same_exclusions(prompt):
    assert not playbooks.allows_selection(prompt)


def test_private_previous_turn_supplies_no_context_to_followup():
    previous = "My diary entry mentioned a task #10 in the queue."
    assert playbooks.select("What happened?", previous) is None
    assert playbooks.select("Turn the bedroom fan off tomorrow.", previous) == "home-schedule"


def test_schedule_followup_requires_relevant_prior_action():
    assert playbooks.select("Turn it off daily.", "Tell me a story about a garage.") is None


def test_catalog_and_guidance_only_include_known_bundled_playbooks():
    names = playbooks.names()
    assert len(names) == len(set(names)) == 24
    assert [line.split(": ", 1)[0][2:] for line in playbooks.catalog().splitlines()] == names
    assert playbooks.guidance(None) == ""
    assert playbooks.guidance("../../config.py") == ""
    for name in names:
        procedure = playbooks.guidance(name)
        assert f'<playbook name="{name}">' in procedure
        assert "Advisory only." in procedure
        assert "## Completion" in procedure


def test_guidance_preserves_the_required_first_reads_and_authorization():
    assert 'First read the live room and device catalog' in playbooks.guidance("home-switch")
    assert 'no immediate switch' in playbooks.guidance("home-schedule")
    assert 'first use `queue show <id>`' in playbooks.guidance("queue-inspect")
    assert 'first use `sessions show <id>`' in playbooks.guidance("session-find")
    assert 'phone\'s device capability for alarms' in playbooks.guidance("reminder-set")
