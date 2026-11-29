"""Central bank policy rates: BIS WS_CBPOL (US, GB, IN) + manual CBN MPR for Nigeria."""
from __future__ import annotations

import io

import pandas as pd
import requests

from connectors._db import ROOT, connect, upsert

BIS_URL = "https://stats.bis.org/api/v1/data/WS_CBPOL/D.{areas}/all"
BIS_AREAS = ["US", "GB", "IN"]  # Nigeria is not in WS_CBPOL (verified: query for NG returns an SDMX error)
START = "2015-01-01"
CBN_CSV = ROOT / "data" / "manual" / "cbn_mpr.csv"
TABLE = "policy_rates"
COLUMNS = ["date", "country", "rate", "source"]
STATUS = None


def _get(url: str, params: dict) -> requests.Response:
    r = requests.get(url, params=params, timeout=120)
    r.raise_for_status()
    return r


def fetch_bis(start: str = START) -> pd.DataFrame:
    url = BIS_URL.format(areas="+".join(BIS_AREAS))
    raw = pd.read_csv(io.StringIO(_get(url, {"startPeriod": start, "format": "csv"}).text))
    df = pd.DataFrame({
        "date": pd.to_datetime(raw["TIME_PERIOD"]).dt.date,
        "country": raw["REF_AREA"].astype(str),
        "rate": pd.to_numeric(raw["OBS_VALUE"], errors="coerce"),
        "source": "bis",
    }).dropna(subset=["rate"])
    return df[COLUMNS]


def load_cbn(path=None, start: str = START) -> pd.DataFrame:
    raw = pd.read_csv(path or CBN_CSV)
    if raw["source_url"].isna().any() or (raw["source_url"].astype(str).str.strip() == "").any():
        raise ValueError("every CBN MPR row needs a source_url")
    df = pd.DataFrame({
        "date": pd.to_datetime(raw["date"]).dt.date,
        "country": "NG",
        "rate": raw["rate"].astype("float64"),
        "source": "manual_cbn",
    })
    return df[df["date"] >= pd.Timestamp(start).date()][COLUMNS]


def fetch(since=None, con=None) -> int:
    global STATUS
    con = con or connect()
    start = str(since) if since else START
    rows = upsert(con, TABLE, fetch_bis(start), ["date", "country"])
    # Keep the last decision before `since` so NG always has the rate in effect.
    ng = load_cbn(start=START)
    if since:
        before = ng[ng["date"] < pd.Timestamp(start).date()].tail(1)
        ng = pd.concat([before, ng[ng["date"] >= pd.Timestamp(start).date()]])
    rows += upsert(con, TABLE, ng, ["date", "country"])
    STATUS = "ok (NG from manual_cbn)"
    return rows


def last_data_date(con):
    # fetchall (not _db.last_date's fetchone) so no pending result blocks later con.register calls.
    try:
        return con.execute(f"SELECT max(date) FROM {TABLE} WHERE source = 'bis'").fetchall()[0][0]
    except Exception:  # noqa: BLE001 - table missing
        return None
