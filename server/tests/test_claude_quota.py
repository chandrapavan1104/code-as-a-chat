import json
from datetime import datetime, timezone
from pathlib import Path
from server import claude_quota
from server.claude_quota import refresh as real_refresh


def test_native_screen_requires_both_windows_and_accepts_zero():
    text = 'Current session\n 0% used\nResets 2:20pm\nCurrent week (all models)\n 5% used'
    assert claude_quota.parse_usage_screen(text) == {
        'five_hour': {'used_percentage': 0}, 'seven_day': {'used_percentage': 5}}
    assert claude_quota.parse_usage_screen(text.replace('0% used', 'Loading')) is None
    assert claude_quota.parse_usage_screen('Current session 0% used') is None
    assert claude_quota.parse_usage_screen(text.replace('5%', '105%')) is None


def test_snapshot_expires_and_does_not_become_zero(tmp_path, monkeypatch):
    file = tmp_path / 'quota.json'
    monkeypatch.setattr(claude_quota, 'capture_path', lambda: file)
    file.write_text(json.dumps({'capturedAt': '2026-01-01T00:00:00Z', 'rate_limits': {}}))
    assert not claude_quota.snapshot()[2]
    assert claude_quota.metadata()['quota_stale']
    file.write_text('invalid')
    assert claude_quota.snapshot() == ({}, None, False)


def test_refresh_coalesces_failure_and_never_spams_cli(monkeypatch):
    monkeypatch.setattr(claude_quota, 'snapshot', lambda: ({}, None, False))
    monkeypatch.setattr(claude_quota, '_last_attempt', -1000)
    monkeypatch.setattr(claude_quota.time, 'monotonic', lambda: 1000)
    calls = []
    monkeypatch.setattr(claude_quota, '_native_refresh', lambda cwd: calls.append(cwd) or 'Unavailable')
    assert real_refresh('/tmp/no-project') == 'Unavailable'
    assert real_refresh('/tmp/no-project') == 'Unavailable'
    assert len(calls) == 1


def test_capture_contains_only_quota_and_timestamp(tmp_path, monkeypatch):
    path = tmp_path / 'capture.json'
    monkeypatch.setattr(claude_quota, 'capture_path', lambda: path)
    claude_quota.save_capture({'five_hour': {'used_percentage': 0}, 'seven_day': {'used_percentage': 5}})
    data = json.loads(path.read_text())
    assert set(data) == {'capturedAt', 'source', 'rate_limits'}
    assert claude_quota.snapshot()[2]


def test_iso_reset_expiry_is_respected(monkeypatch):
    from server import api_v2
    monkeypatch.setattr(api_v2.time, 'time', lambda: 100)
    assert not api_v2._limit_is_current({'resetsAt': '1970-01-01T00:00:50Z'})
    assert api_v2._limit_is_current({'resetsAt': '1970-01-01T00:02:00Z'})
    assert not api_v2._limit_is_current({'resetsAt': 'invalid'})


def test_missing_subscription_fails_before_opening_cli(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(claude_quota.shutil, "which", lambda _: "/fake/claude")
    monkeypatch.setattr(claude_quota.subprocess, "run", lambda *a, **kw: SimpleNamespace(
        stdout=b'{"loggedIn":false,"authMethod":"none"}'))
    monkeypatch.setattr(claude_quota.subprocess, "Popen", lambda *a, **kw: (_ for _ in ()).throw(AssertionError()))
    assert "claude auth login" in claude_quota._native_refresh(".")


def test_quota_refresh_runs_once_and_never_mixes_cached_windows(monkeypatch):
    import threading
    from server import api_v2
    from fastapi import Response
    entered, release = threading.Event(), threading.Event()
    calls = []

    def fake_refresh(_):
        calls.append(True)
        entered.set()
        release.wait(5)
    monkeypatch.setattr(claude_quota, 'refresh', fake_refresh)
    monkeypatch.setattr(claude_quota, '_last_attempt', 0)
    monkeypatch.setattr(claude_quota, '_worker', None)
    monkeypatch.setattr(claude_quota, 'snapshot', lambda: ({}, None, False))
    monkeypatch.setattr(api_v2.shutil, 'which', lambda _: '/fake/codaur')
    monkeypatch.setattr(api_v2, '_codaur_report', lambda: {'reports': [
        {'provider':'claude','limitUsage':[{'window':'5h','usedPercent':98}]},
        {'provider':'codex','limitUsage':[{'window':'5h','usedPercent':15}]}]})
    try:
        first, other = api_v2.usage(Response(), background_quota=True)['providers']
        assert entered.wait(1)
        assert first['quota_refreshing'] and first['limits'] == []
        assert other['primary_pct'] == 15
        assert claude_quota.request_refresh('.') is claude_quota._worker
        assert calls == [True]
    finally:
        release.set()
        claude_quota._worker.join(2)
    capture = {'rate_limits': {'five_hour': {'used_percentage':0}, 'seven_day':{'used_percentage':5}}}
    monkeypatch.setattr(claude_quota,'snapshot',lambda: (capture,123,True))
    current=api_v2.usage(Response())['providers'][0]
    assert [bar['pct'] for bar in current['limits']] == [0,5]
    assert current['quota_updated_at'] == 123 and not current['quota_stale']
