"""Basic tests on synthetic inputs (no network)."""
import pandas as pd
import pytest

import config
import fetch
import filings
import metrics
import risk
import store
import thirteenf


def daily(values, start="2023-01-02"):
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)), dtype=float)


def test_returns_horizons_and_short_history():
    s = daily(range(100, 100 + 900))  # about 3.5 years of rising prices
    r = metrics.returns(s)
    assert r["1D"] == pytest.approx(s.iloc[-1] / s.iloc[-2] - 1)
    assert all(r[h] is not None for h in metrics.HORIZONS)
    short = metrics.returns(daily(range(100, 150)))
    assert short["1Y"] is None and short["3Y"] is None and short["1M"] is not None


def test_portfolio_returns_renormalise_missing():
    ret = pd.DataFrame({"1D": [0.1, 0.2], "1W": [0.1, None], "1M": [0, 0], "YTD": [0, 0], "1Y": [0, 0], "3Y": [0, 0]}, index=["a", "b"])
    out = metrics.portfolio_returns(ret, pd.Series([0.5, 0.5], index=["a", "b"])).set_index("horizon")
    assert out.loc["1D", "return"] == pytest.approx(0.15)
    assert out.loc["1W", "return"] == pytest.approx(0.1) and out.loc["1W", "coverage"] == pytest.approx(0.5)


def _facts(entries):
    return {"facts": {"us-gaap": {tag: {"units": {unit: rows}} for tag, unit, rows in entries}}}


def _f(s, e, v, filed="2026-08-01"):
    return {"start": s, "end": e, "val": v, "filed": filed}


def test_ttm_and_fundamentals():
    rev = [_f("2024-01-01", "2024-12-31", 1000), _f("2025-01-01", "2025-12-31", 1200), _f("2025-01-01", "2025-06-30", 500),
           _f("2026-01-01", "2026-06-30", 700), _f("2026-04-01", "2026-06-30", 380)]
    ni = [_f("2025-01-01", "2025-12-31", 120), _f("2025-01-01", "2025-06-30", 50), _f("2026-01-01", "2026-06-30", 90), _f("2026-04-01", "2026-06-30", 50)]
    eps = [_f("2025-01-01", "2025-12-31", 1.2), _f("2025-01-01", "2025-06-30", 0.5), _f("2026-01-01", "2026-06-30", 0.9), _f("2026-04-01", "2026-06-30", 0.5)]
    facts = _facts([("Revenues", "USD", rev), ("NetIncomeLoss", "USD", ni), ("EarningsPerShareDiluted", "USD/shares", eps)])
    out = metrics.fundamentals(facts, price=24.0)
    assert out["revenue_ttm"] == 1200 + 700 - 500
    assert out["revenue_growth"] == pytest.approx(700 / 500 - 1)
    assert out["eps_ttm"] == pytest.approx(1.2 + 0.9 - 0.5)
    assert out["implied_shares"] == pytest.approx(100)  # 50 / 0.5 from the latest quarter
    assert out["pe"] == pytest.approx(24 / 1.6)
    assert out["ev_ebitda"] is None  # no operating income or D&A: a gap, not an estimate


def test_no_full_year_means_no_trailing_multiples():
    facts = _facts([("Revenues", "USD", [_f("2026-01-01", "2026-06-30", 700), _f("2025-01-01", "2025-06-30", 500)])])
    out = metrics.fundamentals(facts, price=10.0)
    assert out["revenue_ttm"] is None and out["pe"] is None and out["revenue_growth"] == pytest.approx(0.4)


def test_entry_flags_directions():
    lv = pd.DataFrame({"ticker": ["A", "A", "B"], "metric": ["price", "fcf_yield", "price"], "level": [100, 0.05, 50]})
    cur = {("A", "price"): 90.0, ("A", "fcf_yield"): 0.04}
    got = metrics.entry_flags(lv, cur).set_index(["ticker", "metric"]).status
    assert got[("A", "price")] == "REACHED" and got[("A", "fcf_yield")] == "waiting" and got[("B", "price")] == "no data"


def test_risk_basics():
    w = pd.Series([0.5, 0.3, 0.2], index=list("abc"))
    c = risk.concentration(w)
    assert c["top1"] == 0.5 and c["top3"] == pytest.approx(1.0) and c["hhi"] == pytest.approx(0.38)
    assert risk.max_drawdown(pd.Series([0.1, -0.5, 0.2])) == pytest.approx(-0.5)
    x = pd.Series([0.01, -0.02, 0.015, 0.0] * 30)
    assert risk.beta(2 * x, x) == pytest.approx(2.0)
    s = risk.stress(pd.Series({"a": 100.0}), pd.Series({"a": 1.5}), -0.2)
    assert s.pnl["a"] == pytest.approx(-30.0)


def test_parse_yahoo_chart():
    payload = {"chart": {"result": [{"meta": {"gmtoffset": 0}, "timestamp": [1700000000, 1700086400],
                                     "indicators": {"quote": [{"close": [10.0, None], "volume": [500, None]}], "adjclose": [{"adjclose": [9.5, None]}]}}]}}
    df = fetch.parse_yahoo_chart(payload)
    assert len(df) == 1 and df.close.iloc[0] == 10.0 and df.adj_close.iloc[0] == 9.5 and df.volume.iloc[0] == 500


FORM4 = b"""<ownershipDocument><reportingOwner><reportingOwnerId><rptOwnerName>Test Person</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><isDirector>1</isDirector></reportingOwnerRelationship></reportingOwner>
<nonDerivativeTable><nonDerivativeTransaction><transactionDate><value>2026-01-05</value></transactionDate>
<transactionCoding><transactionCode>S</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>100</value></transactionShares><transactionPricePerShare><value>12.5</value></transactionPricePerShare>
<transactionAcquiredDisposedCode><value>D</value></transactionAcquiredDisposedCode></transactionAmounts>
<postTransactionAmounts><sharesOwnedFollowingTransaction><value>900</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
</nonDerivativeTransaction></nonDerivativeTable></ownershipDocument>"""


def test_parse_form4():
    rows = filings.parse_form4(FORM4, "2026-01-07", "u", "T")
    assert rows[0]["insider"] == "Test Person" and rows[0]["role"] == "Director" and rows[0]["code"] == "S"
    assert rows[0]["shares"] == 100 and rows[0]["price"] == 12.5 and rows[0]["owned_after"] == 900


INFO = b"""<informationTable xmlns="http://www.sec.gov/edgar/document/thirteenf/informationtable">
<infoTable><nameOfIssuer>X CORP</nameOfIssuer><cusip>111</cusip><value>5000</value>
<shrsOrPrnAmt><sshPrnamt>50</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt></infoTable>
<infoTable><nameOfIssuer>X CORP</nameOfIssuer><cusip>111</cusip><value>10</value>
<shrsOrPrnAmt><sshPrnamt>5</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt><putCall>Put</putCall></infoTable></informationTable>"""


def test_parse_infotable_ignores_options():
    df = thirteenf.parse_infotable(INFO)
    assert len(df) == 1 and df.shares.iloc[0] == 50


def test_top_holders_flags_implausible_filer():
    cur = pd.DataFrame({"CIK": ["1", "2", "3"], "FILINGMANAGER_NAME": ["a", "b", "c"], "CUSIP": ["111"] * 3,
                        "PERIODOFREPORT": ["2026-06-30"] * 3, "shares": [10.0, 1000.0, 5.0], "value_usd": [1.0, 1.0, 1.0]})
    prior = cur.assign(shares=[8.0, 10.0, 5.0])
    out = thirteenf.top_holders(cur, prior, {"111": "T"}, {"T": 100.0}).set_index("holder")
    assert out.loc["b", "flag"] != "" and pd.isna(out.loc["b", "rank"])
    assert out.loc["a", "rank"] == 1 and out.loc["a", "prior_shares"] == 8.0


def test_reconcile_ties_and_detects_missing_price(tmp_path):
    con = store.connect(tmp_path / "t.db")
    h = config.load_holdings()
    store.replace_table(con, "holdings", h)
    first = h.symbol.iloc[0]
    rows = [{"symbol": s, "date": "2026-01-02", "close": 10.0, "adj_close": 10.0} for s in h.symbol if s != first]
    store.replace_table(con, "prices", pd.DataFrame(rows))
    assert metrics.reconcile(con).set_index("check_name").status["Every position has a price"] == "FAIL"
    store.replace_table(con, "prices", pd.DataFrame(rows + [{"symbol": first, "date": "2026-01-02", "close": 10.0, "adj_close": 10.0}]))
    checks = metrics.reconcile(con).set_index("check_name").status
    assert checks["Every position has a price"] == "PASS"
    assert checks["Total market value: SQL view equals independent recomputation"] == "PASS"
    assert checks["Weights sum to 100%"] == "PASS"


def test_compare_with_yahoo_flags_only_big_differences():
    sec = {"revenue_ttm": 100.0, "op_margin": 0.30, "net_margin": 0.20, "pe": 20.0, "ev_ebitda": None}
    yh = {"revenue": 104.0, "op_margin": 0.34, "net_margin": 0.21, "pe": 30.0, "ev_ebitda": 15.0}
    got = {r["metric"]: r for r in metrics.compare_with_yahoo(sec, yh)}
    assert not got["revenue_ttm"]["flagged"]            # 4% apart
    assert got["op_margin"]["flagged"]                   # 4 points apart
    assert not got["net_margin"]["flagged"]              # 1 point apart
    assert got["pe"]["flagged"] and got["pe"]["diff"] == pytest.approx(20 / 30 - 1)
    assert "ev_ebitda" not in got                        # no SEC figure: nothing to compare


def test_statements_are_the_preferred_basis_and_headline_is_still_recorded():
    sec = {"fcf_ttm": 100.0, "period_end": "2026-09-30"}
    yh = {"fcf": 40.0, "stmt_fcf": 98.0, "stmt_period": "2026-09-30", "yahoo_period": "2026-09-30"}
    rows = {r["basis"]: r for r in metrics.compare_with_yahoo(sec, yh)}
    assert rows["statements"]["preferred"] == 1 and not rows["statements"]["flagged"]   # agrees with Yahoo's own statements
    assert rows["headline"]["preferred"] == 0 and rows["headline"]["flagged"]            # Yahoo's summary field is the odd one out


def test_period_mismatch_is_recorded():
    sec = {"pe": 19.0, "period_end": "2026-07-26"}
    r = metrics.compare_with_yahoo(sec, {"pe": 16.0, "yahoo_period": "2026-10-25"})[0]
    assert r["flagged"] and r["sec_period"] == "2026-07-26" and r["yahoo_period"] == "2026-10-25"


def test_parse_nasdaq_history():
    import fetch
    payload = {"data": {"tradesTable": {"rows": [{"date": "11/25/2026", "close": "$870,150.00"}, {"date": "11/24/2026", "close": "149.30"}]}}}
    assert fetch.parse_nasdaq(payload) == {"2026-11-25": 870150.0, "2026-11-24": 149.30}
    assert fetch.parse_nasdaq({"data": None}) == {}


def test_price_cross_check_pass_fail_and_unavailable(tmp_path):
    con = store.connect(tmp_path / "p.db")
    h = config.load_holdings()
    store.replace_table(con, "holdings", h)
    store.replace_table(con, "prices", pd.DataFrame([{"symbol": s, "date": "2026-01-02", "close": 10.0, "adj_close": 10.0} for s in h.symbol]))
    name = "Closing prices agree with a second source (Nasdaq.com)"
    assert metrics.reconcile(con).set_index("check_name").status[name] == "WARN"          # no second source data
    good = pd.DataFrame([{"symbol": "AMZN", "date": "2026-01-02", "yahoo_close": 10.0, "nasdaq_close": 10.01, "diff": 0.001}])
    store.replace_table(con, "price_checks", good)
    assert metrics.reconcile(con).set_index("check_name").status[name] == "PASS"
    store.replace_table(con, "price_checks", good.assign(diff=0.02))
    assert metrics.reconcile(con).set_index("check_name").status[name] == "FAIL"
