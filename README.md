# Public equities dashboard (B32H case study, Part 2)

A Python + SQL (SQLite) pipeline and Streamlit dashboard for seven single-stock positions. Every number is fetched by code at run time from a public source, stored raw, transformed with tested code and reconciled. Nothing is hard-coded: positions, benchmarks and the 13F watchlist are CSV inputs.

## Run it

Needs Python 3.10-3.12 (3.14 currently has pandas build problems on Windows) and an internet connection.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

# REQUIRED: SEC fair-access policy needs a contact in the User-Agent. Use your own name and email.
$env:SEC_CONTACT = "Your Name your.email@example.com"

.venv\Scripts\python pipeline.py          # fetch -> store raw -> transform -> reconcile (first run ~5 minutes)
.venv\Scripts\streamlit run app.py        # dashboard at http://localhost:8501
.venv\Scripts\python -m pytest            # tests
```

`SEC_CONTACT` must be set; the default is a placeholder and SEC may throttle or block it. The first run downloads two SEC 13F bulk files (~100 MB each, cached under `data/raw`; allow ~300 MB of disk). Options: `--skip-13f`, `--skip-filings` for quicker runs. The dashboard sidebar also has a "Refresh all data" button.

**Screen recording:** the dashboard has seven tabs (Positions & returns, Fundamentals, Ownership, Filings & insiders, Risk, Entry signals, Data quality). A walk-through of all seven fits in five minutes; use any screen recorder on `http://localhost:8501`.

## Layout

| File | Purpose |
|---|---|
| `inputs/*.csv` | Positions (`holdings.csv`), benchmark ETF proxies, 13F watchlist, GAAP commentary |
| `config.py` | Paths, settings, `SEC_CONTACT` |
| `fetch.py` | HTTP with retry; Yahoo chart prices; SEC submissions and XBRL company facts; raw responses saved to `data/raw` and indexed in `raw_response` |
| `store.py`, `schema.sql` | SQLite schema, views (`v_latest_price`, `v_positions` compute market value and weight in SQL), refresh log |
| `metrics.py` | Returns, XBRL fundamentals and valuation, entry-signal logic, reconciliation checks |
| `thirteenf.py` | 13F holders (SEC bulk data sets) and watchlist filers (filings fetched directly) |
| `filings.py` | 8-K / 10-Q / 10-K list and Form 4 parsing |
| `risk.py` | Concentration, volatility, beta, drawdown, correlation, stress test |
| `pipeline.py` | Orchestration |
| `app.py` | Streamlit dashboard |
| `tests/` | pytest tests on synthetic inputs (no network) |

## Data sources

* **Prices (positions and ETF proxies):** Yahoo Finance chart endpoint, free and unofficial, no key. It can change or throttle without notice. Production: Twelve Data (about $79 a month for prices and FX).
* **Fundamentals, filings, Form 4, 13F:** SEC EDGAR (free): submissions API, XBRL company facts, Form 4 XML, 13F bulk data sets and 13F-HR information tables.
* **Benchmarks:** index data needs licences, so labelled ETF proxies are used: SPY (S&P 500), ACWI (MSCI ACWI), QQQ (Nasdaq 100).

## What the dashboard checks and what can show "n/a"

The Data quality tab shows reconciliation checks (total market value from the SQL view versus an independent recomputation, holdings versus the CSV, weights sum to 100%, price recency, the pulled total versus the roughly $100m in the case sheet, and any source gaps) and a source and last-refreshed line per item. If a source has no data for a stock or metric, the dashboard shows `n/a` and logs a gap; it never fills it in.

## Known limitations

See `note.md`. In short: unofficial price source, 13F lag and coverage, simplified EV and share-count methods, linear stress test, short history for recently listed names.

## Hosted demo (Azure App Service)

Set `EQDASH_READONLY=1` to hide the refresh controls. The hosted copy ships a pre-built `data/dashboard.db` (no raw files) and starts with
`python -m streamlit run app.py --server.port 8000 --server.address 0.0.0.0 --server.headless true`.
