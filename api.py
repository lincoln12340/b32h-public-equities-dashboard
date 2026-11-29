"""JSON API over the SQLite database plus the built React front end.

Run:  python -m uvicorn api:app --port 8000      (after:  python pipeline.py  and  npm run build  in web/)
Set EQDASH_READONLY=1 to disable the pipeline refresh endpoint (hosted demo).
"""
import datetime as dt
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import config
import fetch
import metrics
import pipeline
import risk
import store

READ_ONLY = os.environ.get("EQDASH_READONLY") == "1"
app = FastAPI(title="Public equities dashboard API")
_pipeline_lock = threading.Lock()


def db():
    return store.connect()


def rows(df: pd.DataFrame) -> list:
    """DataFrame to JSON-safe records (NaN becomes null)."""
    return json.loads(df.to_json(orient="records"))


def num(v):
    return None if v is None or pd.isna(v) else float(v)


def context():
    con = db()
    pos = store.query(con, "SELECT * FROM v_positions")
    if pos.empty or pos.price.isna().all():
        raise HTTPException(503, "No data yet: run python pipeline.py")
    return con, pos


# ------------------------------------------------------------------ overview
@app.get("/api/summary")
def summary():
    con, pos = context()
    areas = store.query(con, "SELECT DISTINCT area FROM refresh_log").area.tolist()
    checks = store.query(con, "SELECT status, COUNT(*) AS n FROM recon_checks GROUP BY status").set_index("status").n.to_dict()
    bench = config.load_benchmarks()
    return {"total_mv": float(pos.market_value.sum()), "price_date": str(pos.price_date.max()), "positions": rows(pos),
            "freshness": {a: store.freshness(con, a) for a in areas}, "checks": checks, "read_only": READ_ONLY,
            "benchmarks": rows(bench), "notes": config.load_notes()}


@app.get("/api/returns")
def returns_table():
    con, pos = context()
    bench = config.load_benchmarks()
    syms = list(pos.symbol) + list(bench.symbol)
    rets = pd.DataFrame({s: metrics.returns(metrics.price_series(con, s)) for s in syms}).T.astype(float)
    w = pos.set_index("symbol").weight
    port = metrics.portfolio_returns(rets.loc[w.index], w).set_index("horizon")
    out = [{"key": r.symbol, "label": r.ticker, "kind": "position", "returns": {h: num(rets.loc[r.symbol, h]) for h in metrics.HORIZONS}} for r in pos.itertuples()]
    out += [{"key": r.symbol, "label": r.label, "kind": "benchmark", "returns": {h: num(rets.loc[r.symbol, h]) for h in metrics.HORIZONS}} for r in bench.itertuples()]
    out.append({"key": "PORT", "label": "Portfolio (current weights)", "kind": "portfolio", "returns": {h: num(port.loc[h, "return"]) for h in metrics.HORIZONS}})
    return {"horizons": metrics.HORIZONS, "rows": out, "coverage": {h: float(port.loc[h, "coverage"]) for h in metrics.HORIZONS}}


@app.get("/api/performance")
def performance(window: str = "1Y"):
    con, pos = context()
    months = {"6M": 6, "1Y": 12, "3Y": 36}.get(window, 12)
    bench = config.load_benchmarks()
    start = pd.Timestamp(pos.price_date.max()) - pd.DateOffset(months=months)
    label = {**dict(zip(pos.symbol, pos.ticker)), **dict(zip(bench.symbol, bench.symbol))}
    lines = {}
    for s in label:
        ser = metrics.price_series(con, s)
        ser = ser[ser.index >= start]
        if len(ser):
            lines[label[s]] = ser / ser.iloc[0] * 100
    df = pd.DataFrame(lines)
    df.index = df.index.strftime("%Y-%m-%d")
    df = df.round(2).reset_index(names="date")
    return {"series": rows(df), "keys": list(lines), "benchmarks": list(bench.symbol)}


# ------------------------------------------------------------------ fundamentals
@app.get("/api/fundamentals")
def fundamentals():
    con, pos = context()
    f = store.query(con, "SELECT * FROM fundamentals").pivot(index="ticker", columns="metric", values="value")
    per = store.query(con, "SELECT ticker, MAX(period) AS period, MAX(detail) AS detail FROM fundamentals GROUP BY ticker").set_index("ticker")
    notes = config.load_notes()
    yahoo_notes = config.load_yahoo_notes()
    src = store.query(con, "SELECT ticker, metric FROM fundamentals WHERE metric IN ('ev_ebitda','gross_margin','op_margin') AND detail IS NOT NULL")
    from_yahoo = {t: set(g.metric) for t, g in src.groupby("ticker")}
    diffs = store.query(con, "SELECT * FROM source_diffs")
    out = []
    for t in pos.ticker:
        row = {m: (num(f.loc[t, m]) if t in f.index and m in f.columns else None) for m in metrics.FUND_ORDER}
        ys = sorted(from_yahoo.get(t, ()))
        out.append({"ticker": t, "name": pos.set_index("ticker").name[t], "period": per.period.get(t), "note": notes.get(t),
                    "diffs": rows(diffs[diffs.ticker == t].drop(columns="ticker")), "yahoo": ys, "yahoo_notes": {m: yahoo_notes[(t, m)] for m in ys if (t, m) in yahoo_notes}, **row})
    return {"rows": out, "freshness": store.freshness(con, "fundamentals"), "freshness_yahoo": store.freshness(con, "ebitda_yahoo")}


# ------------------------------------------------------------------ ownership
@app.get("/api/ownership")
def ownership():
    con, pos = context()
    hold = store.query(con, "SELECT * FROM holders_13f")
    watch = store.query(con, "SELECT * FROM watch_13f")
    status = store.query(con, "SELECT * FROM watch_status")
    if len(watch):
        watch["change"] = watch.shares - watch.prior_shares
        watch["change_pct"] = np.where(watch.prior_shares > 0, watch.change / watch.prior_shares, np.nan)
        watch["action"] = np.select([watch.prior_shares == 0, watch.shares == 0, watch.change > 0, watch.change < 0],
                                    ["NEW", "EXITED", "BOUGHT", "SOLD"], "UNCHANGED")
    if len(hold):
        hold["change"] = hold.shares - hold.prior_shares.fillna(0)
        hold["change_pct"] = np.where(hold.prior_shares.fillna(0) > 0, hold.shares / hold.prior_shares - 1, np.nan)
        hold["is_new"] = hold.prior_shares.fillna(0) == 0
    return {"holders": rows(hold), "watchlist": rows(watch), "watch_status": rows(status), "freshness": store.freshness(con, "thirteenf")}


# ------------------------------------------------------------------ filings
@app.get("/api/filings/{ticker}")
def filings(ticker: str):
    con, _ = context()
    fl = store.query(con, "SELECT form, filing_date, report_date, description, url FROM filings WHERE ticker=? ORDER BY filing_date DESC", (ticker,))
    f4 = store.query(con, "SELECT filing_date, insider, role, tx_date, code, acquired_disposed AS ad, shares, price, owned_after, url "
                          "FROM form4 WHERE ticker=? ORDER BY tx_date DESC", (ticker,))
    return {"filings": rows(fl), "form4": rows(f4), "freshness": store.freshness(con, "filings"), "freshness_form4": store.freshness(con, "form4")}


# ------------------------------------------------------------------ risk
@app.get("/api/risk")
def risk_view(exclude: str = "auto", index: str = "QQQ", shock: float = -0.2):
    con, pos = context()
    bench = config.load_benchmarks()
    wts = pos.set_index("symbol").weight
    r = risk.daily_returns(con, list(pos.symbol) + list(bench.symbol))
    short = [s for s in pos.symbol if s in r and r[s].notna().sum() < 250]
    excl = short if exclude == "auto" else [s for s in exclude.split(",") if s]
    stats = risk.stats_table(r, {"S&P 500": "SPY", "Nasdaq 100": "QQQ"})
    ps = risk.portfolio_series(r, wts.drop(excl))
    tick = dict(zip(pos.symbol, pos.ticker))
    stat_rows = [{"name": tick.get(s, s), "kind": "position" if s in tick else "benchmark", "days": int(stats.loc[s, "days"]), "vol": num(stats.loc[s, "vol_ann"]),
                  "max_dd": num(stats.loc[s, "max_drawdown"]), "beta_sp": num(stats.loc[s, "beta_S&P 500"]), "beta_ndx": num(stats.loc[s, "beta_Nasdaq 100"])}
                 for s in list(pos.symbol) + list(bench.symbol)]
    stat_rows.insert(len(pos), {"name": "Portfolio" + (f" (ex {', '.join(excl)})" if excl else ""), "kind": "portfolio", "days": len(ps),
                                "vol": num(ps.std() * np.sqrt(252)), "max_dd": num(risk.max_drawdown(ps)),
                                "beta_sp": num(risk.beta(ps, r["SPY"])), "beta_ndx": num(risk.beta(ps, r["QQQ"]))})
    corr = r[list(pos.symbol)].corr(min_periods=60)
    beta_col = "beta_Nasdaq 100" if index == "QQQ" else "beta_S&P 500"
    betas = pd.Series({t: stats.loc[s, beta_col] for s, t in tick.items()})
    st = risk.stress(pos.set_index("ticker").market_value, betas, shock)
    covered = st.beta.notna()
    return {"concentration": risk.concentration(wts), "stats": stat_rows, "excluded": excl, "auto_excluded": short,
            "corr": {"labels": [tick[s] for s in corr.columns], "matrix": [[num(v) for v in row] for row in corr.values]},
            "stress": {"rows": [{"ticker": t, "market_value": float(st.market_value[t]), "beta": num(st.beta[t]), "pnl": num(st.pnl[t])} for t in st.index],
                       "total_pnl": float(st.pnl.sum()), "covered_mv": float(st.market_value[covered].sum()), "shock": shock, "index": index},
            "freshness": store.freshness(con, "prices")}


# ------------------------------------------------------------------ live quotes and trends
_quotes = {"t": 0.0, "data": {}}
QUOTE_TTL = 60  # seconds: at most one Yahoo call per symbol per minute


def _quote(symbol):
    try:
        payload = fetch.get(fetch.YAHOO.format(symbol=symbol, rng="1d")).json()
        meta = payload["chart"]["result"][0]["meta"]
        return symbol, {"price": float(meta["regularMarketPrice"]), "prev_close": meta.get("chartPreviousClose"),
                        "asof": dt.datetime.fromtimestamp(meta["regularMarketTime"], dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    except Exception:
        return symbol, None  # no live quote: callers fall back to the last stored close


def live_quotes(symbols):
    """Latest Yahoo quote per symbol (delayed up to about 15 minutes), cached for a minute. Display only, not stored."""
    if time.time() - _quotes["t"] > QUOTE_TTL or not set(symbols) <= set(_quotes["data"]):
        with ThreadPoolExecutor(8) as ex:
            _quotes["data"] = {s: q for s, q in ex.map(_quote, symbols) if q}
        _quotes["t"] = time.time()
    return _quotes["data"]


@app.get("/api/quotes")
def quotes():
    con, pos = context()
    q = live_quotes(list(pos.symbol))
    return {r.ticker: ({**q[r.symbol], "last_close": float(r.price), "close_date": r.price_date, "live": True} if r.symbol in q
                       else {"price": float(r.price), "last_close": float(r.price), "close_date": r.price_date, "live": False})
            for r in pos.itertuples()}


def rsi(close: pd.Series, n=14):
    d = close.diff().dropna()
    if len(d) < n + 1:
        return None
    up, down = d.clip(lower=0).rolling(n).mean().iloc[-1], (-d.clip(upper=0)).rolling(n).mean().iloc[-1]
    return 100.0 if down == 0 else float(100 - 100 / (1 + up / down))


@app.get("/api/trend/{ticker}")
def trend(ticker: str, window: str = "1Y"):
    con, pos = context()
    row = pos[pos.ticker == ticker]
    if row.empty:
        raise HTTPException(404, "unknown ticker")
    sym = row.symbol.iloc[0]
    close = metrics.price_series(con, sym, col="close")
    live = live_quotes([sym]).get(sym)
    ma50, ma200 = close.rolling(50).mean(), close.rolling(200).mean()
    months = {"3M": 3, "6M": 6, "1Y": 12, "3Y": 36}.get(window, 12)
    start = close.index[-1] - pd.DateOffset(months=months)
    df = pd.DataFrame({"close": close, "ma50": ma50, "ma200": ma200})[close.index >= start]
    last = float(live["price"]) if live else float(close.iloc[-1])
    y = close[close.index > close.index[-1] - pd.DateOffset(years=1)]
    hi, lo = float(max(y.max(), last)), float(min(y.min(), last))
    m50, m200 = num(ma50.iloc[-1]), num(ma200.iloc[-1])

    def ret(m):  # return over m months to the latest price; None if history is too short
        cut = close.index[-1] - pd.DateOffset(months=m)
        return last / float(close[close.index <= cut].iloc[-1]) - 1 if close.index[0] <= cut else None

    df.index = df.index.strftime("%Y-%m-%d")
    return {"series": rows(df.round(4).reset_index(names="date")), "last": last, "live": live, "close_date": str(close.index[-1].date()),
            "stats": {"high_52w": hi, "low_52w": lo, "pct_from_high": last / hi - 1, "range_pos": (last - lo) / (hi - lo) if hi > lo else None,
                      "ma50": m50, "ma200": m200, "vs_ma50": None if m50 is None else last / m50 - 1,
                      "vs_ma200": None if m200 is None else last / m200 - 1,
                      "ma_cross": None if m50 is None or m200 is None else ("50-day above 200-day average (uptrend)" if m50 > m200 else "50-day below 200-day average (downtrend)"),
                      "rsi14": rsi(close), "ret_1m": ret(1), "ret_3m": ret(3), "days_of_history": int(len(close))}}


# ------------------------------------------------------------------ entry signals
class Level(BaseModel):
    ticker: str
    metric: str
    level: float


def current_values(con, pos, q):
    """Current price (live where available) and valuation metrics rescaled to that price."""
    live = {r.ticker: q[r.symbol]["price"] if r.symbol in q else float(r.price) for r in pos.itertuples()}
    scale = {r.ticker: live[r.ticker] / float(r.price) for r in pos.itertuples()}
    cur = {(t, "price"): p for t, p in live.items()}
    f = store.query(con, "SELECT * FROM fundamentals").pivot(index="ticker", columns="metric", values="value")
    for m in ("pe", "pb", "fcf_yield"):  # P/E and P/B move with price; FCF yield moves inversely
        if m in f.columns:
            cur.update({(t, m): (f.loc[t, m] / scale[t] if m == "fcf_yield" else f.loc[t, m] * scale[t]) for t in f.index if t in scale})
    return cur


def entry_state():
    con, pos = context()
    q = live_quotes(list(pos.symbol))
    levels = store.query(con, "SELECT ticker, metric, level FROM entry_levels ORDER BY ticker, metric")
    flags = metrics.entry_flags(levels, current_values(con, pos, q))
    prices = {r.ticker: {"price": q[r.symbol]["price"] if r.symbol in q else float(r.price), "live": r.symbol in q,
                         "asof": q[r.symbol]["asof"] if r.symbol in q else str(r.price_date)} for r in pos.itertuples()}
    return {"flags": rows(flags), "prices": prices, "freshness": store.freshness(con, "prices"), "tickers": pos.ticker.tolist()}


@app.get("/api/entry")
def entry_get():
    return entry_state()


@app.put("/api/entry")
def entry_put(levels: list[Level]):
    con, pos = context()
    valid = {"price", "pe", "pb", "fcf_yield"}
    df = pd.DataFrame([l.model_dump() for l in levels])
    if len(df):
        if not set(df.metric) <= valid or not set(df.ticker) <= set(pos.ticker):
            raise HTTPException(422, "unknown ticker or metric")
        df = df.drop_duplicates(["ticker", "metric"], keep="last").assign(updated_at=store.now())
    store.replace_table(con, "entry_levels", df)
    return entry_state()


@app.post("/api/entry/suggest")
def entry_suggest():
    """Add a price level 10% below the current price for every stock that has no price level yet."""
    con, pos = context()
    have = set(store.query(con, "SELECT ticker FROM entry_levels WHERE metric='price'").ticker)
    new = pd.DataFrame([{"ticker": r.ticker, "metric": "price", "level": round(r.price * 0.9, 2), "updated_at": store.now()}
                        for r in pos.itertuples() if r.ticker not in have])
    if len(new):
        new.to_sql("entry_levels", con, if_exists="append", index=False)
        con.commit()
    return entry_state()


# ------------------------------------------------------------------ data quality
@app.get("/api/quality")
def quality():
    con, _ = context()
    return {"checks": rows(store.query(con, "SELECT check_name, status, detail, run_at FROM recon_checks")),
            "refresh": rows(store.query(con, "SELECT area, item, source, refreshed_at, status, note FROM refresh_log ORDER BY area, item")),
            "raw": rows(store.query(con, "SELECT source, COUNT(*) AS files, SUM(bytes) / 1e6 AS mb, MAX(fetched_at) AS last_fetched FROM raw_response GROUP BY source"))}


@app.post("/api/refresh")
def refresh():
    if READ_ONLY:
        raise HTTPException(403, "Refresh is disabled on the hosted demo")
    if not _pipeline_lock.acquire(blocking=False):
        raise HTTPException(409, "A refresh is already running")
    try:
        pipeline.run(log=lambda *_: None)
    finally:
        _pipeline_lock.release()
    return {"ok": True}


# ------------------------------------------------------------------ static front end
DIST = Path(__file__).parent / "web" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = DIST / path
        return FileResponse(f if path and f.is_file() else DIST / "index.html")
