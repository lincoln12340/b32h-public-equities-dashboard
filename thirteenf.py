"""Institutional ownership from SEC EDGAR 13F filings.

Largest holders per stock: SEC "Form 13F data sets" (quarterly bulk files of every filer's information table).
Watchlist filers: each filer's two most recent 13F-HR filings fetched directly from EDGAR.
13F covers long US-listed equity positions of managers above $100m; it is filed up to 45 days after quarter end.
"""
import io
import re
import xml.etree.ElementTree as ET
import zipfile

import pandas as pd

import config
import fetch
import store

SOURCE_BULK = "SEC Form 13F data sets (bulk)"
SOURCE_WATCH = "SEC EDGAR 13F-HR filings"
DATASET_PAGE = "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets"


def dataset_urls() -> list:
    """Latest bulk data set URLs, newest first, discovered from the SEC page (file names change each quarter)."""
    html = fetch.get(DATASET_PAGE, sec=True).text
    links = re.findall(r'href="(/files/[^"]*form13f\.zip)"', html, re.I)
    return ["https://www.sec.gov" + p for p in links]


def download_dataset(con, url: str):
    path = config.RAW / "sec_13f_datasets" / url.split("/")[-1]
    if not path.exists():  # cached: the files are ~100 MB each
        path.parent.mkdir(parents=True, exist_ok=True)
        r = fetch.get(url, sec=True, timeout=600)
        path.write_bytes(r.content)
        con.execute("INSERT INTO raw_response (source,url,path,bytes,sha256,http_status,fetched_at) VALUES (?,?,?,?,?,?,?)",
                    ("sec_13f_datasets", url, str(path.relative_to(config.ROOT)), len(r.content), "", r.status_code, store.now()))
        con.commit()
    return path


def read_dataset(path, cusips: set, name_patterns: dict):
    """Return (rows for our CUSIPs, submission info, filer names, cusip->ticker found by issuer name)."""
    with zipfile.ZipFile(path) as z:
        names = {n.upper(): n for n in z.namelist()}
        sub = pd.read_csv(z.open(names["SUBMISSION.TSV"]), sep="\t", dtype=str)
        cover = pd.read_csv(z.open(names["COVERPAGE.TSV"]), sep="\t", dtype=str)
        parts = []
        for chunk in pd.read_csv(z.open(names["INFOTABLE.TSV"]), sep="\t", dtype=str, chunksize=500_000):
            hit = chunk.CUSIP.isin(cusips)
            for ticker, pat in name_patterns.items():
                hit |= chunk.NAMEOFISSUER.str.upper().str.contains(pat, na=False)
            parts.append(chunk[hit])
    rows = pd.concat(parts)
    rows = rows[rows.PUTCALL.isna() & (rows.SSHPRNAMTTYPE == "SH")]
    rows = rows.assign(SSHPRNAMT=rows.SSHPRNAMT.astype(float), VALUE=rows.VALUE.astype(float))
    sub = sub[sub.SUBMISSIONTYPE == "13F-HR"]
    info = sub[["ACCESSION_NUMBER", "CIK", "FILING_DATE", "PERIODOFREPORT"]].merge(
        cover[["ACCESSION_NUMBER", "FILINGMANAGER_NAME"]], on="ACCESSION_NUMBER")
    return rows, info


def holders_by_stock(rows: pd.DataFrame, info: pd.DataFrame) -> pd.DataFrame:
    """Total shares and value per (filer, cusip) for the data set's latest reporting period.

    Late filings for older quarters are dropped, and a filer's latest original 13F-HR is used if it filed twice.
    """
    info = info.assign(period=pd.to_datetime(info.PERIODOFREPORT, format="%d-%b-%Y"), filed=pd.to_datetime(info.FILING_DATE, format="%d-%b-%Y"))
    info = info[info.period == info.period.max()].sort_values("filed").drop_duplicates("CIK", keep="last")
    info = info.assign(PERIODOFREPORT=info.period.dt.strftime("%Y-%m-%d"))
    m = rows.merge(info, on="ACCESSION_NUMBER")
    return (m.groupby(["CIK", "FILINGMANAGER_NAME", "CUSIP", "PERIODOFREPORT"], as_index=False)
              .agg(shares=("SSHPRNAMT", "sum"), value_usd=("VALUE", "sum")))


MAX_HOLDER_SHARE = 0.25  # a single 13F filer reporting more than this share of a company is treated as a likely filing error


def top_holders(cur: pd.DataFrame, prior: pd.DataFrame, cusip_to_ticker: dict, shares_out: dict, n=10) -> pd.DataFrame:
    """Top n holders per stock with prior-quarter shares. Implausibly large positions are kept but flagged and unranked."""
    out = []
    caps = {c: (shares_out.get(t) or float("inf")) * MAX_HOLDER_SHARE for c, t in cusip_to_ticker.items()}
    # a filer with one impossible position in our names is treated as having filed erroneous share counts throughout
    bad_filers = set(cur[cur.shares > cur.CUSIP.map(caps)].CIK)
    for cusip, ticker in cusip_to_ticker.items():
        c = cur[cur.CUSIP == cusip].sort_values("shares", ascending=False).copy()
        bad = c.CIK.isin(bad_filers)
        c["flag"] = ""
        c.loc[bad, "flag"] = f"filer reported > {MAX_HOLDER_SHARE:.0%} of a company's shares outstanding: likely filing error, excluded"
        keep = pd.concat([c[~bad].head(n), c[bad]])
        keep["rank"] = list(range(1, len(c[~bad].head(n)) + 1)) + [None] * int(bad.sum())
        p = prior[prior.CUSIP == cusip].groupby("CIK").shares.sum()
        keep["prior_shares"] = keep.CIK.map(p)
        keep["ticker"] = ticker
        out.append(keep)
    df = pd.concat(out) if out else pd.DataFrame()
    return df.rename(columns={"FILINGMANAGER_NAME": "holder", "PERIODOFREPORT": "period"}).assign(cik=lambda d: d.CIK.astype(int))


# ------------------------------------------------------------- watchlist (direct from EDGAR)


def parse_infotable(xml: bytes) -> pd.DataFrame:
    """Parse a 13F information table XML (namespace-agnostic) into cusip / issuer / shares / value."""
    rows = []
    for el in ET.fromstring(xml).iter():
        if el.tag.split("}")[-1] != "infoTable":
            continue
        d = {c.tag.split("}")[-1]: c for c in el}
        sh = {c.tag.split("}")[-1]: (c.text or "").strip() for c in d["shrsOrPrnAmt"]}
        rows.append({"cusip": d["cusip"].text.strip(), "issuer": d["nameOfIssuer"].text.strip(), "value": float(d["value"].text),
                     "shares": float(sh["sshPrnamt"]), "type": sh["sshPrnamtType"], "putcall": d["putCall"].text if "putCall" in d else None})
    df = pd.DataFrame(rows)
    return df[(df.type == "SH") & df.putcall.isna()] if len(df) else df


def latest_13f_filings(sub: dict, k=2) -> list:
    r = pd.DataFrame(sub["filings"]["recent"])
    r = r[r.form == "13F-HR"].sort_values("reportDate", ascending=False).head(k)
    return list(zip(r.accessionNumber, r.reportDate, r.filingDate))


def infotable_url(con, cik: int, accession: str) -> str:
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/"
    idx = fetch.get(base + "index.json", sec=True).json()
    xmls = [i for i in idx["directory"]["item"] if i["name"].lower().endswith(".xml") and "primary_doc" not in i["name"].lower()]
    if not xmls:
        raise ValueError("no information table found")
    big = max(xmls, key=lambda i: int(i.get("size") or 0))
    return base + big["name"]


def watchlist_positions(con, filer: str, cik: int, cusip_to_ticker: dict):
    """Our names in a filer's latest two 13F-HR filings. Returns (rows DataFrame, status dict)."""
    sub = fetch.sec_submissions(con, cik)
    filings = latest_13f_filings(sub)
    status = {"filer": filer, "cik": cik, "edgar_name": sub.get("name"), "period": None, "prior_period": None, "note": ""}
    if not filings:
        status["note"] = "no 13F-HR filings found"
        return pd.DataFrame(), status
    tables = []
    for acc, period, _ in filings:
        url = infotable_url(con, cik, acc)
        xml = fetch.fetch_raw(con, "sec_13f_infotable", url, f"{cik}_{acc}.xml", sec=True)
        tables.append((period, url, parse_infotable(xml)))
    status["period"] = tables[0][0]
    status["prior_period"] = tables[1][0] if len(tables) > 1 else None
    cur_period, cur_url, cur = tables[0]
    prior = tables[1][2] if len(tables) > 1 else pd.DataFrame(columns=["cusip", "shares"])
    rows = []
    for cusip, ticker in cusip_to_ticker.items():
        c, p = cur[cur.cusip == cusip], prior[prior.cusip == cusip]
        if c.empty and p.empty:
            continue
        rows.append({"filer": filer, "cik": cik, "ticker": ticker, "shares": c.shares.sum(), "prior_shares": p.shares.sum(),
                     "value_usd": c.value.sum(), "period": cur_period, "prior_period": status["prior_period"], "filing_url": cur_url})
    return pd.DataFrame(rows), status


def refresh(con, holdings: pd.DataFrame, shares_out: dict = None):
    """Run both parts. Returns the cusip map actually used."""
    notes = config.load_watchlist()
    patterns = {r.ticker: r.issuer_match for r in holdings.itertuples() if r.issuer_match and not r.cusip}
    cusip_to_ticker = {r.cusip: r.ticker for r in holdings.itertuples() if r.cusip}
    urls = dataset_urls()[:2]
    if len(urls) < 2:
        store.log_refresh(con, "thirteenf", "bulk", SOURCE_BULK, "gap", "could not find two bulk data sets")
    else:
        cur_rows, cur_info = read_dataset(download_dataset(con, urls[0]), set(cusip_to_ticker), patterns)
        pri_rows, pri_info = read_dataset(download_dataset(con, urls[1]), set(cusip_to_ticker), patterns)
        for ticker, pat in patterns.items():  # discover CUSIPs for names without one (e.g. recent listings)
            found = cur_rows[cur_rows.NAMEOFISSUER.str.upper().str.contains(pat, na=False)].groupby("CUSIP").SSHPRNAMT.sum()
            if len(found):
                cusip_to_ticker[found.idxmax()] = ticker
            else:
                store.log_refresh(con, "thirteenf", ticker, SOURCE_BULK, "gap", f"issuer '{pat}' not found in 13F data")
        cur, pri = holders_by_stock(cur_rows, cur_info), holders_by_stock(pri_rows, pri_info)
        top = top_holders(cur, pri, cusip_to_ticker, shares_out or {})
        store.replace_table(con, "holders_13f", top.assign(prior_period=pri.PERIODOFREPORT.max() if len(pri) else None))
        for t in set(top.ticker) if len(top) else []:
            store.log_refresh(con, "thirteenf", t, SOURCE_BULK, "ok", f"top holders as of {top[top.ticker == t].period.iloc[0]}")
    all_rows, statuses = [], []
    for w in notes.itertuples():
        try:
            rows, st = watchlist_positions(con, w.filer, int(w.cik), cusip_to_ticker)
            all_rows.append(rows)
            statuses.append(st)
            store.log_refresh(con, "thirteenf", w.filer, SOURCE_WATCH, "ok" if st["period"] else "gap", st["note"] or f"period {st['period']}")
        except Exception as exc:
            statuses.append({"filer": w.filer, "cik": int(w.cik), "edgar_name": None, "period": None, "prior_period": None, "note": str(exc)[:150]})
            store.log_refresh(con, "thirteenf", w.filer, SOURCE_WATCH, "gap", str(exc)[:200])
    store.replace_table(con, "watch_13f", pd.concat(all_rows) if all_rows else pd.DataFrame())
    store.replace_table(con, "watch_status", pd.DataFrame(statuses))
    return cusip_to_ticker
