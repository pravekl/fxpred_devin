import json
from pathlib import Path

import pytest

from connectors import _db, fx_cbn

FIX = Path(__file__).resolve().parent.parent / "fixtures" / "fx_cbn_rates.json"


class _Resp:
    status_code = 200

    def json(self):
        return json.loads(FIX.read_text())

    def raise_for_status(self):
        pass


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setattr(fx_cbn.requests, "get", lambda *a, **k: _Resp())


def test_fetch_derives_gbp_per_ngn_and_drops_conflicts(tmp_path):
    con = _db.connect(tmp_path / "w.duckdb")
    n = fx_cbn.fetch(con=con)
    rows = con.execute("SELECT CAST(date AS VARCHAR), pair, rate, central_ngn, provider FROM fx_cbn ORDER BY 2, 1").fetchall()
    gbp = [r for r in rows if r[1] == "NGNGBP"]
    assert [r[0] for r in gbp] == ["2023-06-14", "2026-11-25", "2026-11-27"]  # 2026-11-26 conflicting duplicate dropped
    assert gbp[-1][3] == pytest.approx(1792.7587)
    assert gbp[-1][2] == pytest.approx(1 / 1792.7587)
    assert {r[4] for r in rows} == {"CBN"}
    assert n == len(rows) == 6
    assert str(fx_cbn.last_data_date(con)) == "2026-11-27"


def test_since_filters(tmp_path):
    con = _db.connect(tmp_path / "w.duckdb")
    assert fx_cbn.fetch(since="2026-11-27", con=con) == 2
