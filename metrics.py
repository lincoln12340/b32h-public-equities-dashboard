"""Transforms: returns, XBRL fundamentals and valuation, entry signals, reconciliation."""
import math

import pandas as pd

import config
import store

HORIZONS = ["1D", "1W", "1M", "YTD", "1Y", "3Y"]

# ---------------------------------------------------------------- returns


def price_series(con, symbol: str, col="adj_close") -> pd.Series:
    df = store.query(con, f"SELECT date, {col} AS v FROM prices WHERE symbol=? ORDER BY date", (symbol,))
    return pd.Series(df.v.values, index=pd.to_datetime(df.date), dtype=float)


def _at_or_before(s: pd.Series, when):
    """Last observation on or before `when`; None if the series starts later (no history, not invented)."""
    s = s[s.index <= when]
    return None if s.empty else float(s.iloc[-1])


def returns(s: pd.Series) -> dict:
    """Total returns (adjusted close) over standard horizons, ending at the last observation."""
    out = {h: None for h in HORIZONS}
    if len(s) < 2:
        return out
    end, last = s.index[-1], float(s.iloc[-1])
    targets = {
        "1W": end - pd.Timedelta(days=7),
        "1M": end - pd.DateOffset(months=1),
        "YTD": pd.Timestamp(year=end.year - 1, month=12, day=31),
        "1Y": end - pd.DateOffset(years=1),
        "3Y": end - pd.DateOffset(years=3),
    }
    out["1D"] = last / float(s.iloc[-2]) - 1
    for h, t in targets.items():
        if t < s.index[0]:
            continue  # history too short
        base = _at_or_before(s, t)
        out[h] = None if base in (None, 0) else last / base - 1
    return out


def portfolio_returns(ret: pd.DataFrame, weights: pd.Series) -> pd.DataFrame:
    """Pro-forma portfolio return at current weights; weights renormalised over positions that have data."""
    rows = []
    for h in HORIZONS:
        ok = ret[h].notna()
        w = weights[ok]
        rows.append({"horizon": h, "return": (ret.loc[ok, h] * w).sum() / w.sum() if w.sum() else None, "coverage": w.sum() / weights.sum()})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- XBRL fundamentals

REVENUE = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"]
TAGS = {
    "revenue": REVENUE,
    "gross_profit": ["GrossProfit"],
    "op_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    "da": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "DepreciationAmortizationAndAccretionNet", "Depreciation"],
}
INSTANT_TAGS = {
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "st_inv": ["MarketableSecuritiesCurrent", "ShortTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "debt_lt": ["LongTermDebtNoncurrent", "LongTermDebt"],
    "debt_st": ["LongTermDebtCurrent", "DebtCurrent"],
}


def fact_df(facts: dict, tags, unit="USD") -> pd.DataFrame:
    """Facts for the first tag with the most recent period; latest filing wins per (start, end)."""
    best = None
    for tag in tags:
        node = facts.get("facts", {}).get("us-gaap", {}).get(tag)
        if not node or unit not in node["units"]:
            continue
        df = pd.DataFrame(node["units"][unit])
        df["tag"] = tag
        if best is None or df["end"].max() > best["end"].max():
            best = df
    if best is None:
        return pd.DataFrame()
    best["start"] = pd.to_datetime(best.get("start"))
    best["end"] = pd.to_datetime(best["end"])
    return best.sort_values("filed").drop_duplicates(["start", "end"], keep="last")


def _durations(df: pd.DataFrame) -> pd.DataFrame:
    return df.dropna(subset=["start"]).assign(days=lambda x: (x.end - x.start).dt.days)


def ttm(df: pd.DataFrame):
    """Trailing twelve months = last FY + latest YTD - prior-year YTD.

    Companies with no full fiscal year in XBRL (recent listings) return the latest YTD with full=False,
    so ratios on the same period work but trailing multiples are not computed.
    """
    if df.empty or "start" not in df or df.start.isna().all():
        return None
    d = _durations(df)
    annual = d[d.days.between(350, 380)].sort_values("end")
    a = annual.iloc[-1] if len(annual) else None
    ytd = d[d.days.between(60, 349)] if a is None else d[(d.end > a.end) & d.days.between(60, 349)]
    ytd = ytd.sort_values(["end", "days"])
    y = ytd.iloc[-1] if len(ytd) else None
    prior = None
    if y is not None:
        p = d[(abs((d.end - (y.end - pd.DateOffset(years=1))).dt.days) <= 12) & (abs(d.days - y.days) <= 12)]
        prior = p.iloc[-1].val if len(p) else None
    if a is None:
        if y is None:
            return None
        return {"ttm": y.val, "end": y.end, "annual": None, "prior_annual": None, "ytd": y.val, "prior_ytd": prior, "full": False}
    out = {"ttm": a.val, "end": a.end, "annual": a.val, "prior_annual": annual.iloc[-2].val if len(annual) > 1 else None,
           "ytd": None, "prior_ytd": None, "full": True}
    if y is not None and prior is not None:
        out.update(ttm=a.val + y.val - prior, end=y.end, ytd=y.val, prior_ytd=prior)
    return out


def latest_quarter(df: pd.DataFrame):
    """Most recent single-quarter fact as (start, end, value), or None."""
    if df.empty or df.start.isna().all():
        return None
    d = _durations(df)
    q = d[d.days.between(80, 100)].sort_values("end")
    return None if q.empty else (q.iloc[-1].start, q.iloc[-1].end, q.iloc[-1].val)


def latest_instant(facts: dict, tags):
    df = fact_df(facts, tags)
    if df.empty:
        return None
    r = df.sort_values("end").iloc[-1]
    return float(r.val), r.end


def _safe_div(a, b):
    return None if a is None or b in (None, 0) or (isinstance(b, float) and math.isnan(b)) else a / b


def fundamentals(facts: dict, price: float, cover_shares: float = None) -> dict:
    """Compute fundamentals and valuation from SEC XBRL company facts. Missing inputs give None (a gap).

    Shares = latest-quarter net income / diluted EPS (works across share classes); `cover_shares` is the fallback.
    """
    dfs = {k: fact_df(facts, v, unit="USD/shares" if k == "eps" else "USD") for k, v in TAGS.items()}
    t = {k: ttm(df) for k, df in dfs.items()}
    inst = {k: latest_instant(facts, v) for k, v in INSTANT_TAGS.items()}
    rev_t = t["revenue"]
    full = bool(rev_t and rev_t["full"])
    out = {"period_end": None if rev_t is None else rev_t["end"].strftime("%Y-%m-%d"), "basis": "TTM" if full else "latest YTD"}

    def g(k):  # ignore a series that is stale relative to revenue (e.g. a tag the company stopped using)
        return None if t[k] is None or rev_t is None or t[k]["end"] != rev_t["end"] else t[k]["ttm"]

    rev, ni = g("revenue"), g("net_income")
    if rev_t and rev_t["prior_ytd"]:
        out["revenue_growth"], out["revenue_growth_basis"] = rev_t["ytd"] / rev_t["prior_ytd"] - 1, "latest YTD vs prior-year YTD"
    elif rev_t and rev_t["prior_annual"]:
        out["revenue_growth"], out["revenue_growth_basis"] = rev_t["annual"] / rev_t["prior_annual"] - 1, "latest FY vs prior FY"
    out["revenue_ttm"] = rev if full else None
    out["gross_margin"] = _safe_div(g("gross_profit"), rev)
    out["op_margin"] = _safe_div(g("op_income"), rev)
    out["net_margin"] = _safe_div(ni, rev)
    fcf = None if g("ocf") is None or g("capex") is None else g("ocf") - g("capex")
    out["fcf_ttm"] = fcf if full else None
    out["fcf_margin"] = _safe_div(fcf, rev)
    eps = g("eps")
    out["eps_ttm"] = eps if full else None

    q_ni, q_eps = latest_quarter(dfs["net_income"]), latest_quarter(dfs["eps"])
    shares = None
    if q_ni and q_eps and q_ni[:2] == q_eps[:2]:
        shares = _safe_div(q_ni[2], q_eps[2])
    elif eps is not None:
        shares = _safe_div(ni, eps)
    if shares is None or shares <= 0:
        shares = cover_shares
    out["implied_shares"] = shares
    mcap = None if shares is None or shares <= 0 else price * shares
    out["market_cap"] = mcap
    out["pe"] = None if not full or not out["eps_ttm"] or out["eps_ttm"] < 0 else price / out["eps_ttm"]
    out["fcf_yield"] = _safe_div(out["fcf_ttm"], mcap)
    eq = inst["equity"]
    out["pb"] = None if eq is None or mcap is None or eq[0] <= 0 else mcap / eq[0]
    cash = sum(v[0] for k, v in inst.items() if k in ("cash", "st_inv") and v)
    debt = sum(v[0] for k, v in inst.items() if k in ("debt_lt", "debt_st") and v)
    out["net_debt"] = debt - cash
    ebitda = None if not full or g("op_income") is None or g("da") is None else g("op_income") + g("da")
    out["ebitda_ttm"] = ebitda
    out["ev"] = None if mcap is None else mcap + debt - cash
    out["ev_ebitda"] = None if out["ev"] is None or not ebitda or ebitda <= 0 else out["ev"] / ebitda
    return out


FUND_ORDER = ["revenue_ttm", "revenue_growth", "gross_margin", "op_margin", "net_margin", "fcf_ttm", "fcf_margin", "fcf_yield",
              "eps_ttm", "pe", "pb", "ev_ebitda", "market_cap", "ev", "ebitda_ttm", "net_debt", "implied_shares", "ebitda_yahoo"]


YAHOO_NOTE = "Yahoo Finance (SEC filings lack the inputs)"


TOL_REL, TOL_PP = 0.10, 0.02  # flag if a level differs by more than 10%, or a margin by more than 2 percentage points
PRICE_TOL = 0.005              # closing prices from two sources should agree within 0.5%
COMPARE = {  # our metric: (key in Yahoo's headline fields, how to compare)
    "revenue_ttm": ("revenue", "rel"), "ebitda_ttm": ("ebitda", "rel"), "op_margin": ("op_margin", "pp"), "net_margin": ("net_margin", "pp"),
    "fcf_ttm": ("fcf", "rel"), "pe": ("pe", "rel"), "pb": ("pb", "rel"), "market_cap": ("market_cap", "rel"), "ev_ebitda": ("ev_ebitda", "rel"),
}
COMPARE_STMT = {  # same metrics where Yahoo's own quarterly statements (latest four quarters) can be used: the like-for-like check
    "revenue_ttm": ("stmt_revenue", "rel"), "ebitda_ttm": ("stmt_ebitda", "rel"), "op_margin": ("stmt_op_margin", "pp"), "fcf_ttm": ("stmt_fcf", "rel"),
}


def _compare_one(metric, basis, a, b, kind, sec_period, yahoo_period):
    diff = a - b if kind == "pp" else a / b - 1
    return {"metric": metric, "basis": basis, "sec_value": float(a), "yahoo_value": float(b), "diff": float(diff), "kind": kind,
            "flagged": int(abs(diff) > (TOL_PP if kind == "pp" else TOL_REL)), "sec_period": sec_period, "yahoo_period": yahoo_period}


def compare_with_yahoo(f: dict, y: dict) -> list:
    """SEC-based figures stay primary. Compare each with Yahoo's and flag differences beyond the tolerance.

    Where Yahoo's quarterly statements are available they are the preferred basis (same four quarters as the SEC figure);
    Yahoo's headline summary field is also recorded, since it sometimes disagrees with Yahoo's own statements.
    """
    rows = []
    for metric, (key, kind) in COMPARE.items():
        a = f.get(metric)
        if a is None:
            continue
        got = []
        stmt = COMPARE_STMT.get(metric)
        if stmt and y.get(stmt[0]) not in (None, 0):
            got.append(_compare_one(metric, "statements", a, y[stmt[0]], stmt[1], f.get("period_end"), y.get("stmt_period")))
        if y.get(key) not in (None, 0):
            got.append(_compare_one(metric, "headline", a, y[key], kind, f.get("period_end"), y.get("yahoo_period")))
        for i, r in enumerate(got):
            r["preferred"] = int(i == 0)
        rows += got
    return rows


def apply_yahoo_ebitda(f: dict, y: dict) -> dict:
    """Keep Yahoo's EBITDA for cross-checking. Fill EV/EBITDA and margins from Yahoo only where the SEC-based figure is missing."""
    f = dict(f)
    f["diffs"] = compare_with_yahoo(f, y)  # before any Yahoo fill-in, so only SEC-based figures are compared
    f["ebitda_yahoo"] = y.get("ebitda")
    f["sources"] = {}
    for metric in ("ev_ebitda", "gross_margin", "op_margin"):
        if f.get(metric) is None and y.get(metric) is not None:
            f[metric], f["sources"][metric] = y[metric], YAHOO_NOTE
    return f


def fundamentals_rows(ticker: str, f: dict) -> pd.DataFrame:
    rows = [{"ticker": ticker, "metric": m, "value": f.get(m), "period": f.get("period_end"),
             "detail": f.get("revenue_growth_basis") if m == "revenue_growth" else f.get("sources", {}).get(m)} for m in FUND_ORDER]
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- entry signals


def entry_flags(levels: pd.DataFrame, current: dict) -> pd.DataFrame:
    """`current` maps (ticker, metric) -> current value. Price, P/E and P/B trigger at or below the level; FCF yield at or above."""
    rows = []
    for r in levels.itertuples():
        cur = current.get((r.ticker, r.metric))
        if cur is None or (isinstance(cur, float) and math.isnan(cur)):
            state = "no data"
        elif r.metric == "fcf_yield":
            state = "REACHED" if cur >= r.level else "waiting"
        else:
            state = "REACHED" if cur <= r.level else "waiting"
        rows.append({"ticker": r.ticker, "metric": r.metric, "level": r.level, "current": cur, "status": state})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- reconciliation


def reconcile(con) -> pd.DataFrame:
    """Checks that the dashboard figures tie to inputs and to each other. Results are stored and shown."""
    checks = []
    add = lambda name, ok, detail: checks.append((name, "WARN" if ok is None else ("PASS" if ok else "FAIL"), detail))
    pos = store.query(con, "SELECT * FROM v_positions")
    inputs = config.load_holdings()
    missing = pos[pos.price.isna()].ticker.tolist()
    add("Every position has a price", not missing, "all priced" if not missing else f"no price for {', '.join(missing)}")

    merged = inputs.merge(pos, on="ticker", suffixes=("_csv", "_db"))
    ok = len(merged) == len(inputs) and (merged.shares_csv == merged.shares_db).all()
    add("Holdings table ties to inputs/holdings.csv (shares)", ok, f"{len(inputs)} positions, {inputs.shares.sum():,.0f} shares in CSV")

    priced = pos.dropna(subset=["price"])
    sql_total = priced.market_value.sum()
    py_total = sum(r.shares * r.price for r in priced.itertuples())
    add("Total market value: SQL view equals independent recomputation", abs(sql_total - py_total) < 0.01,
        f"SQL ${sql_total:,.2f} vs Python ${py_total:,.2f}")
    add("Position market values sum to total", abs(priced.market_value.sum() - sql_total) < 0.01, f"${sql_total:,.2f}")
    add("Weights sum to 100%", abs(priced.weight.sum() - 1) < 1e-9, f"{priced.weight.sum():.6%}")

    dev = sql_total / config.EXPECTED_TOTAL_USD - 1
    add("Total roughly agrees with the ~$100m stated in the case sheet", True if abs(dev) <= config.EXPECTED_TOLERANCE else None,
        f"pulled total ${sql_total:,.0f} is {dev:+.1%} vs ${config.EXPECTED_TOTAL_USD:,.0f} (share counts are illustrative)")

    age = pd.Timestamp.now().normalize() - pd.to_datetime(priced.price_date).max()
    add("Prices are recent (last close within 5 days)", age.days <= 5, f"latest price date {priced.price_date.max()} ({age.days} days old)")
    dates = priced.price_date.nunique()
    add("All positions priced on the same date", dates == 1, f"{dates} distinct price date(s)")

    d = store.query(con, "SELECT * FROM yahoo_checks WHERE preferred=1")
    if len(d):
        off = d[d.flagged == 1]
        add("SEC-based figures agree with Yahoo (revenue, EBITDA, margins, P/E, P/B, FCF, market cap, EV/EBITDA)", True if off.empty else None,
            f"{len(d)} comparisons, {len(off)} differ beyond tolerance (10%, or 2 points for margins): "
            + ("none" if off.empty else ", ".join(f"{r.ticker} {r.metric}" for r in off.itertuples()))[:400] + ". SEC filings remain the primary source.")
    pc = store.query(con, "SELECT * FROM price_checks")
    if pc.empty:
        add("Closing prices agree with a second source (Nasdaq.com)", None, "second source unavailable: prices rest on Yahoo alone")
    else:
        bad = pc[pc["diff"].abs() > PRICE_TOL]
        add("Closing prices agree with a second source (Nasdaq.com)", True if bad.empty else False,
            f"{len(pc)} closes compared across {pc.symbol.nunique()} symbols, largest gap {pc['diff'].abs().max():.3%} (tolerance {PRICE_TOL:.1%})"
            + ("" if bad.empty else "; off: " + ", ".join(f"{r.symbol} {r.date}" for r in bad.head(8).itertuples())))
    for area in ("prices", "prices_check", "fundamentals", "filings", "form4", "thirteenf"):
        bad = store.query(con, "SELECT item, note FROM refresh_log WHERE area=? AND status!='ok'", (area,))
        add(f"Source gaps: {area}", True if bad.empty else None, "none" if bad.empty else "; ".join(f"{r.item}: {r.note}" for r in bad.itertuples())[:300])
    df = pd.DataFrame(checks, columns=["check_name", "status", "detail"])
    df["run_at"] = store.now()
    store.replace_table(con, "recon_checks", df)
    return df
