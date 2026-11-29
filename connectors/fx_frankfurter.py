"""Daily FX (GBP per 1 unit of foreign currency) from the Frankfurter v2 API into `fx_rates`.

Each pair is pinned to one named provider (no blending, no silent fallback):
  USDGBP, INRGBP -> ECB euro reference rates (TARGET business days)
  NGNGBP         -> CBN official exchange rate (Nigerian business days; ECB does not quote NGN)
"""
from __future__ import annotations

import datetime as dt
import time

import pandas as pd
import requests

from connectors._db import connect, upsert

API_URL = "https://api.frankfurter.dev/v2/rates"
TABLE = "fx_rates"
KEYS = ["date", "pair"]
PAIRS = {"USDGBP": ("USD", "ECB"), "INRGBP": ("INR", "ECB"), "NGNGBP": ("NGN", "CBN")}
QUOTE = "GBP"
BACKFILL_YEARS = 10
OVERLAP_DAYS = 7
TIMEOUT = 30
MAX_RETRIES = 5


def _today() -> dt.date:
    return dt.date.today()


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _retry_delay(resp, attempt: int) -> float:
    try:
        return min(float(resp.headers.get("Retry-After", "")), 60.0)
    except (TypeError, ValueError):
        return min(2.0 ** (attempt + 1), 60.0)


def _get(params: dict) -> list:
    for attempt in range(MAX_RETRIES + 1):
        resp = requests.get(API_URL, params=params, timeout=TIMEOUT)
        if resp.status_code != 429 and resp.status_code < 500:
            break
        if attempt < MAX_RETRIES:
            _sleep(_retry_delay(resp, attempt))
    resp.raise_for_status()
    return resp.json()


def _year_chunks(start: dt.date, end: dt.date):
    while start <= end:
        stop = min((pd.Timestamp(start) + pd.DateOffset(years=1)).date() - dt.timedelta(days=1), end)
        yield start, stop
        start = stop + dt.timedelta(days=1)


def fetch_pair(pair: str, start: dt.date, end: dt.date) -> pd.DataFrame:
    base, provider = PAIRS[pair]
    rows = []
    for a, b in _year_chunks(start, end):
        payload = _get({"base": base, "quotes": QUOTE, "from": a.isoformat(), "to": b.isoformat(),
                        "providers": provider.lower()})
        rows += [(r["date"], float(r["rate"])) for r in payload
                 if r.get("base") == base and r.get("quote") == QUOTE and r.get("rate") is not None]
    df = pd.DataFrame(rows, columns=["date", "rate"])
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df = df.drop_duplicates("date", keep="last").sort_values("date")
    df.insert(1, "pair", pair)
    df["provider"] = provider
    return df[["date", "pair", "rate", "provider"]].reset_index(drop=True)


def _pair_last_date(con, pair: str):
    try:
        return con.execute(f"SELECT max(date) FROM {TABLE} WHERE pair = ?", [pair]).fetchone()[0]
    except Exception:  # noqa: BLE001 - table may not exist yet
        return None


def fetch(since=None, con=None, pairs=None) -> int:
    """Upsert rates. `since` given -> fetch from that date; else resume per pair from the last stored
    date (minus an overlap for revisions), or a full BACKFILL_YEARS backfill if the pair is empty."""
    con = con or connect()
    end = _today()
    full_start = (pd.Timestamp(end) - pd.DateOffset(years=BACKFILL_YEARS)).date() + dt.timedelta(days=1)
    total = 0
    for pair in pairs or PAIRS:
        if since is not None:
            start = pd.Timestamp(since).date()
        else:
            last = _pair_last_date(con, pair)
            start = (pd.Timestamp(last).date() - dt.timedelta(days=OVERLAP_DAYS)) if last else full_start
        df = fetch_pair(pair, start, end)
        if not df.empty:
            con.execute(f"CREATE TABLE IF NOT EXISTS {TABLE} "
                        "(date DATE, pair VARCHAR, rate DOUBLE, provider VARCHAR)")
            total += upsert(con, TABLE, df, KEYS)
    return total


def last_data_date(con):
    try:
        return con.execute(f"SELECT max(date) FROM {TABLE}").fetchone()[0]
    except Exception:  # noqa: BLE001
        return None
