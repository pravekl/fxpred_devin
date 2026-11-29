from pathlib import Path

import pandas as pd
import pytest

from connectors import _db, bis_policy_rates as bis

FIX = Path(__file__).resolve().parent.parent / "fixtures"


class _Resp:
    def __init__(self, text):
        self.text = text


@pytest.fixture
def con(tmp_path):
    return _db.connect(tmp_path / "w.duckdb")


@pytest.fixture
def cbn(tmp_path, monkeypatch):
    p = tmp_path / "cbn.csv"
    pd.DataFrame({"date": ["2015-11-24", "2026-09-22", "2026-11-24"], "rate": [11.0, 23.0, 23.0],
                  "source_url": ["https://cbn"] * 3}).to_csv(p, index=False)
    monkeypatch.setattr(bis, "CBN_CSV", p)
    return p


def _fake_bis(monkeypatch, calls):
    def fake_get(url, params):
        calls.append((url, params))
        return _Resp((FIX / "bis_policy_rates_sample.csv").read_text())

    monkeypatch.setattr(bis, "_get", fake_get)


def test_fetch_bis_and_manual_ng(con, cbn, monkeypatch):
    calls = []
    _fake_bis(monkeypatch, calls)
    n = bis.fetch(con=con)
    assert calls[0][0].endswith("/WS_CBPOL/D.US+GB+IN/all")
    assert calls[0][1]["startPeriod"] == "2015-01-01"
    df = con.execute("SELECT * FROM policy_rates ORDER BY country, date").df()
    assert n == len(df) == 5 + 3  # BIS NaN row dropped; all 3 NG rows are >= 2015-01-01
    assert set(df["country"]) == {"US", "GB", "IN", "NG"}
    assert set(df.loc[df.country == "NG", "source"]) == {"manual_cbn"}
    assert set(df.loc[df.country != "NG", "source"]) == {"bis"}
    assert df.loc[(df.country == "US"), "rate"].iloc[-1] == 3.875
    assert str(bis.last_data_date(con)) == "2026-11-24"
    assert bis.STATUS == "ok (NG from manual_cbn)"


def test_incremental_keeps_rate_in_effect_for_ng(con, cbn, monkeypatch):
    calls = []
    _fake_bis(monkeypatch, calls)
    bis.fetch(since="2026-11-01", con=con)
    assert calls[0][1]["startPeriod"] == "2026-11-01"
    ng = con.execute("SELECT date FROM policy_rates WHERE country='NG' ORDER BY date").fetchall()
    assert [str(d[0]) for d in ng] == ["2026-09-22", "2026-11-24"]


def test_cbn_rows_need_source_url(tmp_path):
    p = tmp_path / "bad.csv"
    pd.DataFrame({"date": ["2026-11-24"], "rate": [23.0], "source_url": [None]}).to_csv(p, index=False)
    with pytest.raises(ValueError):
        bis.load_cbn(p)


def test_real_cbn_csv_is_sourced():
    df = pd.read_csv(bis.CBN_CSV)
    assert list(df.columns) == ["date", "rate", "source_url"]
    assert df["source_url"].str.startswith("https://www.cbn.gov.ng/").all()
    assert pd.to_datetime(df["date"]).is_monotonic_increasing
