"""API tests against a temporary database (no network)."""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import api
import config
import store


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(api, "live_quotes", lambda symbols: {})  # no network in tests
    return TestClient(api.app), store.connect()


def seed(con):
    h = config.load_holdings()
    store.replace_table(con, "holdings", h)
    rows = [{"symbol": s, "date": d, "close": 10.0 + i, "adj_close": 10.0 + i} for s in list(h.symbol) + list(config.load_benchmarks().symbol)
            for i, d in enumerate(pd.bdate_range("2026-01-02", periods=30).strftime("%Y-%m-%d"))]
    store.replace_table(con, "prices", pd.DataFrame(rows))


def test_empty_database_gives_clear_error(client):
    c, _ = client
    assert c.get("/api/summary").status_code == 503


def test_summary_and_returns(client):
    c, con = client
    seed(con)
    s = c.get("/api/summary").json()
    assert len(s["positions"]) == 7 and sum(p["weight"] for p in s["positions"]) == pytest.approx(1)
    r = c.get("/api/returns").json()
    assert r["rows"][-1]["kind"] == "portfolio" and r["rows"][0]["returns"]["1D"] is not None


def test_entry_levels_roundtrip_and_validation(client):
    c, con = client
    seed(con)
    ok = c.put("/api/entry", json=[{"ticker": "AMZN", "metric": "price", "level": 1000}]).json()
    assert ok["flags"][0]["status"] == "REACHED"  # price is below a 1000 level
    assert c.put("/api/entry", json=[{"ticker": "NOPE", "metric": "price", "level": 1}]).status_code == 422
    assert len(c.post("/api/entry/suggest").json()["flags"]) == 7


def test_refresh_disabled_on_hosted_demo(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(api, "READ_ONLY", True)
    assert c.post("/api/refresh").status_code == 403


def test_fundamentals_endpoint_marks_yahoo_filled_metrics(client):
    c, con = client
    seed(con)
    y = "Yahoo Finance (SEC filings lack the inputs)"
    rows = [{"ticker": "AMZN", "metric": "ev_ebitda", "value": 15.0, "period": "2026-09-30", "detail": None},
            {"ticker": "AMZN", "metric": "gross_margin", "value": 0.5, "period": "2026-09-30", "detail": y},
            {"ticker": "BRK.A", "metric": "ev_ebitda", "value": 8.3, "period": "2026-09-30", "detail": y}]
    store.replace_table(con, "fundamentals", pd.DataFrame(rows))
    out = {r["ticker"]: r for r in c.get("/api/fundamentals").json()["rows"]}
    assert out["AMZN"]["yahoo"] == ["gross_margin"] and out["AMZN"]["yahoo_notes"] == {}
    assert out["BRK.A"]["yahoo"] == ["ev_ebitda"] and out["BRK.A"]["yahoo_notes"]["ev_ebitda"]


def test_yahoo_fills_only_missing_values():
    import metrics
    f = metrics.apply_yahoo_ebitda({"ev_ebitda": 15.0, "gross_margin": None, "op_margin": None},
                                   {"ebitda": 1.0, "ev_ebitda": 99.0, "gross_margin": 0.4, "op_margin": None})
    assert f["ev_ebitda"] == 15.0 and f["gross_margin"] == 0.4 and f["op_margin"] is None
    assert list(f["sources"]) == ["gross_margin"]


def test_entry_uses_live_price_and_rescales_valuation(client, monkeypatch):
    c, con = client
    seed(con)
    store.replace_table(con, "fundamentals", pd.DataFrame([
        {"ticker": "AMZN", "metric": "pe", "value": 20.0, "period": "x", "detail": None},
        {"ticker": "AMZN", "metric": "fcf_yield", "value": 0.02, "period": "x", "detail": None}]))
    close = float(store.query(con, "SELECT price FROM v_positions WHERE ticker='AMZN'").price[0])
    sym = "AMZN"
    monkeypatch.setattr(api, "live_quotes", lambda symbols: {sym: {"price": close * 0.5, "prev_close": close, "asof": "t"}})
    out = c.put("/api/entry", json=[{"ticker": "AMZN", "metric": "price", "level": close * 0.6},
                                    {"ticker": "AMZN", "metric": "pe", "level": 11}, {"ticker": "AMZN", "metric": "fcf_yield", "level": 0.03}]).json()
    got = {f["metric"]: f for f in out["flags"]}
    assert got["price"]["current"] == pytest.approx(close * 0.5) and got["price"]["status"] == "REACHED"
    assert got["pe"]["current"] == pytest.approx(10.0)          # P/E halves with the price
    assert got["fcf_yield"]["current"] == pytest.approx(0.04)   # FCF yield doubles
    assert out["prices"]["AMZN"]["live"] is True


def test_trend_series_has_price_and_volume(client):
    c, con = client
    seed(con)
    con.execute("UPDATE prices SET volume = 1000 WHERE symbol = 'GOOGL'")
    con.commit()
    t = c.get("/api/trend/GOOGL?window=3M").json()
    assert t["live"] is None and len(t["series"]) == 30 and t["has_volume"]
    assert t["series"][-1]["volume"] == 1000 and t["period_change"] > 0
    assert c.get("/api/trend/NOPE").status_code == 404
