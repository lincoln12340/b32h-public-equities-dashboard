# Public equities dashboard: design note

**Design.** A small pipeline (fetch, store raw, transform, reconcile) feeds SQLite; a Streamlit app reads only from the database. Positions, benchmarks and the 13F watchlist are CSV inputs, so changing a holding needs no code change. Raw responses are kept on disk and indexed, so any figure can be traced to the response it came from. Market value and weight are computed in a SQL view and re-computed independently in Python as a tie-out. Every dashboard section shows its source and last refresh. Where data is missing the app shows "n/a" and logs a gap; nothing is estimated or filled in.

**Data sources (all pulled by code at run time).**
- *Prices:* Yahoo's free chart endpoint (unofficial), including SPCX, which has data from its June 2026 listing.
- *Fundamentals:* SEC EDGAR XBRL company facts. Trailing figures are built from the last fiscal year plus year-to-date less the prior-year period. Market cap uses the share count implied by net income over diluted EPS, which works across share classes; Berkshire has no usable XBRL share count, so it uses the filing's cover page (Class B converted to Class A equivalents).
- *Ownership:* SEC 13F bulk data sets for the largest holders (latest versus prior quarter), plus each watchlist filer's two latest 13F filings fetched directly (TCI, Soroban, Two Sigma, Coatue, Lone Pine, Viking).
- *Filings and insiders:* EDGAR submissions and Form 4 XML.
- *Benchmarks:* index data needs licences, so SPY, ACWI and QQQ are used and labelled as ETF proxies.

**Reconciliation.** Market value ties to the holdings table. The pulled total is about 4.7% below the roughly $100m in the case sheet; this is shown as a pass within a 10% tolerance and is plausible given the sheet says share counts are illustrative.

**Limitations.**
- SPCX has under six months of history, so it shows no 1Y or 3Y return. It also has no full fiscal year in XBRL, so P/E, FCF yield and EV/EBITDA are n/a; growth and margins are on a year-to-date basis. Portfolio return and risk statistics exclude it by default and say so.
- 13F is long-only, lagged up to 45 days, and the bulk file for the latest quarter was not yet published, so the holders table is as of 30 June 2026 while the watchlist is as of 30 September. One filer reported impossible share counts and is excluded and flagged.
- EV excludes leases; D&A tags vary by company; GAAP earnings for Alphabet and Amazon include gains on private stakes and Berkshire's swing with investments, so the dashboard flags P/E and shows P/B for Berkshire.
- Betas use ETF proxies, and the stress test is linear (market value x beta x shock).
- Yahoo is not a contractual source and can change without notice.

**Cost, free versus production.** The prototype costs nothing: SEC EDGAR is free and Yahoo needs no key. For production I would use Twelve Data at about $79 a month for prices and FX with an SLA, keep SEC EDGAR (free), and license index data (S&P, MSCI, Nasdaq) only if benchmark tracking error matters; ETF proxies are acceptable until then.

**What I would build next.**
1. Daily scheduled refresh with alerts when an entry level is hit.
2. Switch to Twelve Data behind the same fetch interface, with corporate-action checks.
3. Issuer-level 13F history and a 13D/G feed for stake changes.
4. Adjusted-earnings view that strips mark-to-market gains using the XBRL gain tags.
5. Position changes from the holdings table over time, plus FX if non-USD names are added.
6. Tests against recorded fixtures and a data-quality dashboard that tracks gaps over time.
