"""Streamlit dashboard. Run:  streamlit run app.py   (after:  python pipeline.py)"""
import os

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

import config
import metrics
import pipeline
import risk
import store

st.set_page_config(page_title="Public equities dashboard", layout="wide")
READ_ONLY = os.environ.get("EQDASH_READONLY") == "1"  # hosted demo: data is baked in, no refresh from the UI
con = store.connect()

# ------------------------------------------------------------------ helpers
pct = lambda v, d=1: "n/a" if v is None or pd.isna(v) else f"{v:.{d}%}"
num = lambda v, d=1: "n/a" if v is None or pd.isna(v) else f"{v:,.{d}f}"
usd = lambda v: "n/a" if v is None or pd.isna(v) else f"${v:,.0f}"


def big(v):
    if v is None or pd.isna(v):
        return "n/a"
    return f"${v / 1e12:,.2f}tn" if abs(v) >= 1e12 else f"${v / 1e9:,.1f}bn" if abs(v) >= 1e9 else f"${v / 1e6:,.1f}m"


def src(area):
    st.caption(store.freshness(con, area))


pos = store.query(con, "SELECT * FROM v_positions")
if pos.empty or pos.price.isna().all():
    st.title("Public equities dashboard")
    st.warning("No data yet. Set SEC_CONTACT, then run `python pipeline.py` (or use the button in the sidebar).")
    if not READ_ONLY and st.sidebar.button("Run pipeline now"):
        with st.spinner("Fetching data (first run downloads ~200 MB of SEC 13F files)..."):
            pipeline.run()
        st.rerun()
    st.stop()

bench = config.load_benchmarks()
bench_label = dict(zip(bench.symbol, bench.label))
fund = store.query(con, "SELECT * FROM fundamentals").pivot(index="ticker", columns="metric", values="value")
fund_period = store.query(con, "SELECT ticker, MAX(period) AS period, MAX(detail) AS detail FROM fundamentals GROUP BY ticker").set_index("ticker")
notes = config.load_notes()
total_mv = pos.market_value.sum()
tickers = pos.ticker.tolist()
sym = dict(zip(pos.ticker, pos.symbol))

with st.sidebar:
    st.header("Public equities dashboard")
    st.caption("Seven single-stock positions. Every figure is pulled by code at run time; sources and refresh times are shown under each section.")
    if READ_ONLY:
        st.caption("Hosted demo: data was refreshed when this version was deployed (see the refresh times under each section).")
    elif st.button("Refresh all data"):
        with st.spinner("Running pipeline..."):
            pipeline.run()
        st.rerun()
    st.caption("Index data needs licences, so benchmarks are ETF proxies: " + "; ".join(bench.label))

st.title("Public equities dashboard")
tabs = st.tabs(["Positions & returns", "Fundamentals", "Ownership (13F)", "Filings & insiders", "Risk", "Entry signals", "Data quality"])

# ------------------------------------------------------------------ 1. positions & returns
with tabs[0]:
    c1, c2, c3 = st.columns(3)
    c1.metric("Total market value", usd(total_mv))
    c2.metric("Positions", len(pos))
    c3.metric("Prices as of", str(pos.price_date.max()))
    view = pos.assign(shares=pos.shares.map(lambda v: f"{v:,.0f}"), price=pos.price.map(lambda v: num(v, 2)),
                      market_value=pos.market_value.map(usd), weight=pos.weight.map(pct))
    st.dataframe(view[["ticker", "name", "shares", "price", "price_date", "market_value", "weight"]], hide_index=True, width="stretch")
    src("prices")

    st.subheader("Returns (total return, adjusted close)")
    all_syms = list(pos.symbol) + list(bench.symbol)
    rets = pd.DataFrame({s: metrics.returns(metrics.price_series(con, s)) for s in all_syms}).T
    rets = rets.astype(float)
    w = pos.set_index("symbol").weight
    port = metrics.portfolio_returns(rets.loc[w.index], w).set_index("horizon")
    table = rets.copy()
    label = {**{r.symbol: r.ticker for r in pos.itertuples()}, **bench_label}
    table.index = [label[s] for s in rets.index]
    table.loc["Portfolio (current weights)"] = port["return"]
    ref = st.selectbox("Show excess return versus", list(bench.symbol), format_func=lambda s: bench_label[s])
    excess = table.sub(rets.loc[ref], axis=1).drop(index=[bench_label[ref]])
    a, b = st.columns(2)
    a.markdown("**Return**")
    a.dataframe(table.map(pct), width="stretch")
    b.markdown(f"**Excess vs {bench_label[ref]}**")
    b.dataframe(excess.map(pct), width="stretch")
    cov = port.coverage
    if (cov < 0.999).any():
        st.info("Portfolio return covers only positions with enough history (weights renormalised): "
                + ", ".join(f"{h} {cov[h]:.0%}" for h in port.index if cov[h] < 0.999)
                + ". Positions with too little history (for example a recent listing) show n/a rather than an invented figure.")
    st.caption("1W = 7 calendar days, 1M = one calendar month, YTD from last close of the prior year. " + store.freshness(con, "prices"))

    st.subheader("Rebased performance")
    span = st.radio("Window", ["6M", "1Y", "3Y"], index=1, horizontal=True)
    start = pd.Timestamp(pos.price_date.max()) - pd.DateOffset(months={"6M": 6, "1Y": 12, "3Y": 36}[span])
    lines = {}
    for s in all_syms:
        ser = metrics.price_series(con, s)
        ser = ser[ser.index >= start]
        if len(ser):
            lines[label[s]] = ser / ser.iloc[0] * 100
    st.plotly_chart(px.line(pd.DataFrame(lines), labels={"value": "Rebased to 100", "index": ""}), width="stretch")
    st.plotly_chart(px.bar(pos, x="ticker", y="weight", title="Portfolio weights").update_yaxes(tickformat=".0%"), width="stretch")

# ------------------------------------------------------------------ 2. fundamentals
with tabs[1]:
    st.subheader("Fundamentals and valuation")
    cols = {"revenue_growth": "Revenue growth", "gross_margin": "Gross margin", "op_margin": "Operating margin", "net_margin": "Net margin",
            "fcf_margin": "FCF margin", "fcf_yield": "FCF yield", "pe": "P/E", "pb": "P/B", "ev_ebitda": "EV/EBITDA", "market_cap": "Market cap"}
    f = fund.reindex(tickers)
    show = pd.DataFrame(index=f.index)
    for k, name in cols.items():
        fmt = big if k == "market_cap" else (lambda v: num(v, 1) + "x") if k in ("pe", "pb", "ev_ebitda") else pct
        show[name] = f[k].map(fmt) if k in f else "n/a"
    show["Period to"] = [fund_period.period.get(t) for t in f.index]
    st.dataframe(show, width="stretch")
    src("fundamentals")
    st.caption("Revenue growth: latest year-to-date versus the same period a year earlier (SEC XBRL). Margins, FCF yield, P/E and EV/EBITDA use trailing twelve months. "
               "Market cap = price x share count implied by net income / diluted EPS (so it handles several share classes). "
               "EV = market cap + reported debt - cash and short-term investments (leases excluded). FCF = operating cash flow - capex. "
               "n/a means the SEC data does not provide the inputs; nothing is estimated. Recently listed companies have no full fiscal year yet, "
               "so trailing multiples are not shown for them.")
    st.markdown("**Where GAAP earnings mislead**")
    for t in tickers:
        if t in notes:
            st.warning(f"**{t}**: {notes[t]}")
    if "pb" in fund.columns and "BRK.A" in fund.index:
        st.info(f"Berkshire price-to-book: {num(fund.loc['BRK.A', 'pb'], 2)}x (the better yardstick for an insurer-conglomerate).")

# ------------------------------------------------------------------ 3. ownership
with tabs[2]:
    st.subheader("Largest institutional holders (SEC 13F)")
    hold = store.query(con, "SELECT * FROM holders_13f")
    if hold.empty:
        st.warning("No 13F holder data. Run the pipeline without --skip-13f.")
    else:
        t = st.selectbox("Stock", tickers)
        h = hold[(hold.ticker == t) & hold["rank"].notna()].copy()
        if h.empty:
            st.warning(f"No 13F holders found for {t} in the SEC data set.")
        else:
            h["change"] = h.shares - h.prior_shares.fillna(0)
            h["qoq"] = np.where(h.prior_shares.fillna(0) == 0, "NEW", (h.shares / h.prior_shares - 1).map(lambda v: f"{v:+.1%}" if pd.notna(v) else ""))
            out = pd.DataFrame({"Rank": h["rank"].astype(int), "Holder": h.holder, f"Shares ({h.period.iloc[0]})": h.shares.map(lambda v: f"{v:,.0f}"),
                                f"Prior ({h.prior_period.iloc[0]})": h.prior_shares.map(lambda v: "-" if pd.isna(v) else f"{v:,.0f}"),
                                "Change": h.change.map(lambda v: f"{v:+,.0f}"), "QoQ": h.qoq, "Value": h.value_usd.map(big)})
            st.dataframe(out, hide_index=True, width="stretch")
        bad = hold[hold["rank"].isna() & (hold.ticker == t)]
        if len(bad):
            with st.expander(f"{len(bad)} filer(s) excluded as implausible (data quality)"):
                st.dataframe(bad[["holder", "shares", "prior_shares", "flag"]], hide_index=True, width="stretch")
        st.caption(store.freshness(con, "thirteenf") + " Holders table: SEC Form 13F bulk data sets, latest quarter versus the one before; "
                   "13F covers long US-listed equity positions of managers over $100m and is filed up to 45 days after quarter end.")

    st.subheader("13F watchlist: what these filers bought and sold in our names")
    w = store.query(con, "SELECT * FROM watch_13f")
    ws = store.query(con, "SELECT * FROM watch_status")
    if w.empty:
        st.warning("No watchlist data.")
    else:
        w["change"] = w.shares - w.prior_shares
        w["action"] = np.select([w.prior_shares == 0, w.shares == 0, w.change > 0, w.change < 0], ["NEW position", "EXITED", "Bought", "Sold"], "Unchanged")
        w["change_pct"] = np.where(w.prior_shares > 0, w.change / w.prior_shares, np.nan)
        out = pd.DataFrame({"Filer": w.filer, "Stock": w.ticker, "Quarter": w.period, "Shares": w.shares.map(lambda v: f"{v:,.0f}"),
                            "Prior quarter": w.prior_shares.map(lambda v: f"{v:,.0f}"), "Change": w.change.map(lambda v: f"{v:+,.0f}"),
                            "Change %": w.change_pct.map(pct), "Action": w.action, "Value": w.value_usd.map(big)})
        st.dataframe(out, hide_index=True, width="stretch")
        st.caption("Latest two 13F-HR filings of each filer, fetched directly from EDGAR. Filers with no row hold none of our names.")
    with st.expander("Watchlist filers: EDGAR name check and latest filing period"):
        st.dataframe(ws, hide_index=True, width="stretch")

# ------------------------------------------------------------------ 4. filings
with tabs[3]:
    t = st.selectbox("Company", tickers, key="filings_company")
    fl = store.query(con, "SELECT form, filing_date, report_date, description, url FROM filings WHERE ticker=? ORDER BY filing_date DESC", (t,))
    st.subheader("Recent 8-K, 10-Q and 10-K filings")
    if fl.empty:
        st.warning("No filings found.")
    else:
        st.dataframe(fl, hide_index=True, width="stretch", column_config={"url": st.column_config.LinkColumn("Document", display_text="open")})
    src("filings")
    st.subheader("Form 4 insider transactions")
    f4 = store.query(con, "SELECT filing_date, insider, role, tx_date, code, acquired_disposed AS 'A/D', shares, price, owned_after, url "
                          "FROM form4 WHERE ticker=? ORDER BY tx_date DESC", (t,))
    if f4.empty:
        st.warning("No Form 4 transactions found.")
    else:
        mkt = f4[f4.code.isin(["P", "S"])]
        c1, c2 = st.columns(2)
        c1.metric("Open-market buys (P)", len(mkt[mkt.code == "P"]))
        c2.metric("Open-market sales (S)", len(mkt[mkt.code == "S"]))
        st.dataframe(f4, hide_index=True, width="stretch", column_config={"url": st.column_config.LinkColumn("Filing", display_text="open")})
        st.caption("Codes: P open-market purchase, S open-market sale, A award, M option exercise, F tax withholding, G gift. "
                   "Non-derivative transactions in the most recent Form 4 filings only. Awards and tax withholding are not discretionary trades.")
    src("form4")

# ------------------------------------------------------------------ 5. risk
with tabs[4]:
    st.subheader("Risk")
    wts = pos.set_index("symbol").weight
    conc = risk.concentration(wts)
    c = st.columns(4)
    c[0].metric("Largest position", pct(conc["top1"]))
    c[1].metric("Top 3 positions", pct(conc["top3"]))
    c[2].metric("HHI", num(conc["hhi"], 3))
    c[3].metric("Effective no. of positions", num(conc["effective_n"], 1))
    r = risk.daily_returns(con, list(pos.symbol) + list(bench.symbol))
    short = [s for s in pos.symbol if s in r and r[s].notna().sum() < 250]
    excl = st.multiselect("Exclude from portfolio statistics (short history)", list(pos.symbol), default=short,
                          help="Portfolio statistics use dates where every included position has data.")
    pw = wts.drop(excl)
    stats = risk.stats_table(r, {"S&P 500": "SPY", "Nasdaq 100": "QQQ"})
    ps = risk.portfolio_series(r, pw)
    prow = pd.DataFrame({"days": len(ps), "vol_ann": ps.std() * np.sqrt(252), "max_drawdown": risk.max_drawdown(ps),
                         "beta_S&P 500": risk.beta(ps, r["SPY"]), "beta_Nasdaq 100": risk.beta(ps, r["QQQ"])}, index=["Portfolio (ex " + ", ".join(excl) + ")" if excl else "Portfolio"])
    allst = pd.concat([stats.loc[list(pos.symbol)], prow, stats.loc[list(bench.symbol)]])
    st.dataframe(allst.assign(vol_ann=allst.vol_ann.map(pct), max_drawdown=allst.max_drawdown.map(pct),
                              **{"beta_S&P 500": allst["beta_S&P 500"].map(lambda v: num(v, 2)), "beta_Nasdaq 100": allst["beta_Nasdaq 100"].map(lambda v: num(v, 2))},
                              days=allst.days.astype(int)), width="stretch")
    st.caption("Daily returns, up to three years. Volatility annualised (x sqrt 252). Beta = covariance with the ETF proxy / its variance. "
               "Max drawdown = worst peak-to-trough fall over the same window. Short histories (days column) make these figures less reliable.")
    st.markdown("**Correlation of daily returns**")
    corr = r[list(pos.symbol)].corr(min_periods=60)
    corr.index = corr.columns = [dict(zip(pos.symbol, pos.ticker))[s] for s in corr.columns]
    st.plotly_chart(px.imshow(corr, zmin=-1, zmax=1, color_continuous_scale="RdBu_r", text_auto=".2f"), width="stretch")

    st.markdown("**Stress test**")
    s1, s2 = st.columns(2)
    idx = s1.selectbox("Shocked index", ["QQQ", "SPY"], format_func=lambda s: bench_label[s])
    shock = s2.slider("Index move", -50, 0, -20, format="%d%%") / 100
    betas = pd.Series({t: stats.loc[sym[t], f"beta_{'Nasdaq 100' if idx == 'QQQ' else 'S&P 500'}"] for t in tickers})
    stt = risk.stress(pos.set_index("ticker").market_value, betas, shock)
    stt.loc["Total (positions with a beta)"] = [stt.market_value.sum(), np.nan, stt.pnl.sum(), stt.pnl.sum() / stt.market_value[stt.beta.notna()].sum()]
    st.dataframe(stt.assign(market_value=stt.market_value.map(usd), beta=stt.beta.map(lambda v: num(v, 2)), pnl=stt.pnl.map(usd),
                            pnl_pct_of_position=stt.pnl_pct_of_position.map(pct)), width="stretch")
    st.caption(f"Linear stress: loss = market value x beta to {bench_label[idx]} x {shock:.0%}. Betas use the history shown above; "
               "a recent listing has a short, noisy beta. Real drawdowns are not linear.")
    st.caption("Source: Yahoo Finance prices, computed in this app. " + store.freshness(con, "prices"))

# ------------------------------------------------------------------ 6. entry signals
with tabs[5]:
    st.subheader("Entry-point signals")
    st.caption("Set a level per stock. Price, P/E and P/B trigger when the current value is at or below the level; FCF yield triggers at or above. "
               "Levels are stored in the entry_levels table of the local SQLite database.")
    cur = {(t, "price"): float(pos.set_index("ticker").price[t]) for t in tickers}
    for m in ("pe", "pb", "fcf_yield"):
        if m in fund.columns:
            cur.update({(t, m): fund.loc[t, m] for t in fund.index})
    levels = store.query(con, "SELECT ticker, metric, level FROM entry_levels ORDER BY ticker, metric")
    edited = st.data_editor(levels, num_rows="dynamic", width="stretch", key="levels",
                            column_config={"ticker": st.column_config.SelectboxColumn("Ticker", options=tickers, required=True),
                                           "metric": st.column_config.SelectboxColumn("Metric", options=["price", "pe", "pb", "fcf_yield"], required=True),
                                           "level": st.column_config.NumberColumn("Level (fcf_yield as a fraction, 0.05 = 5%)", required=True)})
    b1, b2 = st.columns(2)
    if b1.button("Save levels"):
        e = edited.dropna().drop_duplicates(["ticker", "metric"], keep="last").assign(updated_at=store.now())
        store.replace_table(con, "entry_levels", e)
        st.rerun()
    if b2.button("Suggest: price 10% below current for every stock"):
        e = pd.DataFrame({"ticker": tickers, "metric": "price", "level": [round(cur[(t, "price")] * 0.9, 2) for t in tickers], "updated_at": store.now()})
        store.replace_table(con, "entry_levels", pd.concat([levels.assign(updated_at=store.now()), e]).drop_duplicates(["ticker", "metric"], keep="last"))
        st.rerun()
    fl = metrics.entry_flags(levels, cur)
    if fl.empty:
        st.info("No levels set yet.")
    else:
        hit = (fl.status == "REACHED").sum()
        (st.success if hit else st.info)(f"{hit} signal(s) reached out of {len(fl)}.")
        fl["current"] = [num(v, 2) if m != "fcf_yield" else pct(v) for v, m in zip(fl.current, fl.metric)]
        st.dataframe(fl.style.map(lambda v: "background-color: #1b7f3b; color: white" if v == "REACHED" else "", subset=["status"]), hide_index=True, width="stretch")
    st.caption("Current values: price from Yahoo Finance; valuation from SEC XBRL (see Fundamentals). " + store.freshness(con, "prices"))

# ------------------------------------------------------------------ 7. data quality
with tabs[6]:
    st.subheader("Reconciliation checks")
    checks = store.query(con, "SELECT check_name AS 'check', status, detail, run_at FROM recon_checks")
    if checks.empty:
        st.warning("No checks recorded. Run the pipeline.")
    else:
        fails, warns = (checks.status == "FAIL").sum(), (checks.status == "WARN").sum()
        (st.error if fails else st.warning if warns else st.success)(f"{len(checks) - fails - warns} passed, {warns} warnings, {fails} failed.")
        color = {"PASS": "background-color: #1b7f3b; color: white", "WARN": "background-color: #b7791f; color: white", "FAIL": "background-color: #c53030; color: white"}
        st.dataframe(checks.style.map(lambda v: color.get(v, ""), subset=["status"]), hide_index=True, width="stretch")
    st.subheader("Source and last refresh, by item")
    st.dataframe(store.query(con, "SELECT area, item, source, refreshed_at, status, note FROM refresh_log ORDER BY area, item"), hide_index=True, width="stretch")
    st.subheader("Stored raw responses")
    st.dataframe(store.query(con, "SELECT source, COUNT(*) AS files, SUM(bytes) / 1e6 AS MB, MAX(fetched_at) AS last_fetched FROM raw_response GROUP BY source"),
                 hide_index=True, width="stretch")
