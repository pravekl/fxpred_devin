"""Scheduled macro events (central bank decisions, CPI releases)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "events.csv"
COLUMNS = ["date", "event", "currency", "source_url"]


def load_events(path=DEFAULT_PATH) -> pd.DataFrame:
    df = pd.read_csv(path)
    missing = set(COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"events file missing columns: {sorted(missing)}")
    df = df[COLUMNS].copy()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    df["currency"] = df["currency"].str.upper().str.strip()
    return df.sort_values("date").reset_index(drop=True)


def event_dates_for_pair(df: pd.DataFrame, base: str, quote: str) -> list[pd.Timestamp]:
    """Event dates relevant to the pair: base, quote, or USD (Fed moves every pair)."""
    wanted = {base.upper(), quote.upper(), "USD"}
    dates = df.loc[df["currency"].isin(wanted), "date"]
    return sorted(pd.Timestamp(d) for d in dates.drop_duplicates())
