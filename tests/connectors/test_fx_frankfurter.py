import datetime as dt
import json
from pathlib import Path

import pytest

from connectors import _db, fx_frankfurter as fx

FIX = Path(__file__).resolve().parent.parent / "fixtures"


class _Resp:
    def __init__(self, payload, status=200, headers=None):
        self._payload, self.status_code, self.headers = payload, status, headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def _fixture(base):
    name = {"USD": "fx_frankfurter_usd_ecb.json", "NGN": "fx_frankfurter_ngn_cbn.json"}[base]
    return json.loads((FIX / name).read_text())


@pytest.fixture
def calls(monkeypatch):
    log = []

    def fake_get(url, params, timeout):
        log.append(params)
        rows = [r for r in _fixture(params["base"]) if params["from"] <= r["date"] <= params["to"]]
        return _Resp(rows)

    monkeypatch.setattr(fx.requests, "get", fake_get)
    monkeypatch.setattr(fx, "_today", lambda: dt.date(2026, 11, 29))
    monkeypatch.setattr(fx, "_sleep", lambda s: None)
    return log


def test_backfill_one_request_per_year_and_provider_per_row(tmp_path, calls):
    con = _db.connect(tmp_path / "w.duckdb")
    n = fx.fetch(con=con, pairs=["USDGBP", "NGNGBP"])
    assert n == 12
    assert len(calls) == 2 * fx.BACKFILL_YEARS
    assert {c["providers"] for c in calls if c["base"] == "NGN"} == {"cbn"}
    assert {c["providers"] for c in calls if c["base"] == "USD"} == {"ecb"}
    assert all(c["quotes"] == "GBP" for c in calls)
    rows = con.execute("SELECT pair, provider, count(*) FROM fx_rates GROUP BY 1, 2 ORDER BY 1").fetchall()
    assert rows == [("NGNGBP", "CBN", 6), ("USDGBP", "ECB", 6)]
    rate = con.execute("SELECT rate FROM fx_rates WHERE pair='USDGBP' AND date='2026-11-27'").fetchone()[0]
    assert rate == pytest.approx(0.76211)
    assert str(fx.last_data_date(con)) == "2026-11-27"


def test_incremental_resumes_from_last_date_and_is_idempotent(tmp_path, calls):
    con = _db.connect(tmp_path / "w.duckdb")
    fx.fetch(con=con, pairs=["USDGBP"])
    calls.clear()
    assert fx.fetch(con=con, pairs=["USDGBP"]) == 6
    assert calls == [{"base": "USD", "quotes": "GBP", "from": "2026-11-20", "to": "2026-11-29", "providers": "ecb"}]
    assert con.execute("SELECT count(*) FROM fx_rates").fetchone()[0] == 6


def test_explicit_since(tmp_path, calls):
    con = _db.connect(tmp_path / "w.duckdb")
    assert fx.fetch(since="2026-11-25", con=con, pairs=["NGNGBP"]) == 3
    assert calls[0]["from"] == "2026-11-25"


def test_retries_on_429(monkeypatch):
    seq = [_Resp([], 429, {"Retry-After": "1"}), _Resp([], 429), _Resp(_fixture("USD"))]
    monkeypatch.setattr(fx.requests, "get", lambda *a, **k: seq.pop(0))
    slept = []
    monkeypatch.setattr(fx, "_sleep", slept.append)
    df = fx.fetch_pair("USDGBP", dt.date(2026, 11, 20), dt.date(2026, 11, 27))
    assert len(df) == 6 and slept == [1.0, 4.0]


def test_persistent_429_raises(monkeypatch):
    monkeypatch.setattr(fx.requests, "get", lambda *a, **k: _Resp([], 429))
    monkeypatch.setattr(fx, "_sleep", lambda s: None)
    with pytest.raises(RuntimeError):
        fx.fetch_pair("USDGBP", dt.date(2026, 11, 20), dt.date(2026, 11, 27))
