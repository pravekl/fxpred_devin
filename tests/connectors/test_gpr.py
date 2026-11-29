from pathlib import Path

import pandas as pd

from connectors import _db, gpr

FIX = Path(__file__).resolve().parent.parent / "fixtures"


def _fake_download(url):
    return pd.read_csv(FIX / ("gpr_daily.csv" if url == gpr.DAILY_URL else "gpr_monthly.csv"))


def test_fetch_backfill_and_incremental(tmp_path, monkeypatch):
    monkeypatch.setattr(gpr, "_download", _fake_download)
    con = _db.connect(tmp_path / "w.duckdb")
    assert gpr.fetch(con=con) == 10 * 3 + 4 * 3
    assert "NGA" in gpr.STATUS  # no Nigeria index in the source file
    d = con.execute("SELECT * FROM gpr_daily WHERE series='GPRD' ORDER BY date").df()
    assert str(d["date"].iloc[-1].date()) == "2026-11-23"
    assert abs(d["value"].iloc[-1] - 150.14471435546875) < 1e-9
    m = con.execute("SELECT DISTINCT country FROM gpr_country_monthly ORDER BY 1").df()
    assert list(m["country"]) == ["GBR", "IND", "USA"]
    assert gpr.fetch(since="2026-11-22", con=con) == 2 * 3  # no monthly obs from 2026-11 yet
    assert con.execute("SELECT count(*) FROM gpr_daily").fetchone()[0] == 30
    assert str(gpr.last_data_date(con)) == "2026-11-23"
