"""The owner's own buy (Buy button / `/trade buy`): it only ever creates a
ticket, through the same gate as research proposals, and live tickets still
need approval from the paired phone. Fixtures from test_trading.py."""

import pytest

from server import config
from server.db import shell_store, trading_store as store
from server.tests import test_trading as base
from server.tests.test_trading import run
from server.trading import desk, risk

trading = base.trading
KEY = "k" * 43


def test_sizes_to_whole_shares_at_the_ask(trading):
    t = run(desk.owner_buy("abcd", 25))
    assert t["status"] == "proposed" and t["side"] == "buy" and t["symbol"] == "ABCD"
    assert t["limit_price"] == pytest.approx(10.02)
    assert t["notional_usd"] == pytest.approx(20.04)        # 2 whole shares
    assert t["thesis_ref"] == "memos/abcd.md" and t["source"] == "owner"
    assert "2 shares" in t["reason"]


def test_it_never_places_an_order_by_itself(trading):
    t = run(desk.owner_buy("ABCD", 20))
    assert t["status"] == "proposed" and not store.fills("paper")


def test_refusals_before_a_ticket(trading):
    for sym, amount, needle in [
        ("ABCD", 5, "one share"), ("ABCD", 30, "per-order cap"), ("ABCD", 0, "positive"),
        ("bad!", 10, "plain stock"), ("ZZZZ", 10, "buy-eligible")]:
        with pytest.raises(desk.BuyRefused, match=needle):
            run(desk.owner_buy(sym, amount))
    store.unconfirm_watchlist("ABCD")
    with pytest.raises(desk.BuyRefused, match="confirm ABCD"):
        run(desk.owner_buy("ABCD", 20))
    assert store.list_tickets("paper", None) == []


def test_no_price_no_ticket(trading):
    trading.data.q.clear()
    with pytest.raises(desk.BuyRefused, match="live price"):
        run(desk.owner_buy("ABCD", 20))


def test_the_gate_still_applies(trading):
    desk.pause()
    t = run(desk.owner_buy("ABCD", 20))
    assert t["status"] == "rejected" and "paused" in t["gate_notes"]


def test_cents_round_up_and_stay_within_the_gate(trading):
    trading.data.q["ABCD"] = risk.Quote(bid=10.0, ask=10.0049, last=10.0)
    t = run(desk.owner_buy("ABCD", 20))
    assert t["limit_price"] == pytest.approx(10.01) and t["status"] == "proposed"


def test_live_owner_buy_still_needs_the_phone_to_approve(trading, monkeypatch):
    from server.trading.broker import Account
    monkeypatch.setattr(config, "TRADING_MODE", "live")
    trading.data.acct = Account(equity=200.0, cash=200.0, positions={})
    t = run(desk.owner_buy("ABCD", 20))
    assert t["status"] == "proposed" and t["mode"] == "live"
    with pytest.raises(desk.NeedsOwnerDevice):
        run(desk.approve(t["id"]))


def test_chat_command(trading):
    from server.skills.trade import TradeSkill
    out = run(TradeSkill().run("buy ABCD $20"))
    assert "BUY $10.02 ABCD" in out and "/trade approve" in out
    assert "Usage" in run(TradeSkill().run("buy ABCD"))
    assert "per-order cap" in run(TradeSkill().run("buy ABCD 40"))


@pytest.fixture
def api(trading, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from server import trading_api
    from server.main import app
    monkeypatch.setattr(shell_store, "DB_PATH", tmp_path / "shell.db")
    shell_store._init()
    monkeypatch.setattr(trading_api, "_account_cache", {})
    return TestClient(app)


def h(device=None):
    out = {"X-API-Token": config.API_TOKEN}
    if device:
        out["X-Shell-Device"] = device
    return out


def test_api_buy_needs_the_paired_phone(api):
    body = {"symbol": "ABCD", "amount_usd": 20}
    assert api.post("/api/trade/buy", json=body).status_code == 401
    assert api.post("/api/trade/buy", json=body, headers=h()).status_code == 403
    shell_store.bind(KEY, "Gajala phone")
    assert api.post("/api/trade/buy", json=body, headers=h("x" * 43)).status_code == 403
    r = api.post("/api/trade/buy", json=body, headers=h(KEY))
    assert r.status_code == 200
    t = r.json()["ticket"]
    assert t["status"] == "proposed" and t["source"] == "owner:app"
    assert t["notional_usd"] == pytest.approx(10.02)      # $20 buys 1 whole share


def test_api_buy_explains_refusals(api):
    shell_store.bind(KEY, "Gajala phone")
    r = api.post("/api/trade/buy", json={"symbol": "ABCD", "amount_usd": 5}, headers=h(KEY))
    assert r.status_code == 422 and "one share" in r.json()["detail"]
