"""Daily FX history from the Frankfurter public API (v2, ECB reference rates)."""
from __future__ import annotations

import datetime as dt
import time

import pandas as pd
import requests

API_BASE = "https://api.frankfurter.dev/v2"
PROVIDER = "ecb"
TIMEOUT = 20
MAX_RETRIES = 3


class FXDataError(RuntimeError):
    """Raised when FX data cannot be fetched or the pair is unsupported."""


def _today() -> dt.date:
    return dt.date.today()


def _retry_delay(resp, attempt: int) -> float:
    try:
        return min(float(resp.headers.get("Retry-After", "")), 10.0)
    except ValueError:
        return 2.0 ** attempt


def _get(path: str, params: dict | None = None):
    for attempt in range(MAX_RETRIES + 1):
        try:
            resp = requests.get(f"{API_BASE}{path}", params=params, timeout=TIMEOUT)
        except requests.RequestException as exc:
            raise FXDataError(f"Could not reach the Frankfurter API: {exc}") from exc
        if resp.status_code != 429:
            break
        if attempt < MAX_RETRIES:
            time.sleep(_retry_delay(resp, attempt))
    if resp.status_code == 429:
        raise FXDataError("The FX data provider is rate-limiting requests. Please try again in a minute.")
    if resp.status_code in (404, 422):
        try:
            msg = resp.json().get("message", resp.text)
        except ValueError:
            msg = resp.text
        raise FXDataError(f"Unsupported currency or request: {msg}")
    if resp.status_code != 200:
        raise FXDataError(f"Frankfurter API returned HTTP {resp.status_code}")
    return resp.json()


def _parse_rates(payload, quote: str) -> pd.Series:
    rows = [(r["date"], float(r["rate"])) for r in payload if r.get("quote") == quote]
    if not rows:
        return pd.Series(dtype=float)
    dates, rates = zip(*rows)
    return pd.Series(rates, index=pd.DatetimeIndex(pd.to_datetime(dates)), dtype=float)


def _fetch_range(base: str, quote: str, start: dt.date, end: dt.date) -> pd.Series:
    params = {
        "base": base,
        "quotes": quote,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "providers": PROVIDER,
    }
    return _parse_rates(_get("/rates", params), quote)


def fetch_history(base: str = "GBP", quote: str = "INR", years: int = 10) -> pd.Series:
    """Daily end-of-day rates (1 base = x quote) for the last `years` years, one request per year."""
    base, quote = base.upper(), quote.upper()
    if base == quote:
        raise FXDataError("Base and quote currencies must differ.")
    if years < 1:
        raise ValueError("years must be >= 1")

    end = _today()
    start = (pd.Timestamp(end) - pd.DateOffset(years=years)).date() + dt.timedelta(days=1)

    chunks = []
    chunk_start = start
    while chunk_start <= end:
        chunk_end = min((pd.Timestamp(chunk_start) + pd.DateOffset(years=1)).date() - dt.timedelta(days=1), end)
        chunks.append(_fetch_range(base, quote, chunk_start, chunk_end))
        chunk_start = chunk_end + dt.timedelta(days=1)

    chunks = [c for c in chunks if not c.empty]
    if not chunks:
        raise FXDataError(f"Unsupported currency pair {base}/{quote}: no data returned.")
    s = pd.concat(chunks)
    s = s[~s.index.duplicated(keep="last")].sort_index()
    s.index.name = "date"
    s.name = f"{base}/{quote}"
    return s


def list_currencies() -> list[str]:
    """ISO codes from the API's currencies endpoint that the ECB provider still publishes."""
    payload = _get("/currencies", {"providers": PROVIDER})
    cutoff = (_today() - dt.timedelta(days=30)).isoformat()
    return sorted(
        c["iso_code"]
        for c in payload
        if c.get("type", "currency") == "currency" and (c.get("end_date") or "9999") >= cutoff
    )
