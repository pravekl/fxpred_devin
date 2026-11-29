import json
from pathlib import Path

import pytest

from connectors import _db, fred

FIX = Path(__file__).resolve().parent.parent / "fixtures"


class _Resp:
    def __init__(self, text):
        self.text = text

    def json(self):
        return json.loads(self.text)


@pytest.fixture
def con(tmp_path):
    return _db.connect(tmp_path / "w.duckdb")


def test_keyless_csv_backfill_drops_missing(con, monkeypatch):
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    calls = []

    def fake_get(url, params):
        calls.append((url, params))
        return _Resp((FIX / "fred_vixcls.csv").read_text().replace("VIXCLS", params["id"]))

    monkeypatch.setattr(fred, "_get", fake_get)
    n = fred.fetch(con=con)
    assert n == 3 * len(fred.SERIES)
    assert fred.STATUS == "ok (keyless csv)"
    assert all(u == fred.CSV_URL and p["cosd"] == "2015-01-01" for u, p in calls)
    rows = con.execute("SELECT date, value FROM fred_series WHERE series_id='VIXCLS' ORDER BY date").fetchall()
    assert [str(d) for d, _ in rows] == ["2026-11-20", "2026-11-23", "2026-11-26"]
    assert rows[-1][1] == 26.80
    assert str(fred.last_data_date(con)) == "2026-11-26"
    assert fred.fetch(since="2026-11-23", con=con) == 2 * len(fred.SERIES)
    assert con.execute("SELECT count(*) FROM fred_series").fetchall()[0][0] == 3 * len(fred.SERIES)


def test_api_path_when_key_set(con, monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "test-key")
    seen = []

    def fake_get(url, params):
        seen.append((url, params["series_id"], params["api_key"]))
        return _Resp((FIX / "fred_api_observations.json").read_text())

    monkeypatch.setattr(fred, "_get", fake_get)
    assert fred.fetch(con=con) == 2 * len(fred.SERIES)
    assert fred.STATUS == "ok"
    assert {s for _, s, _ in seen} == set(fred.SERIES)
    assert all(u == fred.API_URL and k == "test-key" for u, _, k in seen)


def test_last_data_date_missing_table(con):
    assert fred.last_data_date(con) is None
