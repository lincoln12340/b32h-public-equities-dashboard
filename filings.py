"""Recent 8-K / 10-Q / 10-K filings and Form 4 insider transactions from SEC EDGAR."""
import xml.etree.ElementTree as ET

import pandas as pd

import config
import fetch
import store

SOURCE = "SEC EDGAR submissions API + Form 4 XML"
WANTED = ("8-K", "10-Q", "10-K", "10-K/A")


def _recent(sub: dict) -> pd.DataFrame:
    return pd.DataFrame(sub["filings"]["recent"])


def _doc_url(cik: int, accession: str, doc: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{doc}"


def recent_filings(sub: dict, ticker: str, cik: int) -> pd.DataFrame:
    df = _recent(sub)
    df = df[df.form.isin(WANTED)].copy()
    df["form_group"] = df.form.str.replace("/A", "", regex=False)
    df = df.sort_values("filingDate", ascending=False).groupby("form_group").head(config.FILINGS_PER_FORM)
    df["description"] = df.apply(lambda r: r["items"] if r["form"] == "8-K" and r["items"] else r["primaryDocDescription"], axis=1)
    df["url"] = [_doc_url(cik, a, d) for a, d in zip(df.accessionNumber, df.primaryDocument)]
    return pd.DataFrame({"ticker": ticker, "form": df.form, "filing_date": df.filingDate, "report_date": df.reportDate,
                         "description": df.description, "url": df.url}).sort_values("filing_date", ascending=False)


def form4_candidates(sub: dict, cik: int) -> list:
    """Most recent Form 4 filings as (filing_date, raw xml url). The primary doc is an HTML rendering; strip it."""
    df = _recent(sub)
    df = df[df.form == "4"].sort_values("filingDate", ascending=False).head(config.FORM4_PER_COMPANY)
    return [(d, _doc_url(cik, a, p.split("/")[-1])) for d, a, p in zip(df.filingDate, df.accessionNumber, df.primaryDocument)]


def _txt(node, path):
    el = node.find(path)
    return el.text.strip() if el is not None and el.text else None


def parse_form4(xml: bytes, filing_date: str, url: str, ticker: str) -> list:
    """Non-derivative transactions only (open-market trades, awards, tax withholding, gifts)."""
    root = ET.fromstring(xml)
    owner = _txt(root, "reportingOwner/reportingOwnerId/rptOwnerName")
    rel = root.find("reportingOwner/reportingOwnerRelationship")
    role = ""
    if rel is not None:
        if _txt(rel, "officerTitle"):
            role = _txt(rel, "officerTitle")
        elif _txt(rel, "isDirector") in ("1", "true"):
            role = "Director"
        elif _txt(rel, "isTenPercentOwner") in ("1", "true"):
            role = "10% owner"
    rows = []
    for t in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        num = lambda p: float(_txt(t, p)) if _txt(t, p) else None
        rows.append({"ticker": ticker, "filing_date": filing_date, "insider": owner, "role": role,
                     "tx_date": _txt(t, "transactionDate/value"), "code": _txt(t, "transactionCoding/transactionCode"),
                     "shares": num("transactionAmounts/transactionShares/value"),
                     "price": num("transactionAmounts/transactionPricePerShare/value"),
                     "acquired_disposed": _txt(t, "transactionAmounts/transactionAcquiredDisposedCode/value"),
                     "owned_after": num("postTransactionAmounts/sharesOwnedFollowingTransaction/value"), "url": url})
    return rows


def refresh(con, ticker: str, cik: int):
    """Fetch submissions, store filings and Form 4 rows for one company."""
    try:
        sub = fetch.sec_submissions(con, cik)
    except Exception as exc:
        store.log_refresh(con, "filings", ticker, SOURCE, "gap", str(exc)[:200])
        store.log_refresh(con, "form4", ticker, SOURCE, "gap", str(exc)[:200])
        return
    f = recent_filings(sub, ticker, cik)
    store.replace_table(con, "filings", f, "ticker=?", (ticker,))
    store.log_refresh(con, "filings", ticker, SOURCE, "ok" if len(f) else "gap", f"{len(f)} filings")
    rows = []
    for date, url in form4_candidates(sub, cik):
        try:
            rows += parse_form4(fetch.fetch_raw(con, "sec_form4", url, f"{cik}_{url.split('/')[-2]}.xml", sec=True), date, url, ticker)
        except Exception:
            continue  # one unparseable filing should not drop the rest
    store.replace_table(con, "form4", pd.DataFrame(rows), "ticker=?", (ticker,))
    store.log_refresh(con, "form4", ticker, SOURCE, "ok" if rows else "gap", f"{len(rows)} transactions" if rows else "no Form 4 transactions found")
