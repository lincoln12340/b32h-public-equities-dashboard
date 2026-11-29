# Public equities dashboard: design note

**Design.** A small pipeline (fetch, store raw, transform, reconcile) feeds SQLite; the web app reads only from the database (through a thin API). Positions, benchmarks and the 13F watchlist are CSV inputs. Raw responses are kept on disk and indexed, so any figure traces back to its source response. Market value and weight come from a SQL view and are re-computed independently in Python as a tie-out. Every section shows its source and last refresh. Missing data shows as "n/a" and is logged as a gap; nothing is estimated.

**Data sources (pulled by code at run time).**
- *Prices:* Yahoo's free chart endpoint (unofficial), including SPCX from its June 2026 listing.
- *Fundamentals:* SEC XBRL company facts. Trailing figures = last fiscal year + year-to-date - prior-year period. Market cap uses the share count implied by net income over diluted EPS (works across share classes); Berkshire has no usable XBRL share count, so its filing cover page is used (Class B converted to Class A equivalents).
- *Ownership:* SEC 13F bulk data sets (largest holders, latest vs prior quarter) plus each watchlist filer's two latest 13F filings fetched directly (TCI, Soroban, Two Sigma, Coatue, Lone Pine, Viking).
- *Filings and insiders:* EDGAR submissions and Form 4 XML.
- *Benchmarks:* index data needs licences, so SPY, ACWI and QQQ are used, labelled as ETF proxies.

**Reconciliation.** Market value ties to the holdings table. The pulled total is about 4.7% below the roughly $100m in the case sheet, within the 10% tolerance and consistent with the sheet's "illustrative" share counts.

**Limitations.**
- SPCX has under six months of history (no 1Y or 3Y return) and no full fiscal year in XBRL, so its P/E and FCF yield are n/a and growth and margins are year-to-date. Its EV/EBITDA, and Berkshire's (no operating income in its filings), come from Yahoo and are labelled as such. Portfolio risk statistics exclude it by default.
- 13F is long-only and lagged up to 45 days. The bulk file for the latest quarter was not yet published, so the holders table is as of 30 June 2026 and the watchlist as of 30 September. One filer reported impossible share counts and is excluded and flagged.
- EV excludes leases. Where both exist, SEC-derived EBITDA is checked against Yahoo's: Meta and Nvidia differ by more than 10% (likely timing and definitions), which the Data quality page flags. Alphabet and Amazon earnings include gains on private stakes and Berkshire's swing with investments, so P/E is flagged and Berkshire shows P/B.
- Betas use ETF proxies; the stress test is linear (value x beta x shock).
- Yahoo is not a contractual source.

**Cost.** The prototype is free: SEC EDGAR needs no key and neither does Yahoo. In production I would use Twelve Data at about $79 a month for prices and FX, keep SEC EDGAR free, and licence index data only if benchmark tracking matters.

**Next.**
1. Scheduled daily refresh with alerts when an entry level is hit.
2. Twelve Data behind the same fetch interface, with corporate-action checks.
3. An earnings view that strips mark-to-market gains using the XBRL gain tags.
4. Holdings history over time and recorded-fixture tests.
