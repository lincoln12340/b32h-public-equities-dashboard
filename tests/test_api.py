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


def test_fundamentals_endpoint_with_and_without_yahoo_source(client):
    c, con = client
    seed(con)
    rows = [{"ticker": "AMZN", "metric": "ev_ebitda", "value": 15.0, "period": "2026-09-30", "detail": None},
            {"ticker": "BRK.A", "metric": "ev_ebitda", "value": 8.3, "period": "2026-09-30", "detail": "Yahoo Finance (SEC filings lack the inputs)"}]
    store.replace_table(con, "fundamentals", pd.DataFrame(rows))
    out = {r["ticker"]: r for r in c.get("/api/fundamentals").json()["rows"]}
    assert out["AMZN"]["ev_ebitda_source"] is None and out["AMZN"]["ev_ebitda_note"] is None
    assert out["BRK.A"]["ev_ebitda_source"].startswith("Yahoo") and out["BRK.A"]["ev_ebitda_note"]
