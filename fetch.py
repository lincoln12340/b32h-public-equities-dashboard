"""HTTP fetching with retries and raw-response storage.

Sources: Yahoo chart API (free, unofficial) for prices; SEC EDGAR for everything else.
"""
import datetime as dt
import json
import time

import pandas as pd
import requests

import config
import store

YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range={rng}&interval=1d&events=div%2Csplit"
PRICE_SOURCE = "Yahoo Finance chart API (free, unofficial)"
_last_sec_call = 0.0


def sec_headers() -> dict:
    return {"User-Agent": f"EquitiesDashboardPrototype {config.SEC_CONTACT}"}


def get(url: str, retries=3, sec=False, timeout=120) -> requests.Response:
    """GET with simple retry/backoff. SEC calls are spaced (SEC allows under 10 requests a second)."""
    global _last_sec_call
    headers = sec_headers() if sec else {"User-Agent": "Mozilla/5.0"}
    for attempt in range(retries):
        if sec:
            wait = 0.15 - (time.time() - _last_sec_call)
            if wait > 0:
                time.sleep(wait)
            _last_sec_call = time.time()
        try:
            r = requests.get(url, headers=headers, timeout=timeout)
        except requests.RequestException:
            if attempt == retries - 1:
                raise
            time.sleep(1.5 * (attempt + 1))
            continue
        if r.status_code == 200:
            return r
        if r.status_code in (400, 403, 404):  # not worth retrying
            break
        time.sleep(1.5 * (attempt + 1))
    r.raise_for_status()
    return r


def fetch_raw(con, source, url, name, sec=False) -> bytes:
    r = get(url, sec=sec)
    store.save_raw(con, source, url, r.content, r.status_code, name)
    return r.content


def parse_yahoo_chart(payload: dict) -> pd.DataFrame:
    """Turn a Yahoo chart response into date / close / adj_close / volume rows."""
    res = payload["chart"]["result"][0]
    offset = res["meta"].get("gmtoffset", 0)
    dates = [dt.datetime.fromtimestamp(t + offset, dt.timezone.utc).strftime("%Y-%m-%d") for t in res["timestamp"]]
    close = res["indicators"]["quote"][0]["close"]
    adj = res["indicators"].get("adjclose", [{}])[0].get("adjclose", close)
    volume = res["indicators"]["quote"][0].get("volume") or [None] * len(dates)
    df = pd.DataFrame({"date": dates, "close": close, "adj_close": adj, "volume": volume}).dropna(subset=["close"])
    return df.drop_duplicates("date", keep="last")


def fetch_prices(con, symbols) -> dict:
    """Fetch daily prices per symbol. Failures are logged as gaps and nothing is invented."""
    out = {}
    for s in symbols:
        try:
            raw = fetch_raw(con, "yahoo_chart", YAHOO.format(symbol=s, rng=config.PRICE_RANGE), f"{s}.json")
            df = parse_yahoo_chart(json.loads(raw))
            df["symbol"] = s
            store.replace_table(con, "prices", df, "symbol=?", (s,))
            store.log_refresh(con, "prices", s, PRICE_SOURCE, "ok", f"{len(df)} daily rows to {df.date.max()}")
            out[s] = None
        except Exception as exc:
            store.log_refresh(con, "prices", s, PRICE_SOURCE, "gap", str(exc)[:200])
            out[s] = str(exc)
    return out


def sec_ticker_map(con) -> dict:
    raw = fetch_raw(con, "sec", "https://www.sec.gov/files/company_tickers.json", "company_tickers.json", sec=True)
    return {v["ticker"]: int(v["cik_str"]) for v in json.loads(raw).values()}


def sec_submissions(con, cik: int) -> dict:
    raw = fetch_raw(con, "sec_submissions", f"https://data.sec.gov/submissions/CIK{cik:010d}.json", f"{cik}.json", sec=True)
    return json.loads(raw)


def sec_companyfacts(con, cik: int) -> dict:
    raw = fetch_raw(con, "sec_companyfacts", f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", f"{cik}.json", sec=True)
    return json.loads(raw)


def cover_page_shares(con, cik: int, sub: dict, class_b_per_a: float = None):
    """Shares outstanding from the cover page (inline XBRL) of the latest 10-Q/10-K.

    Fallback for companies whose XBRL facts give no usable share count (Berkshire). Class B counts are
    converted to Class A equivalents using `class_b_per_a` when given.
    """
    import re
    rec = pd.DataFrame(sub["filings"]["recent"])
    rec = rec[rec.form.isin(["10-Q", "10-K"])].sort_values("filingDate", ascending=False)
    if rec.empty:
        return None
    row = rec.iloc[0]
    url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{row.accessionNumber.replace('-', '')}/{row.primaryDocument}"
    html = fetch_raw(con, "sec_cover_page", url, f"{cik}_{row.accessionNumber}.htm", sec=True).decode("utf-8", "ignore")
    ctx = dict(re.findall(r'<xbrli:context id="([^"]+)">(.*?)</xbrli:context>', html, re.S))
    total = 0.0
    found = False
    for attrs, val in re.findall(r'<ix:nonFraction([^>]*name="dei:EntityCommonStockSharesOutstanding"[^>]*)>(.*?)</ix:nonFraction>', html, re.S):
        ref = re.search(r'contextRef="([^"]+)"', attrs).group(1)
        scale = int(m.group(1)) if (m := re.search(r'scale="(-?\d+)"', attrs)) else 0
        n = float(re.sub(r"<[^>]+>|[,\s]", "", val)) * 10 ** scale
        is_b = bool(re.search(r"class\s*b", ctx.get(ref, ""), re.I))
        total += n / class_b_per_a if (is_b and class_b_per_a) else n
        found = True
    return total if found else None


def _last4(df, row):
    """Sum of the latest four quarters that have a value for `row`, and the latest of those quarter-ends."""
    if df is None or row not in df.index:
        return None, None
    cols = [c for c in df.columns if pd.notna(df.loc[row, c])][:4]
    return (float(df.loc[row, cols].sum()), cols[0]) if len(cols) == 4 else (None, None)


def yahoo_ebitda(con, symbol: str) -> dict:
    """Yahoo Finance data via yfinance: headline fields, plus trailing sums from its quarterly statements.

    Used to fill a few gaps (where SEC filings lack the inputs) and to cross-check SEC figures. Raw data is saved.
    """
    import yfinance as yf
    tk = yf.Ticker(symbol)
    info = tk.info
    inc, cf = tk.quarterly_income_stmt, tk.quarterly_cashflow
    store.save_raw(con, "yahoo_info", f"yfinance:{symbol}", json.dumps(info, default=str).encode(), 200, f"{symbol}.json")
    store.save_raw(con, "yahoo_statements", f"yfinance:{symbol}", json.dumps({"income": json.loads(inc.to_json(date_format="iso")),
                   "cashflow": json.loads(cf.to_json(date_format="iso"))}).encode(), 200, f"{symbol}.json")
    rev, rev_end = _last4(inc, "Total Revenue")
    opi, _ = _last4(inc, "Operating Income")
    ebitda, _ = _last4(inc, "EBITDA")
    fcf, _ = _last4(cf, "Free Cash Flow")
    mrq = info.get("mostRecentQuarter")
    return {"ebitda": info.get("ebitda"), "ev_ebitda": info.get("enterpriseToEbitda"), "ev": info.get("enterpriseValue"),
            "gross_margin": info.get("grossMargins"), "op_margin": info.get("operatingMargins"),
            "net_margin": info.get("profitMargins"), "revenue": info.get("totalRevenue"), "fcf": info.get("freeCashflow"),
            "pe": info.get("trailingPE"), "pb": info.get("priceToBook"), "market_cap": info.get("marketCap"),
            "yahoo_period": dt.datetime.fromtimestamp(mrq, dt.timezone.utc).strftime("%Y-%m-%d") if mrq else None,
            "stmt_revenue": rev, "stmt_ebitda": ebitda, "stmt_fcf": fcf, "stmt_op_margin": opi / rev if rev and opi is not None else None,
            "stmt_period": rev_end.strftime("%Y-%m-%d") if rev_end is not None else None}


NASDAQ = "https://api.nasdaq.com/api/quote/{sym}/historical"
NASDAQ_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json, text/plain, */*", "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}


def nasdaq_closes(con, sym: str, assetclass: str, days: int = 21) -> dict:
    """Recent daily closes from Nasdaq.com (free, no key): an independent second source for prices. Returns {date: close}."""
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    r = requests.get(NASDAQ.format(sym=sym), params={"assetclass": assetclass, "fromdate": since, "limit": "30"}, headers=NASDAQ_HEADERS, timeout=30)
    r.raise_for_status()
    store.save_raw(con, "nasdaq_historical", r.url, r.content, r.status_code, f"{sym}.json")
    return parse_nasdaq(r.json())


def parse_nasdaq(payload: dict) -> dict:
    rows = (payload.get("data") or {}).get("tradesTable", {}).get("rows") or []
    return {dt.datetime.strptime(x["date"], "%m/%d/%Y").strftime("%Y-%m-%d"): float(x["close"].replace("$", "").replace(",", "")) for x in rows}
