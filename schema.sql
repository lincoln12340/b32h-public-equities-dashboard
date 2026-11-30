-- SQLite schema. Raw responses live on disk (data/raw); this table indexes them.
CREATE TABLE IF NOT EXISTS raw_response (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL, url TEXT NOT NULL, path TEXT NOT NULL,
    bytes INTEGER, sha256 TEXT, http_status INTEGER, fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS refresh_log (
    area TEXT NOT NULL, item TEXT NOT NULL, source TEXT NOT NULL,
    refreshed_at TEXT NOT NULL, status TEXT NOT NULL, note TEXT,
    PRIMARY KEY (area, item)
);
CREATE TABLE IF NOT EXISTS holdings (
    ticker TEXT PRIMARY KEY, name TEXT, shares REAL NOT NULL, symbol TEXT NOT NULL,
    cusip TEXT, issuer_match TEXT, cik INTEGER
);
CREATE TABLE IF NOT EXISTS prices (
    symbol TEXT NOT NULL, date TEXT NOT NULL, close REAL, adj_close REAL, volume REAL,
    PRIMARY KEY (symbol, date)
);
CREATE TABLE IF NOT EXISTS fundamentals (
    ticker TEXT NOT NULL, metric TEXT NOT NULL, value REAL, period TEXT, detail TEXT,
    PRIMARY KEY (ticker, metric)
);
CREATE TABLE IF NOT EXISTS filings (
    ticker TEXT, form TEXT, filing_date TEXT, report_date TEXT, description TEXT, url TEXT
);
CREATE TABLE IF NOT EXISTS form4 (
    ticker TEXT, filing_date TEXT, insider TEXT, role TEXT, tx_date TEXT, code TEXT,
    shares REAL, price REAL, acquired_disposed TEXT, owned_after REAL, url TEXT
);
CREATE TABLE IF NOT EXISTS holders_13f (
    ticker TEXT, rank INTEGER, holder TEXT, cik INTEGER, shares REAL, value_usd REAL,
    prior_shares REAL, period TEXT, prior_period TEXT, flag TEXT
);
CREATE TABLE IF NOT EXISTS watch_13f (
    filer TEXT, cik INTEGER, ticker TEXT, shares REAL, prior_shares REAL,
    value_usd REAL, period TEXT, prior_period TEXT, filing_url TEXT
);
CREATE TABLE IF NOT EXISTS watch_status (
    filer TEXT, cik INTEGER, edgar_name TEXT, period TEXT, prior_period TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS entry_levels (
    ticker TEXT NOT NULL, metric TEXT NOT NULL CHECK (metric IN ('price','pe','pb','fcf_yield')),
    level REAL NOT NULL, updated_at TEXT NOT NULL,
    PRIMARY KEY (ticker, metric)
);
CREATE TABLE IF NOT EXISTS recon_checks (
    check_name TEXT, status TEXT, detail TEXT, run_at TEXT
);

DROP VIEW IF EXISTS v_latest_price;
CREATE VIEW v_latest_price AS
SELECT p.symbol, p.date, p.close
FROM prices p
JOIN (SELECT symbol, MAX(date) AS d FROM prices GROUP BY symbol) m
  ON m.symbol = p.symbol AND m.d = p.date;

DROP VIEW IF EXISTS v_positions;
CREATE VIEW v_positions AS
WITH pos AS (
    SELECT h.ticker, h.name, h.shares, h.symbol, lp.date AS price_date, lp.close AS price,
           h.shares * lp.close AS market_value
    FROM holdings h LEFT JOIN v_latest_price lp ON lp.symbol = h.symbol
)
SELECT *, market_value / (SELECT SUM(market_value) FROM pos) AS weight FROM pos;

-- SEC-based figure versus Yahoo, per metric. basis: 'statements' (Yahoo's own quarterly statements, same four quarters)
-- or 'headline' (Yahoo's summary field). preferred=1 marks the comparison that drives flags on the dashboard.
CREATE TABLE IF NOT EXISTS yahoo_checks (
    ticker TEXT NOT NULL, metric TEXT NOT NULL, basis TEXT NOT NULL, preferred INTEGER, sec_value REAL, yahoo_value REAL,
    diff REAL, kind TEXT, flagged INTEGER, sec_period TEXT, yahoo_period TEXT, PRIMARY KEY (ticker, metric, basis)
);
-- Closing prices from a second, independent source (Nasdaq.com) against the stored Yahoo closes.
CREATE TABLE IF NOT EXISTS price_checks (
    symbol TEXT NOT NULL, date TEXT NOT NULL, yahoo_close REAL, nasdaq_close REAL, diff REAL, PRIMARY KEY (symbol, date)
);
