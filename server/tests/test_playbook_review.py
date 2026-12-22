import json
import sqlite3

from server.db import agent_runs_store as traces
from server.playbook_review import build_report


def _run(*, mode="live", session="private-conversation-id", name="home-switch",
         source="model", outcome="completed", guards=(), correction=False,
         tool=None, ok=True, finished=True):
    run_id = traces.start(session_id=session, workspace="/private/project",
                          prompt="confidential user prompt")
    traces.annotate(run_id, playbook={
        "mode": mode, "name": name, "source": source, "outcome": outcome,
        "guards": list(guards), "correction": correction,
    }, source_ids=["private-message-id"], fallback_reason="private-fallback")
    if tool:
        traces.add_step(run_id, idx=1, tool=tool, args="secret-args",
                        result="confidential tool result", ok=ok)
    if finished:
        traces.finish(run_id, stop_reason="done", reply="confidential reply")
    return run_id


def test_reports_distinguish_shadow_from_live_and_link_corrections():
    traces.init()
    _run(mode="shadow", source="local", tool="device")
    _run(mode="live", name=None, source="none", correction=True, tool="home")
    _run(mode="live", outcome="failed", tool="home", ok=False,
         guards=["device", "device"])
    _run(mode="live", outcome="unverified", tool="home", ok=False)
    _run(mode="live", name=None, session="different-session", correction=True)

    report = build_report()
    assert report["runs_scanned"] == 5
    live, shadow = (report["modes"][mode] for mode in ("live", "shadow"))
    assert live["sources"] == {"model": 3, "none": 1}
    assert live["first_tools"] == {"home": 3, "none": 1}
    assert live["corrections"] == 2
    assert live["unattributed_corrections"] == 1
    assert live["playbooks"]["home-switch"]["corrections"] == 0
    assert shadow["playbooks"]["home-switch"]["corrections"] == 1
    assert shadow["first_tools"] == {"device": 1}
    proposals = {proposal["type"]: proposal for proposal in report["proposals"]}
    assert proposals["repeated_failure"]["observations"] == 2
    assert proposals["repeated_failure"]["tool"] == "home"
    assert proposals["repeated_failure"]["mode"] == "live"
    assert proposals["blocked_decision"]["observations"] == 1
    assert proposals["blocked_decision"]["tool"] == "device"
    assert proposals["user_correction"]["mode"] == "shadow"
    assert all(proposal["status"] == "proposed" for proposal in proposals.values())


def test_report_contains_only_approved_labels_and_excludes_diary_runs():
    traces.init()
    run_id = _run(tool="secret-trace-tool", name="private-playbook",
                  source="private-source", outcome="private-outcome",
                  guards=["secret-guard", {"secret": "value"}])
    diary = _run(tool="home")
    traces.add_step(diary, idx=2, tool="diary", args="private-diary",
                    result="private-diary")
    _run(name="diary", tool="home")
    _run(guards=["diary"], tool="home")

    report = build_report()
    assert report["runs_scanned"] == 1
    live = report["modes"]["live"]
    assert live["first_tools"] == {"unknown": 1}
    assert live["blocked_tools"] == {"unknown": 1}
    assert live["sources"] == {"unknown": 1}
    assert live["outcomes"] == {"unknown": 1}
    assert live["playbooks"] == {}
    encoded = json.dumps(report)
    for private_value in (run_id, "private", "secret", "confidential", "diary"):
        assert private_value not in encoded


def test_window_bounds_pending_and_malformed_runs():
    traces.init()
    _run(mode="shadow")
    _run(finished=False)
    run_id = _run()
    # The report must tolerate traces from older versions and incomplete writes.
    with sqlite3.connect(traces.DB_PATH) as conn:
        conn.execute("UPDATE runs SET context = ? WHERE id = ?", ("{invalid", run_id))
    _run()

    report = build_report(limit=3)
    assert report["runs_scanned"] == 3
    assert report["modes"]["live"]["observations"] == 1
    assert report["modes"]["shadow"]["observations"] == 0


def test_missing_database_and_existing_database_are_read_only(monkeypatch, tmp_path):
    missing = tmp_path / "missing" / "agent_runs.db"
    monkeypatch.setattr(traces, "DB_PATH", missing)
    assert build_report()["runs_scanned"] == 0
    assert not missing.parent.exists()

    traces.init()
    _run(tool="home")
    before = {path.name: path.read_bytes() for path in missing.parent.iterdir()}
    assert build_report()["modes"]["live"]["observations"] == 1
    assert {path.name: path.read_bytes() for path in missing.parent.iterdir()} == before


def test_corrections_follow_the_previous_selection_until_an_unrelated_turn():
    traces.init()
    _run(name="home-switch")
    _run(name="home-diagnose", correction=True)
    _run(name=None, correction=True)
    _run(name=None)
    _run(name=None, correction=True)
    _run(name="home-diagnose")
    _run(mode=None, name=None)
    _run(name=None, correction=True)

    live = build_report()["modes"]["live"]
    assert live["playbooks"]["home-switch"]["corrections"] == 1
    assert live["playbooks"]["home-diagnose"]["corrections"] == 1
    assert live["corrections"] == 4
    assert live["unattributed_corrections"] == 2
