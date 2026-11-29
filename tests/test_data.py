import datetime as dt
import json
from pathlib import Path

import pandas as pd
import pytest

from fx import data

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "gbp_inr_sample.json").read_text())


class FakeResponse:
    def __init__(self, payload, status=200, headers=None):
        self._payload = payload
        self.status_code = status
        self.headers = headers or {}
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


@pytest.fixture
def mock_api(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append((url, dict(params or {})))
        if url.endswith("/rates"):
            if params["quotes"] not in {"INR"}:
                return FakeResponse({"status": 422, "message": f"invalid currency: {params['quotes']}"}, 422)
            rows = [r for r in FIXTURE if params["from"] <= r["date"] <= params["to"]]
            # overlap one boundary row to exercise de-duplication
            rows += [r for r in FIXTURE if r["date"] == params["to"]]
            return FakeResponse(rows)
        if url.endswith("/currencies"):
            return FakeResponse([
                {"iso_code": "INR", "type": "currency", "end_date": "2026-11-27"},
                {"iso_code": "EUR", "type": "currency", "end_date": "2026-11-27"},
                {"iso_code": "CYP", "type": "currency", "end_date": "2007-12-31"},
                {"iso_code": "BTC", "type": "crypto", "end_date": "2026-11-27"},
            ])
        raise AssertionError(url)

    monkeypatch.setattr(data.requests, "get", fake_get)
    monkeypatch.setattr(data, "_today", lambda: dt.date(2026, 11, 28))
    return calls


def test_parse_rates_returns_float_series():
    s = data._parse_rates(FIXTURE[:5], "INR")
    assert isinstance(s.index, pd.DatetimeIndex)
    assert s.dtype == float
    assert len(s) == 5


def test_fetch_history_merges_yearly_chunks(mock_api):
    s = data.fetch_history("GBP", "INR", years=2)
    rate_calls = [p for u, p in mock_api if u.endswith("/rates")]
    assert len(rate_calls) == 2
    assert rate_calls[0]["to"] < rate_calls[1]["from"]
    assert all(p["providers"] == "ecb" for p in rate_calls)
    assert s.index.is_monotonic_increasing
    assert not s.index.has_duplicates
    assert len(s) == len(FIXTURE)
    assert s.iloc[-1] == pytest.approx(FIXTURE[-1]["rate"])


def test_fetch_history_unsupported_pair(mock_api):
    with pytest.raises(data.FXDataError, match="Unsupported"):
        data.fetch_history("GBP", "XYZ", years=1)


def test_fetch_history_same_currency():
    with pytest.raises(data.FXDataError):
        data.fetch_history("GBP", "GBP")


def test_network_error_is_wrapped(monkeypatch):
    def boom(*a, **k):
        raise data.requests.ConnectionError("down")

    monkeypatch.setattr(data.requests, "get", boom)
    with pytest.raises(data.FXDataError, match="Could not reach"):
        data.fetch_history("GBP", "INR", years=1)


def test_list_currencies_filters_legacy_and_crypto(mock_api):
    assert data.list_currencies() == ["EUR", "INR"]


def test_rate_limit_is_retried(monkeypatch):
    responses = [FakeResponse({}, 429, {"Retry-After": "0"}), FakeResponse(FIXTURE[:3])]
    monkeypatch.setattr(data.requests, "get", lambda *a, **k: responses.pop(0))
    assert len(data._fetch_range("GBP", "INR", dt.date(2025, 9, 1), dt.date(2025, 9, 30))) == 3


def test_persistent_rate_limit_raises_friendly_error(monkeypatch):
    monkeypatch.setattr(data.requests, "get", lambda *a, **k: FakeResponse({}, 429, {"Retry-After": "0"}))
    with pytest.raises(data.FXDataError, match="rate-limiting"):
        data.fetch_history("GBP", "INR", years=1)
