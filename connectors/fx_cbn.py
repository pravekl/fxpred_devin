"""CBN official exchange rates (https://www.cbn.gov.ng/rates/ExchRateByCurrency.html) into `fx_cbn`.

The page's data endpoint returns the whole history (NGN per 1 unit of foreign currency). We store
pairs as foreign currency per 1 NGN (NGNGBP = GBP per NGN = 1 / central rate) with the raw central rate.
Dates where CBN lists conflicting duplicate values are dropped, not guessed.
"""
from __future__ import annotations

import pandas as pd
import requests

from connectors._db import connect, upsert

API_URL = "https://www.cbn.gov.ng/api/GetAllExchangeRates"
TABLE = "fx_cbn"
KEYS = ["date", "pair"]
CURRENCIES = {"POUNDS STERLING": "NGNGBP", "US DOLLAR": "NGNUSD"}
TIMEOUT = 120
HEADERS = {"User-Agent": "Mozilla/5.0 (fxpred connector)"}


def parse(payload: list) -> pd.DataFrame:
    df = pd.DataFrame(payload)
    df = df[df["currency"].isin(CURRENCIES)].copy()
    df["pair"] = df["currency"].map(CURRENCIES)
    df["date"] = pd.to_datetime(df["ratedate"]).dt.date
    df["central_ngn"] = pd.to_numeric(df["centralrate"], errors="coerce")
    df = df[df["central_ngn"] > 0].drop_duplicates(["date", "pair", "central_ngn"])
    df = df[~df.duplicated(["date", "pair"], keep=False)]
    df["rate"] = 1.0 / df["central_ngn"]
    df["provider"] = "CBN"
    return df[["date", "pair", "rate", "central_ngn", "provider"]].sort_values(KEYS).reset_index(drop=True)


def fetch(since=None, con=None) -> int:
    con = con or connect()
    resp = requests.get(API_URL, headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    df = parse(resp.json())
    if since is not None:
        df = df[df["date"] >= pd.Timestamp(since).date()]
    con.execute(f"CREATE TABLE IF NOT EXISTS {TABLE} "
                "(date DATE, pair VARCHAR, rate DOUBLE, central_ngn DOUBLE, provider VARCHAR)")
    return upsert(con, TABLE, df, KEYS)


def last_data_date(con):
    try:
        return con.execute(f"SELECT max(date) FROM {TABLE}").fetchone()[0]
    except Exception:  # noqa: BLE001
        return None
