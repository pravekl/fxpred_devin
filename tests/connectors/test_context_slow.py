import json
from pathlib import Path

import pandas as pd

from connectors import _db, context_slow

FIX = Path(__file__).resolve().parent.parent / "fixtures"


class _Resp:
    def __init__(self, text=None, payload=None):
        self.text, self._p = text, payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._p


def fake_get(url, params=None, headers=None, timeout=None):
    if "sdmx.oecd.org" in url:
        return _Resp(text=(FIX / "context_slow_oecd_cli.csv").read_text())
    name = "cpi" if "FP.CPI.TOTL.ZG" in url else "res"
    return _Resp(payload=json.loads((FIX / f"context_slow_wb_{name}.json").read_text()))


def test_load_crc_real_csv():
    df = context_slow.load_crc()
    crc = dict(zip(df["country"], df["value"]))
    assert crc["IND"] == 3 and crc["NGA"] == 6
    assert pd.isna(crc["GBR"]) and pd.isna(crc["USA"])
    assert df["source"].str.startswith("https://www.oecd.org/").all()


def test_fetch_all_sources(tmp_path, monkeypatch):
    monkeypatch.setattr(context_slow.requests, "get", fake_get)
    con = _db.connect(tmp_path / "w.duckdb")
    n = context_slow.fetch(con=con)
    assert context_slow.STATUS == "ok"
    df = con.execute("SELECT * FROM context_slow").df()
    assert n == len(df)
    cli = df[df.indicator == "oecd_cli"]
    assert set(cli.country) == {"USA", "GBR", "IND"} and len(cli) == 6
    v = cli[(cli.country == "IND") & (cli.date == pd.Timestamp("2026-10-01"))]["value"].iloc[0]
    assert v == 101.4458
    wb = df[df.indicator.str.startswith("wb_")]
    assert set(wb.country) == {"USA", "GBR", "IND", "NGA"}
    assert wb["value"].notna().all()  # null observations are skipped
    assert str(context_slow.last_data_date(con)) == "2026-10-01"


def test_partial_when_source_fails(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise ConnectionError("down")

    monkeypatch.setattr(context_slow.requests, "get", boom)
    con = _db.connect(tmp_path / "w.duckdb")
    assert context_slow.fetch(con=con) == 4  # CRC CSV still loads
    assert context_slow.STATUS.startswith("partial")
