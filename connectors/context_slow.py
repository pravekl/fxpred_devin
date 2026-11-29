"""Slow-moving country context (context panel only, not model features).

- OECD Country Risk Classification (data/manual/oecd_crc.csv, from the OECD "Prevailing CRC" PDF)
- OECD Composite Leading Indicator, monthly (SDMX dataflow OECD.SDD.STES,DSD_STES@DF_CLI)
- World Bank WDI annual: FI.RES.TOTL.MO (reserves, months of imports), FP.CPI.TOTL.ZG (CPI inflation %)
Monthly/annual observations are stored on the first day of the period.
"""
from __future__ import annotations

import io

import pandas as pd
import requests

from connectors._db import ROOT, connect, last_date, upsert

CRC_CSV = ROOT / "data" / "manual" / "oecd_crc.csv"
OECD_CLI_URL = "https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_CLI,/{areas}.M.LI...AA...H"
OECD_CLI_AREAS = ["USA", "GBR", "IND"]
WB_URL = "https://api.worldbank.org/v2/country/{countries}/indicator/{indicator}"
WB_COUNTRIES = ["US", "GB", "IN", "NG"]
WB_INDICATORS = {"FI.RES.TOTL.MO": "wb_reserves_months_imports", "FP.CPI.TOTL.ZG": "wb_cpi_inflation_pct"}
COLUMNS = ["date", "country", "indicator", "value", "source"]
KEYS = ["date", "country", "indicator"]
STATUS = None


def load_crc(path=CRC_CSV) -> pd.DataFrame:
    raw = pd.read_csv(path)
    df = pd.DataFrame({
        "date": pd.to_datetime(raw["effective_date"]).dt.date,
        "country": raw["country"],
        "indicator": "oecd_crc",
        "value": pd.to_numeric(raw["classification"], errors="coerce"),  # 'not classified' -> NULL
        "source": raw["source_url"],
    })
    return df[COLUMNS]


def parse_oecd_cli(csv_text: str, url: str) -> pd.DataFrame:
    raw = pd.read_csv(io.StringIO(csv_text))
    df = pd.DataFrame({
        "date": pd.to_datetime(raw["TIME_PERIOD"], format="%Y-%m").dt.date,
        "country": raw["REF_AREA"],
        "indicator": "oecd_cli",
        "value": pd.to_numeric(raw["OBS_VALUE"], errors="coerce"),
        "source": url,
    })
    return df.dropna(subset=["value"]).sort_values(["country", "date"])[COLUMNS]


def fetch_oecd_cli(since=None) -> pd.DataFrame:
    url = OECD_CLI_URL.format(areas="+".join(OECD_CLI_AREAS))
    params = {"startPeriod": pd.Timestamp(since).strftime("%Y-%m")} if since is not None else {}
    r = requests.get(url, params=params, headers={"Accept": "application/vnd.sdmx.data+csv; charset=utf-8"},
                     timeout=120)
    r.raise_for_status()
    return parse_oecd_cli(r.text, url)


def parse_wb(payload: list, url: str) -> pd.DataFrame:
    rows = [
        {"date": pd.Timestamp(f"{o['date']}-01-01").date(), "country": o["countryiso3code"],
         "indicator": WB_INDICATORS[o["indicator"]["id"]], "value": float(o["value"]), "source": url}
        for o in (payload[1] if len(payload) > 1 and payload[1] else []) if o.get("value") is not None
    ]
    return pd.DataFrame(rows, columns=COLUMNS)


def fetch_wb(since=None) -> pd.DataFrame:
    frames = []
    for ind in WB_INDICATORS:
        url = WB_URL.format(countries=";".join(WB_COUNTRIES), indicator=ind)
        params = {"format": "json", "per_page": 20000}
        if since is not None:
            params["date"] = f"{pd.Timestamp(since).year}:{pd.Timestamp.today().year}"
        r = requests.get(url, params=params, timeout=120)
        r.raise_for_status()
        frames.append(parse_wb(r.json(), url))
    return pd.concat(frames, ignore_index=True)


def fetch(since=None, con=None) -> int:
    global STATUS
    con = con or connect()
    parts, errors = [load_crc()], []
    for name, fn in (("oecd_cli", fetch_oecd_cli), ("worldbank", fetch_wb)):
        try:
            parts.append(fn(since))
        except Exception as exc:  # noqa: BLE001 - one source failing must not drop the others
            errors.append(f"{name}: {type(exc).__name__}")
    df = pd.concat(parts, ignore_index=True)[COLUMNS]
    STATUS = "ok" if not errors else "partial (" + "; ".join(errors) + ")"
    return upsert(con, "context_slow", df, KEYS)


def last_data_date(con):
    return last_date(con, "context_slow", where="indicator = 'oecd_cli'")
