"""Scheduled events (policy decisions, CPI releases) from the verified CSV into the warehouse."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from connectors._db import ROOT, connect, upsert

CSV = ROOT / "data" / "events.csv"
PARTS = ROOT / "data" / "events_parts"
COLUMNS = ["date", "event", "event_type", "currency", "source_url"]


def build_csv(parts_dir: Path = PARTS, out: Path = CSV) -> pd.DataFrame:
    """Merge the per-series verified CSVs into data/events.csv (sorted, de-duplicated)."""
    frames = [pd.read_csv(p) for p in sorted(Path(parts_dir).glob("*.csv"))]
    df = pd.concat(frames, ignore_index=True)[COLUMNS]
    df["date"] = pd.to_datetime(df["date"]).dt.date
    if df["source_url"].isna().any() or (df["source_url"].astype(str).str.strip() == "").any():
        raise ValueError("every event needs a source_url")
    df = df.drop_duplicates(["date", "event", "currency"]).sort_values(["date", "currency", "event"])
    df.to_csv(out, index=False)
    return df


def fetch(since=None, con=None) -> int:
    con = con or connect()
    df = pd.read_csv(CSV)[COLUMNS]
    df["date"] = pd.to_datetime(df["date"]).dt.date
    con.execute("DROP TABLE IF EXISTS events")
    return upsert(con, "events", df, ["date", "event", "currency"])


def last_data_date(con):
    try:
        return con.execute("SELECT max(date) FROM events").fetchone()[0]
    except Exception:  # noqa: BLE001
        return None
