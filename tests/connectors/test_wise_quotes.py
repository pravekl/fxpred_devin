import json
from pathlib import Path

import pytest

from connectors import _db, wise_quotes

FIX = Path(__file__).resolve().parent.parent / "fixtures"


def test_disabled_without_token(tmp_path, monkeypatch):
    monkeypatch.delenv("WISE_TOKEN", raising=False)
    con = _db.connect(tmp_path / "w.duckdb")
    assert wise_quotes.fetch(con=con) is None
    assert wise_quotes.STATUS == "disabled (no WISE_TOKEN)"
    assert wise_quotes.last_data_date(con) is None


class _Resp:
    def __init__(self, payload):
        self._p = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._p


def test_enabled_mocked(tmp_path, monkeypatch):
    doc = json.loads((FIX / "wise_quotes_quote.json").read_text())
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append((url, json, headers))
        return _Resp(dict(doc, sourceCurrency=json["sourceCurrency"], targetCurrency=json["targetCurrency"]))

    monkeypatch.setenv("WISE_TOKEN", "t0k")
    monkeypatch.setenv("WISE_PROFILE_ID", "101")
    monkeypatch.setattr(wise_quotes.requests, "post", fake_post)
    con = _db.connect(tmp_path / "w.duckdb")
    assert wise_quotes.fetch(con=con) == len(wise_quotes.PAIRS)
    assert wise_quotes.STATUS == "ok"
    assert calls[0][0] == "https://api.wise.com/2026Q4/profiles/101/quotes"
    assert calls[0][2]["Authorization"] == "Bearer t0k"
    row = con.execute("SELECT * FROM wise_quotes WHERE pair='GBPINR'").df().iloc[0]
    assert row["rate"] == pytest.approx(1.30445)
    assert row["fee"] == pytest.approx(100 - 129.24 / 1.30445)


def test_fee_total_preferred():
    q = {"sourceCurrency": "GBP", "targetCurrency": "INR", "sourceAmount": 1000, "rate": 2.0,
         "paymentOptions": [{"payIn": "BANK_TRANSFER", "payOut": "BANK_TRANSFER", "fee": {"total": 4.5},
                             "sourceAmount": 1000, "targetAmount": 1991}]}
    assert wise_quotes.parse_quote(q)["fee"] == 4.5


def test_missing_profile_disabled(monkeypatch):
    monkeypatch.setenv("WISE_TOKEN", "t0k")
    monkeypatch.delenv("WISE_PROFILE_ID", raising=False)
    assert wise_quotes.fetch() is None
    assert "WISE_PROFILE_ID" in wise_quotes.STATUS
