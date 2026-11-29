"""Upcoming FX-moving events (curated CSV, one row per event and pair) into the warehouse. Context only."""
from __future__ import annotations

import pandas as pd

from connectors._db import ROOT, connect, upsert

CSV = ROOT / "data" / "manual" / "events_upcoming.csv"
IMPACT_RANK = {"High": 2, "Medium": 1, "Low": 0}


def load(path=None) -> pd.DataFrame:
    df = pd.read_csv(path or CSV, dtype=str).fillna("")
    df["date"] = pd.to_datetime(df["date"]).dt.date
    if (df["source_url"].str.strip() == "").any():
        raise ValueError("every upcoming event needs a source_url")
    return df.drop_duplicates(["event_id", "pair"])


def fetch(since=None, con=None) -> int:
    df = load()  # validate before replacing the stored schedule
    con = con or connect()
    con.execute("DROP TABLE IF EXISTS events_upcoming")
    return upsert(con, "events_upcoming", df, ["event_id", "pair"])


def last_data_date(con):
    try:
        return con.execute("SELECT max(date) FROM events_upcoming").fetchone()[0]
    except Exception:  # noqa: BLE001
        return None


def for_pair(df: pd.DataFrame, pair: str, min_impact: str = "Medium") -> pd.DataFrame:
    """Medium/High events for a pair, keyed to the business day markets react (weekend -> next Monday),
    ordered most important first: higher impact, then more pairs affected, then label confidence."""
    if df.empty:
        return df
    df = df[(df["pair"] == pair) & (df["impact_prior"].map(IMPACT_RANK).fillna(-1) >= IMPACT_RANK[min_impact])].copy()
    d = pd.to_datetime(df["date"])
    df["bday"] = (d + pd.offsets.BDay(0)).dt.date
    df["_rank"] = df["impact_prior"].map(IMPACT_RANK)
    df["_breadth"] = df["affects_pairs"].str.count(";") + 1
    df["_conf"] = df["label_confidence"].map({"high": 2, "medium": 1, "low": 0}).fillna(0)
    return df.sort_values(["bday", "_rank", "_breadth", "_conf"], ascending=[True, False, False, False])
