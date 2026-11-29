import json
from datetime import date
from pathlib import Path

import pytest

from connectors import _db, gdelt_doc

FIX = Path(__file__).resolve().parent.parent / "fixtures"
TL = json.loads((FIX / "gdelt_doc_timeline.json").read_text())


@pytest.fixture
def fake_api(monkeypatch):
    from gdeltdoc import GdeltDoc
    seen = []

    def fake_query(self, mode, query_string):
        seen.append((mode, query_string))
        return TL["volraw" if mode == "timelinevolraw" else "tone"]

    monkeypatch.setattr(GdeltDoc, "_query", fake_query)
    monkeypatch.setattr(gdelt_doc.time, "sleep", lambda s: None)
    return seen


def test_fetch_daily_aggregation(tmp_path, fake_api):
    con = _db.connect(tmp_path / "w.duckdb")
    assert gdelt_doc.fetch(con=con, today=date(2026, 11, 29)) == 2 * 3  # 29th is the partial day, dropped
    assert any("timespan=3months" in q for _, q in fake_api)
    assert any('"Indian rupee"' in q for _, q in fake_api)
    df = con.execute("SELECT * FROM gdelt_daily WHERE currency='INR' ORDER BY date").df()
    assert list(df["volume"]) == [40, 20]
    assert df["tone"].iloc[0] == pytest.approx((10 * -2.0 + 30 * 2.0) / 40)
    assert df["query"].iloc[0] == '"Indian rupee"'
    assert str(gdelt_doc.last_data_date(con)) == "2026-11-27"


def test_incremental_uses_date_range(tmp_path, fake_api):
    con = _db.connect(tmp_path / "w.duckdb")
    gdelt_doc.fetch(since="2026-11-27", con=con, today=date(2026, 11, 29))
    assert all("startdatetime=20261127" in q for _, q in fake_api)


def test_rate_limit_retries(monkeypatch):
    from gdeltdoc.errors import RateLimitError
    monkeypatch.setattr(gdelt_doc.time, "sleep", lambda s: None)
    n = {"c": 0}

    class GD:
        def timeline_search(self, mode, f):
            n["c"] += 1
            raise RateLimitError()

    with pytest.raises(RateLimitError):
        gdelt_doc._timeline(GD(), "timelinetone", None)
    assert n["c"] == gdelt_doc.RETRIES
