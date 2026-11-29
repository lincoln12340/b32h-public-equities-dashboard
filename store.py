"""SQLite storage: schema, raw-response index, refresh log, helpers."""
import datetime as dt
import hashlib
import sqlite3
from pathlib import Path

import pandas as pd

import config


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def connect(path=None) -> sqlite3.Connection:
    path = Path(path or config.DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript((config.ROOT / "schema.sql").read_text(encoding="utf-8"))
    if "volume" not in [r[1] for r in con.execute("PRAGMA table_info(prices)")]:  # databases created before volume was stored
        con.execute("ALTER TABLE prices ADD COLUMN volume REAL")
        con.commit()
    return con


def save_raw(con, source: str, url: str, content: bytes, status: int, name: str) -> Path:
    """Write the untouched response body to data/raw/<source>/<name> and index it."""
    folder = config.RAW / source
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(content)
    con.execute(
        "INSERT INTO raw_response (source,url,path,bytes,sha256,http_status,fetched_at) VALUES (?,?,?,?,?,?,?)",
        (source, url, str(path.relative_to(config.ROOT)), len(content), hashlib.sha256(content).hexdigest(), status, now()),
    )
    con.commit()
    return path


def replace_table(con, table: str, df: pd.DataFrame, where: str = "", params=()):
    """Delete rows (optionally only those matching `where`) and insert df."""
    con.execute(f"DELETE FROM {table} {('WHERE ' + where) if where else ''}", params)
    if len(df):
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
        df = df[[c for c in cols if c in df.columns]]
        df.to_sql(table, con, if_exists="append", index=False)
    con.commit()


def log_refresh(con, area: str, item: str, source: str, status: str, note: str = ""):
    con.execute("INSERT OR REPLACE INTO refresh_log VALUES (?,?,?,?,?,?)", (area, item, source, now(), status, note))
    con.commit()


def query(con, sql: str, params=()) -> pd.DataFrame:
    return pd.read_sql_query(sql, con, params=params)


def freshness(con, area: str) -> str:
    """Caption text: source and last refresh for an area of the dashboard."""
    df = query(con, "SELECT MAX(source) AS source, MAX(refreshed_at) AS t, SUM(status!='ok') AS bad, COUNT(*) AS n FROM refresh_log WHERE area=?", (area,))
    if df.empty or df.loc[0, "n"] == 0:
        return "No refresh recorded yet - run the pipeline."
    r = df.loc[0]
    gaps = f" ({int(r.bad)} item(s) with gaps)" if r.bad else ""
    return f"Source: {r.source}. Last refreshed: {r.t}{gaps}."
