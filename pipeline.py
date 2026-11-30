"""Pipeline: fetch -> store raw -> transform -> reconcile.

Usage:  python pipeline.py [--skip-13f] [--skip-filings]
"""
import argparse

import pandas as pd

import config
import fetch
import filings
import metrics
import store
import thirteenf

FUND_SOURCE = "SEC EDGAR XBRL company facts + Yahoo price"


def check_prices(con, holdings, bench):
    """Compare stored Yahoo closes with Nasdaq.com closes on the dates both have. A failure is logged as a gap, not hidden."""
    items = [(r.symbol, r.ticker, "stocks") for r in holdings.itertuples()] + [(r.symbol, r.symbol, "etf") for r in bench.itertuples()]
    rows = []
    for ysym, nsym, cls in items:
        try:
            nas = fetch.nasdaq_closes(con, nsym, cls)
            yh = store.query(con, "SELECT date, close FROM prices WHERE symbol=?", (ysym,)).set_index("date").close
            both = [d for d in nas if d in yh.index]
            rows += [{"symbol": ysym, "date": d, "yahoo_close": float(yh[d]), "nasdaq_close": nas[d], "diff": nas[d] / float(yh[d]) - 1} for d in both]
            store.log_refresh(con, "prices_check", ysym, "Nasdaq.com historical prices (free)", "ok" if both else "gap", f"{len(both)} dates compared")
        except Exception as exc:
            store.log_refresh(con, "prices_check", ysym, "Nasdaq.com historical prices (free)", "gap", str(exc)[:150])
    store.replace_table(con, "price_checks", pd.DataFrame(rows))


def run(skip_13f=False, skip_filings=False, log=print):
    con = store.connect()
    holdings = config.load_holdings()
    bench = config.load_benchmarks()

    log("1/5 Loading inputs and mapping tickers to SEC CIKs")
    cik_map = fetch.sec_ticker_map(con)
    holdings["cik"] = holdings.symbol.map(cik_map)
    for r in holdings[holdings.cik.isna()].itertuples():
        store.log_refresh(con, "filings", r.ticker, "SEC company_tickers.json", "gap", "ticker not found in SEC list")
    store.replace_table(con, "holdings", holdings.assign(cik=holdings.cik.astype("Int64")))

    log("2/5 Fetching prices (positions + benchmark ETF proxies)")
    errs = fetch.fetch_prices(con, list(holdings.symbol) + list(bench.symbol))
    for s, e in errs.items():
        if e:
            log(f"   GAP: no price data for {s}: {e[:100]}")

    log("2b/5 Cross-checking closing prices against a second source (Nasdaq.com)")
    check_prices(con, holdings, bench)

    log("3/5 Fetching SEC fundamentals (XBRL company facts)")
    prices = store.query(con, "SELECT symbol, close FROM v_latest_price").set_index("symbol").close
    frames, diff_rows = [], []
    for r in holdings.itertuples():
        if pd.isna(r.cik) or r.symbol not in prices:
            store.log_refresh(con, "fundamentals", r.ticker, FUND_SOURCE, "gap", "no CIK or no price")
            continue
        try:
            facts, px = fetch.sec_companyfacts(con, int(r.cik)), float(prices[r.symbol])
            f = metrics.fundamentals(facts, px)
            if f["implied_shares"] is None:  # no usable share count in XBRL facts: use the filing cover page
                cover = fetch.cover_page_shares(con, int(r.cik), fetch.sec_submissions(con, int(r.cik)), config.CLASS_B_PER_A.get(r.ticker))
                f = metrics.fundamentals(facts, px, cover_shares=cover)
            try:  # Yahoo EBITDA: cross-check for everyone, fallback multiple where SEC data cannot give one
                f = metrics.apply_yahoo_ebitda(f, fetch.yahoo_ebitda(con, r.symbol))
                store.log_refresh(con, "ebitda_yahoo", r.ticker, "Yahoo Finance via yfinance (free, unofficial)", "ok" if f["ebitda_yahoo"] else "gap", "")
            except Exception as exc:
                store.log_refresh(con, "ebitda_yahoo", r.ticker, "Yahoo Finance via yfinance (free, unofficial)", "gap", str(exc)[:150])
            diff_rows += [{**d, "ticker": r.ticker} for d in f.get("diffs", [])]
            frames.append(metrics.fundamentals_rows(r.ticker, f))
            have = sum(1 for m in metrics.FUND_ORDER if f.get(m) is not None)
            store.log_refresh(con, "fundamentals", r.ticker, FUND_SOURCE, "ok" if have > 3 else "gap", f"{have}/{len(metrics.FUND_ORDER)} metrics; period to {f.get('period_end')}")
        except Exception as exc:
            store.log_refresh(con, "fundamentals", r.ticker, FUND_SOURCE, "gap", str(exc)[:200])
            log(f"   GAP: fundamentals for {r.ticker}: {exc}")
    store.replace_table(con, "fundamentals", pd.concat(frames) if frames else pd.DataFrame())
    store.replace_table(con, "yahoo_checks", pd.DataFrame(diff_rows))

    if not skip_filings:
        log("4/5 Fetching filings and Form 4 insider transactions")
        for r in holdings.itertuples():
            if not pd.isna(r.cik):
                filings.refresh(con, r.ticker, int(r.cik))
    if not skip_13f:
        log("4b/5 Fetching 13F ownership (bulk data sets are ~100 MB each on first run)")
        fund = store.query(con, "SELECT ticker, value FROM fundamentals WHERE metric='implied_shares'").dropna().set_index("ticker").value
        thirteenf.refresh(con, holdings, fund.to_dict())

    log("5/5 Reconciling")
    checks = metrics.reconcile(con)
    for c in checks.itertuples():
        log(f"   [{c.status}] {c.check_name}: {c.detail}")
    return checks


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-13f", action="store_true")
    ap.add_argument("--skip-filings", action="store_true")
    a = ap.parse_args()
    if config.SEC_CONTACT.startswith("SET_SEC_CONTACT"):
        print("WARNING: SEC_CONTACT is not set. Set it to 'Your Name your@email' (SEC fair-access policy) before running.")
    run(a.skip_13f, a.skip_filings)
