"""Caldara-Iacoviello Geopolitical Risk (GPR) index: daily global + monthly country indexes.

Source: https://www.matteoiacoviello.com/gpr.htm (daily file updated every Monday,
monthly file at the beginning of each month). Requires `xlrd` to read the .xls files.
"""
from __future__ import annotations

import io

import pandas as pd
import requests

from connectors._db import connect, last_date, upsert

PAGE_URL = "https://www.matteoiacoviello.com/gpr.htm"
DAILY_URL = "https://www.matteoiacoviello.com/gpr_files/data_gpr_daily_recent.xls"
MONTHLY_URL = "https://www.matteoiacoviello.com/gpr_files/data_gpr_export.xls"
DAILY_SERIES = ["GPRD", "GPRD_ACT", "GPRD_THREAT"]
# ISO3 country code -> column in the monthly file (recent country-specific index, 1985-).
COUNTRIES = {"IND": "GPRC_IND", "NGA": "GPRC_NGA", "GBR": "GPRC_GBR", "USA": "GPRC_USA"}
HEADERS = {"User-Agent": "Mozilla/5.0 (fx-timing-monitor)"}
STATUS = None


def _download(url: str) -> pd.DataFrame:
    r = requests.get(url, headers=HEADERS, timeout=120)
    r.raise_for_status()
    return pd.read_excel(io.BytesIO(r.content), engine="xlrd")


def parse_daily(raw: pd.DataFrame) -> pd.DataFrame:
    raw = raw.dropna(subset=["DAY"])
    dates = pd.to_datetime(raw["DAY"].astype("int64").astype(str), format="%Y%m%d").dt.date
    cols = [c for c in DAILY_SERIES if c in raw.columns]
    df = raw[cols].assign(date=dates).melt(id_vars="date", var_name="series", value_name="value")
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df.dropna(subset=["value"])[["date", "series", "value"]].reset_index(drop=True)


def parse_monthly(raw: pd.DataFrame) -> pd.DataFrame:
    raw = raw.dropna(subset=["month"])
    dates = pd.to_datetime(raw["month"]).dt.date
    cols = {v: k for k, v in COUNTRIES.items() if v in raw.columns}
    df = raw[list(cols)].rename(columns=cols).assign(date=dates)
    df = df.melt(id_vars="date", var_name="country", value_name="value")
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df.dropna(subset=["value"])[["date", "country", "value"]].reset_index(drop=True)


def fetch(since=None, con=None) -> int:
    global STATUS
    con = con or connect()
    daily = parse_daily(_download(DAILY_URL))
    monthly = parse_monthly(_download(MONTHLY_URL))
    if since is not None:
        since = pd.Timestamp(since).date()
        daily = daily[daily["date"] >= since]
        monthly = monthly[monthly["date"] >= since.replace(day=1)]
    missing = [k for k, v in COUNTRIES.items() if k not in set(monthly["country"])]
    STATUS = "ok" if not missing else f"ok (no country index for {','.join(missing)})"
    n = upsert(con, "gpr_daily", daily, ["date", "series"])
    return n + upsert(con, "gpr_country_monthly", monthly, ["date", "country"])


def last_data_date(con):
    return last_date(con, "gpr_daily")
