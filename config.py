"""Configuration and inputs. Positions, benchmarks and the 13F watchlist live in inputs/*.csv."""
import os
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
INPUTS = ROOT / "inputs"
DATA = ROOT / "data"
RAW = DATA / "raw"
DB_PATH = Path(os.environ.get("EQDASH_DB", DATA / "dashboard.db"))

# SEC requires a descriptive User-Agent with contact details. SET THIS before running.
SEC_CONTACT = os.environ.get("SEC_CONTACT", "SET_SEC_CONTACT_ENV_VAR your-email@example.com")

# Case-sheet statement (total about $100m), used only as a sanity check on pulled prices.
EXPECTED_TOTAL_USD = 100_000_000
EXPECTED_TOLERANCE = 0.10

PRICE_RANGE = "5y"      # enough for 3Y returns plus a margin
FORM4_PER_COMPANY = 12  # most recent Form 4 filings parsed per company
FILINGS_PER_FORM = 5    # most recent 8-K / 10-Q / 10-K shown per company


def load_holdings() -> pd.DataFrame:
    return pd.read_csv(INPUTS / "holdings.csv", dtype={"cusip": str}).fillna({"cusip": "", "issuer_match": ""})


def load_benchmarks() -> pd.DataFrame:
    return pd.read_csv(INPUTS / "benchmarks.csv")


def load_watchlist() -> pd.DataFrame:
    return pd.read_csv(INPUTS / "watchlist.csv")


def load_notes() -> dict:
    return dict(pd.read_csv(INPUTS / "notes.csv").values)


# Share-class structure (a legal fact, not a market figure): Class B shares per Class A share, used only to express
# Berkshire's cover-page share count in Class A equivalents so it matches the BRK.A price.
CLASS_B_PER_A = {"BRK.A": 1500}


def load_yahoo_notes() -> dict:
    """{(ticker, metric): note} explaining why a Yahoo figure is shown."""
    df = pd.read_csv(INPUTS / "yahoo_notes.csv")
    return {(r.ticker, r.metric): r.note for r in df.itertuples()}


def load_diff_notes() -> dict:
    """{(ticker, metric): explanation} for differences between SEC figures and Yahoo's, investigated against the stored data."""
    df = pd.read_csv(INPUTS / "diff_notes.csv")
    return {(r.ticker, r.metric): r.note for r in df.itertuples()}
