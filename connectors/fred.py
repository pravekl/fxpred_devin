"""FRED daily macro series (VIX, broad USD index, Brent) into fred_series."""
from __future__ import annotations

import io
import os

import pandas as pd
import requests

from connectors._db import connect, upsert

SERIES = {
    "VIXCLS": "CBOE Volatility Index: VIX (index, daily close)",
    "DTWEXBGS": "Nominal Broad U.S. Dollar Index (Jan 2006=100, daily)",
    "DCOILBRENTEU": "Crude Oil Prices: Brent - Europe (USD/barrel, daily)",
}
START = "2015-01-01"
API_URL = "https://api.stlouisfed.org/fred/series/observations"
CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
TABLE = "fred_series"
STATUS = None


def _get(url: str, params: dict) -> requests.Response:
    # FRED times out requests with unrecognised custom User-Agents; use the library default.
    r = requests.get(url, params=params, timeout=60)
    r.raise_for_status()
    return r


def _clean(df: pd.DataFrame, series_id: str) -> pd.DataFrame:
    df = df.rename(columns={df.columns[0]: "date", df.columns[1]: "value"})[["date", "value"]]
    df["value"] = pd.to_numeric(df["value"].replace(".", None), errors="coerce")
    df = df.dropna(subset=["value"])
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df["series_id"] = series_id
    return df[["date", "series_id", "value"]].astype({"value": "float64"})


def fetch_series(series_id: str, start: str, api_key: str | None = None) -> pd.DataFrame:
    if api_key:
        js = _get(API_URL, {"series_id": series_id, "api_key": api_key, "file_type": "json",
                            "observation_start": start}).json()
        raw = pd.DataFrame(js.get("observations", []), columns=["date", "value"])
    else:
        raw = pd.read_csv(io.StringIO(_get(CSV_URL, {"id": series_id, "cosd": start}).text))
    df = _clean(raw, series_id)
    return df[df["date"] >= pd.Timestamp(start).date()]


def fetch(since=None, con=None) -> int:
    global STATUS
    con = con or connect()
    api_key = os.environ.get("FRED_API_KEY")
    STATUS = "ok" if api_key else "ok (keyless csv)"
    start = str(since) if since else START
    frames = [fetch_series(sid, start, api_key) for sid in SERIES]
    df = pd.concat(frames, ignore_index=True)
    return upsert(con, TABLE, df, ["date", "series_id"])


def last_data_date(con):
    # fetchall (not _db.last_date's fetchone) so no pending result blocks later con.register calls.
    try:
        return con.execute(f"SELECT max(date) FROM {TABLE}").fetchall()[0][0]
    except Exception:  # noqa: BLE001 - table missing
        return None
