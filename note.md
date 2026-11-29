# Public equities dashboard: design note

**Design.** A small pipeline (fetch, store raw, transform, reconcile) feeds SQLite; the web app reads only from the database (through a thin API). Positions, benchmarks and the 13F watchlist are CSV inputs. Raw responses are kept on disk and indexed, so any figure traces back to its source response. Market value and weight come from a SQL view and are re-computed independently in Python as a tie-out. Every section shows its source and last refresh. Missing data shows as "n/a" and is logged as a gap; nothing is estimated.

**Data sources (pulled by code at run time).**
- *Prices:* Yahoo's free chart endpoint (unofficial), including SPCX from its June 2026 listing.
- *Fundamentals:* SEC XBRL company facts. Trailing figures = last fiscal year + year-to-date - prior-year period. Market cap uses the share count implied by net income over diluted EPS (works across share classes); Berkshire's comes from its filing cover page (Class B converted to Class A).
- *Ownership:* SEC 13F bulk data sets (largest holders, latest vs prior quarter) plus each watchlist filer's two latest 13F filings fetched directly (TCI, Soroban, Two Sigma, Coatue, Lone Pine, Viking).
- *Filings and insiders:* EDGAR submissions and Form 4 XML.
- *Benchmarks:* index data needs licences, so SPY, ACWI and QQQ are used, labelled as ETF proxies.

**Reconciliation.** Market value ties to the holdings table. The pulled total is about 4.7% below the roughly $100m in the case sheet, within the 10% tolerance and consistent with the sheet's "illustrative" share counts.

**Limitations.**
- SPCX has under six months of history (no 1Y or 3Y return) and no full fiscal year in XBRL, so its P/E and FCF yield are n/a and growth and margins are year-to-date. Where filings lack an input (gross margin for most names, Berkshire and SpaceX EV/EBITDA), Yahoo's figure is shown and tagged. Portfolio risk statistics exclude it by default.
- 13F is long-only and lagged up to 45 days. The bulk file for the latest quarter was not yet published, so the holders table is as of 30 June 2026 and the watchlist as of 30 September. One filer reported impossible share counts and is excluded and flagged.
- EV excludes leases. SEC figures stay primary and are compared with Yahoo's across nine metrics; differences beyond 10% (2 points for margins) are flagged beside the number. Today 15 of 54 differ, mostly free-cash-flow definitions, plus Nvidia, where Yahoo likely includes a newer quarter. Alphabet and Amazon earnings include gains on private stakes and Berkshire's swing with investments, so P/E is flagged and Berkshire shows P/B.
- Betas use ETF proxies; the stress test is linear (value x beta x shock).
- Yahoo is not a contractual source.

**Cost.** The prototype is free: SEC EDGAR needs no key and neither does Yahoo. In production I would use Twelve Data at about $79 a month for prices and FX, keep SEC EDGAR free, and licence index data only if benchmark tracking matters.

**Next.** Scheduled refresh with push alerts when an entry level is hit (levels already trigger on live, 15-minute-delayed quotes, with price and volume charts); Twelve Data behind the same fetch interface; an earnings view stripping mark-to-market gains using XBRL gain tags; holdings history and recorded-fixture tests.
