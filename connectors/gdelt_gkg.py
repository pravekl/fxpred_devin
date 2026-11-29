"""GDELT 2.0 GKG raw-file fallback for the GDELT news pulse (live context only, not a model feature).

The DOC API rate-limits shared cloud IPs (HTTP 429 from Devin VMs and GitHub runners). The raw 15-minute
GKG 2.1 files on data.gdeltproject.org have no API limit. An article counts for a currency when its V1Themes
carry that currency's ECON_WORLDCURRENCIES_* theme, or a generic currency/exchange-rate theme plus a location in the issuing
country (FIPS code). Tone is the V1.5 average tone (first field), volume-weighted per UTC day.
"""
from __future__ import annotations

import csv
import io
import zipfile
from datetime import date, timedelta

import pandas as pd
import requests

BASE = "https://data.gdeltproject.org/gdeltv2/{stamp}.gkg.csv.zip"
THEMES = "ECON_WORLDCURRENCIES_"
FX_THEME = "ECON_CURRENCY_EXCHANGE_RATE"  # counted as generic "EXCHANGE_RATE"
RULES = {
    "USD": {"themes": {"US_DOLLAR", "US_DOLLARS", "UNITED_STATES_DOLLAR", "UNITED_STATES_DOLLARS"},
            "generic": {"DOLLAR", "DOLLARS"}, "fips": "US"},
    "INR": {"themes": {"INDIAN_RUPEE", "INDIAN_RUPEES"},
            "generic": {"RUPEE", "RUPEES", "THE_RUPEE"}, "fips": "IN"},
    "NGN": {"themes": {"NIGERIAN_NAIRA", "NAIRA", "THE_NAIRA"},
            "generic": {"EXCHANGE_RATE", "DOLLAR", "DOLLARS", "US_DOLLAR"}, "fips": "NI"},
}
COL_THEMES, COL_LOCATIONS, COL_TONE = 7, 9, 15
csv.field_size_limit(10**9)


def query_label(cur: str) -> str:
    r = RULES[cur]
    g = f" or generic {sorted(r['generic'])} + location {r['fips']}" if r["generic"] else ""
    return f"gkg themes {sorted(r['themes'])}{g}"


def classify(themes: str, locations: str) -> list[str]:
    tags = themes.split(";")
    cur_themes = {t[len(THEMES):] for t in tags if t.startswith(THEMES)}
    if FX_THEME in tags:
        cur_themes.add("EXCHANGE_RATE")
    if not cur_themes:
        return []
    fips = {loc.split("#")[2] for loc in locations.split(";") if loc.count("#") >= 2}
    return [c for c, r in RULES.items()
            if cur_themes & r["themes"] or (cur_themes & r["generic"] and r["fips"] in fips)]


def parse_file(text_stream) -> list[tuple[str, float]]:
    out = []
    for row in csv.reader(text_stream, delimiter="\t"):
        if len(row) <= COL_TONE:
            continue
        curs = classify(row[COL_THEMES], row[COL_LOCATIONS])
        if curs:
            try:
                tone = float(row[COL_TONE].split(",")[0])
            except ValueError:
                tone = float("nan")
            out += [(c, tone) for c in curs]
    return out


def _download(stamp: str, session: requests.Session) -> list[tuple[str, float]] | None:
    r = session.get(BASE.format(stamp=stamp), timeout=60)
    if r.status_code != 200:
        return None
    z = zipfile.ZipFile(io.BytesIO(r.content))
    return parse_file(io.TextIOWrapper(z.open(z.namelist()[0]), encoding="latin-1"))


def daily(day: date, session: requests.Session | None = None) -> pd.DataFrame:
    """Volume and mean tone per currency for one UTC day (96 files); currencies with no articles get volume 0."""
    session = session or requests.Session()
    hits, files = [], 0
    for q in range(96):
        stamp = f"{day:%Y%m%d}{q // 4:02d}{(q % 4) * 15:02d}00"
        got = _download(stamp, session)
        if got is not None:
            files += 1
            hits += got
    if files == 0:
        return pd.DataFrame(columns=["date", "currency", "query", "volume", "tone"])
    df = pd.DataFrame(hits, columns=["currency", "tone"])
    g = df.groupby("currency")["tone"].agg(volume="size", tone="mean").reindex(list(RULES))
    g["volume"] = g["volume"].fillna(0).astype(int)
    out = g.reset_index().assign(date=day)
    out["query"] = out["currency"].map(query_label)
    return out[["date", "currency", "query", "volume", "tone"]]


def fetch_days(since: date | None, today: date, backfill_days: int) -> pd.DataFrame:
    start = since + timedelta(days=1) if since is not None else today - timedelta(days=backfill_days)
    session = requests.Session()
    days = [start + timedelta(days=i) for i in range((today - start).days)]
    frames = [daily(d, session) for d in days]
    frames = [f for f in frames if not f.empty]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(
        columns=["date", "currency", "query", "volume", "tone"])
