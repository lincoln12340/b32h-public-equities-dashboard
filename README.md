# Public equities dashboard (B32H case study, Part 2)

A Python + SQL (SQLite) pipeline, a small FastAPI JSON layer and a React dashboard for seven single-stock positions. Every number is fetched by code at run time from a public source, stored raw, transformed with tested code and reconciled. Nothing is hard-coded: positions, benchmarks and the 13F watchlist are CSV inputs.

## Run it

Needs Python 3.10-3.12 (3.14 currently has pandas build problems on Windows) and an internet connection. Node is only needed to rebuild the front end; the built files are in `web/dist`.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

# REQUIRED: SEC fair-access policy needs a contact in the User-Agent. Use your own name and email.
$env:SEC_CONTACT = "Your Name your.email@example.com"

.venv\Scripts\python pipeline.py                          # fetch -> store raw -> transform -> reconcile (first run ~5 minutes)
.venv\Scripts\python -m uvicorn api:app --port 8000       # dashboard at http://localhost:8000
```

`SEC_CONTACT` must be set; the default is a placeholder and SEC may throttle or block it. The first run downloads two SEC 13F bulk files (~100 MB each, cached under `data/raw`; allow ~300 MB of disk). Options: `--skip-13f`, `--skip-filings` for quicker runs. The sidebar also has a "Refresh data" button that re-runs the pipeline.

Tests: `pip install -r requirements-dev.txt` then `python -m pytest`.

Front-end development (optional): `cd web; npm install; npm run dev` (proxies `/api` to port 8000), and `npm run build` to refresh `web/dist`.

**Screen recording:** the dashboard has seven pages (Overview, Fundamentals, Ownership, Filings & insiders, Risk, Entry signals, Data quality). A walk-through fits in five minutes; use any screen recorder on `http://localhost:8000`.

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
| `api.py` | FastAPI JSON endpoints and static hosting of the React build |
| `web/` | React (Vite + Recharts) front end |
| `tests/` | pytest tests on synthetic inputs (no network) |

## Data sources

* **Prices (positions and ETF proxies):** Yahoo Finance chart endpoint, free and unofficial, no key. It can change or throttle without notice. Closing prices are cross-checked against Nasdaq.com's free historical-price endpoint (a second, independent source; a mismatch beyond 0.5% fails the check on the Data quality page). Production: Twelve Data (about $79 a month for prices and FX).
* **Yahoo fallback:** Yahoo Finance via `yfinance` fills EV/EBITDA, gross margin and operating margin only where SEC filings lack the inputs. Each such cell is tagged "Yahoo" with an explanation (`inputs/yahoo_notes.csv`); SEC figures stay primary: revenue, EBITDA, margins, free cash flow, P/E, P/B, market cap and EV/EBITDA are compared with Yahoo's, and differences beyond 10% (2 points for margins) are flagged on the Fundamentals and Data quality pages.
* **Fundamentals, filings, Form 4, 13F:** SEC EDGAR (free): submissions API, XBRL company facts, Form 4 XML, 13F bulk data sets and 13F-HR information tables.
* **Benchmarks:** index data needs licences, so labelled ETF proxies are used: SPY (S&P 500), ACWI (MSCI ACWI), QQQ (Nasdaq 100).

## Live prices and trends

The Entry signals page uses the latest Yahoo quote (delayed up to about 15 minutes, cached for 60 seconds, refreshed every minute while open) so levels trigger on the current price, with P/E, P/B and FCF yield re-based to it. Each stock has a simple price and volume chart (1M to 3Y) drawn from stored daily data, with your entry price as a dashed line. Live quotes are display-only and are not stored; if Yahoo is unreachable the page falls back to the last stored close.

## What the dashboard checks and what can show "n/a"

The Data quality page shows reconciliation checks (total market value from the SQL view versus an independent recomputation, holdings versus the CSV, weights sum to 100%, price recency, the pulled total versus the roughly $100m in the case sheet, and any source gaps) and a source and last-refreshed line per item. If a source has no data for a stock or metric, the dashboard shows `n/a` and logs a gap; it never fills it in.

## Known limitations

See `note.md`. In short: unofficial price source, 13F lag and coverage, simplified EV and share-count methods, linear stress test, short history for recently listed names.

## What I would build next

**A management-delivery tracker.** From 8-K earnings releases and 10-K/10-Q commentary, extract the dated commitments management makes (launches, capacity or cost targets, guidance), storing each with the exact quote, filing link, date made and date promised. Later filings then mark each as met on time, met late (with days of slippage), missed or quietly dropped. Per company this gives a hit rate, on-time rate, average slip and how often targets are reworded or dropped, comparable across the seven names and over time, as a measure of management efficiency.

A language model would act only as a parser: every item is tied to a quoted passage, a person reviews it, and accuracy is checked on a labelled sample. Vague wording, sandbagged targets and selection mean it is a signal, not a verdict.

**Also next:** scheduled alerts when an entry level is hit.

## Hosted demo (Azure App Service)

Set `EQDASH_READONLY=1` to disable the refresh endpoint. The hosted copy ships a pre-built `data/dashboard.db` (no raw files) and starts with
`python -m uvicorn api:app --host 0.0.0.0 --port 8000`.
