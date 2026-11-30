# Public equities dashboard: design note

**Design.** A small pipeline (fetch, store raw, transform, reconcile) feeds SQLite; the web app reads only from the database through a thin API. Positions, benchmarks and the 13F watchlist are CSV inputs. Raw responses are kept for traceability. Market value and weight come from a SQL view and are re-computed in Python as a tie-out. Each section shows its source and refresh time; missing data shows as "n/a", never estimated.

**Data sources (pulled by code at run time).** Prices and live quotes: Yahoo's free chart endpoint (unofficial), including SPCX from its June 2026 listing, cross-checked against Nasdaq.com's free closes. Fundamentals, filings, Form 4 and 13F: SEC EDGAR (free). Market cap uses the share count implied by net income over diluted EPS, which works across share classes. Index data needs licences, so SPY, ACWI and QQQ are used, labelled as ETF proxies.

**Reconciliation.** Market value ties to the holdings table, and closing prices agree with the second source. The pulled total is 4.7% below the roughly $100m in the case sheet, within tolerance given the sheet's "illustrative" share counts.

**Limitations.**
- SPCX has under six months of history and no full fiscal year in XBRL, so it has no 1Y/3Y return, P/E or FCF yield. Where filings lack an input (gross margin for most names, two EV/EBITDA figures), Yahoo's figure is shown and tagged.
- SEC figures stay primary and are compared with Yahoo's (its quarterly statements where possible) on nine metrics. 10 of 54 differ by over 10% and are flagged and explained: mostly Yahoo's EBITDA including non-operating gains, and Nvidia's newer quarter.
- 13F is long-only and lagged up to 45 days: holders are as of 30 June, the watchlist as of 30 September. One filer with impossible share counts is excluded and flagged.
- Alphabet and Amazon earnings include gains on private stakes, and Berkshire's swing with investments, so P/E is flagged and Berkshire shows P/B. The stress test is linear.

**Cost.** The prototype is free. In production I would use Twelve Data at about $79 a month for prices and FX, keep SEC EDGAR free, and licence index data only if benchmark tracking matters.

**What I would build next: a management-delivery tracker.** From 8-K earnings releases and 10-K/10-Q commentary, extract the dated commitments management makes (launches, capacity or cost targets, guidance), storing each with the exact quote, filing link, date made and date promised. Later filings then mark each as met on time, met late (with days of slippage), missed or quietly dropped. Per company this gives a hit rate, on-time rate, average slip and how often targets are reworded or dropped, comparable across our seven names and over time, as a measure of management efficiency. A language model would act only as a parser: every item tied to a quoted passage, human review, accuracy checked on a labelled sample. Vague wording, sandbagged targets and selection make it a signal, not a verdict.

Also: scheduled alerts when an entry level is hit.
