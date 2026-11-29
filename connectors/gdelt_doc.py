"""GDELT DOC 2.0 daily article volume + average tone per currency (live context only, not a model feature).

Uses the `gdeltdoc` package (no API key). The DOC API timeline modes cover roughly the last 3 months
and allow one request every 5 seconds per IP (HTTP 429 otherwise).
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from connectors import gdelt_gkg
from connectors._db import connect, last_date, upsert

# currency -> exact phrase searched (gdeltdoc wraps a str keyword in double quotes)
QUERIES = {"USD": "US dollar", "INR": "Indian rupee", "NGN": "Nigerian naira"}
BACKFILL_TIMESPAN = "3months"
REQUEST_GAP_S = 6.0
RETRIES = 4
GKG_BACKFILL_DAYS = 3  # raw GKG files are ~240 MB/day, so the fallback backfills only a few days
STATUS = None
_last_call = 0.0


def _client():
    from gdeltdoc import GdeltDoc
    return GdeltDoc()


def _filters(keyword: str, since: date | None, today: date):
    from gdeltdoc import Filters
    if since is None:
        return Filters(keyword=keyword, timespan=BACKFILL_TIMESPAN)
    start = min(since, today - timedelta(days=1))
    return Filters(keyword=keyword, start_date=start.isoformat(), end_date=today.isoformat())


def _timeline(gd, mode: str, filters) -> pd.DataFrame:
    global _last_call
    from gdeltdoc.errors import RateLimitError
    for attempt in range(RETRIES):
        wait = REQUEST_GAP_S - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()
        try:
            return gd.timeline_search(mode, filters)
        except RateLimitError:
            if attempt == RETRIES - 1:
                raise
            time.sleep(REQUEST_GAP_S * (attempt + 2))
    return pd.DataFrame()


def _series(df: pd.DataFrame) -> pd.Series:
    """First value column of a gdeltdoc timeline frame (skips datetime and the 'All Articles' norm)."""
    if df.empty:
        return pd.Series(dtype=float)
    col = next(c for c in df.columns if c not in ("datetime", "All Articles"))
    return pd.Series(pd.to_numeric(df[col], errors="coerce").values, index=pd.to_datetime(df["datetime"]))


def to_daily(vol: pd.DataFrame, tone: pd.DataFrame) -> pd.DataFrame:
    """Aggregate (possibly sub-daily) timelines to UTC days: volume summed, tone volume-weighted."""
    v, t = _series(vol), _series(tone)
    if v.empty:
        return pd.DataFrame(columns=["date", "volume", "tone"])
    df = pd.DataFrame({"volume": v}).join(pd.DataFrame({"tone": t}), how="left")
    df["day"] = df.index.tz_localize(None).normalize() if df.index.tz is not None else df.index.normalize()
    df["w"] = df["tone"] * df["volume"]
    g = df.groupby("day").agg(volume=("volume", "sum"), w=("w", "sum"), tone_mean=("tone", "mean"))
    g["tone"] = (g["w"] / g["volume"]).where(g["volume"] > 0, g["tone_mean"])
    out = g.reset_index().rename(columns={"day": "date"})
    out["date"] = out["date"].dt.date
    return out[["date", "volume", "tone"]]


def fetch(since=None, con=None, today: date | None = None) -> int:
    global STATUS
    con = con or connect()
    today = today or datetime.now(timezone.utc).date()
    since = pd.Timestamp(since).date() if since is not None else None
    from gdeltdoc.errors import RateLimitError
    try:
        df = _fetch_doc(since, today)
        STATUS = "ok"
    except RateLimitError:
        if since is None:
            since = last_date(con, "gdelt_daily")
            since = pd.Timestamp(since).date() if since is not None and not pd.isna(since) else None
        df = gdelt_gkg.fetch_days(since, today, GKG_BACKFILL_DAYS)
        STATUS = "ok (GKG raw-file fallback: DOC API returned 429)"
    if df.empty:
        return 0
    return upsert(con, "gdelt_daily", df, ["date", "currency"])


def _fetch_doc(since, today) -> pd.DataFrame:
    gd = _client()
    frames = []
    for cur, kw in QUERIES.items():
        f = _filters(kw, since, today)
        d = to_daily(_timeline(gd, "timelinevolraw", f), _timeline(gd, "timelinetone", f))
        d = d[d["date"] < today]  # drop the incomplete current UTC day
        frames.append(d.assign(currency=cur, query=f'"{kw}"'))
    return pd.concat(frames, ignore_index=True)[["date", "currency", "query", "volume", "tone"]]


def last_data_date(con):
    return last_date(con, "gdelt_daily")
