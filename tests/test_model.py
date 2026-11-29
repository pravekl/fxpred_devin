import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from fx import data, model

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "gbp_inr_sample.json").read_text())


@pytest.fixture
def series():
    return data._parse_rates(FIXTURE, "INR")


def _random_walk(n=3000, sigma=0.006, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2010-01-01", periods=n)
    return pd.Series(100 * np.exp(np.cumsum(rng.normal(0, sigma, n))), index=idx)


def test_bands_ordered_and_widening(series):
    b = model.forecast_bands(series, horizon_days=90)
    assert (b["p10"] < b["p50"]).all() and (b["p50"] < b["p90"]).all()
    width = b["p90"] - b["p10"]
    assert (width.diff().dropna() > 0).all()
    assert (b["p50"] == series.iloc[-1]).all()
    assert b.index[0] > series.index[-1]
    assert all(d.weekday() < 5 for d in b.index)


def test_event_days_widen_band(series):
    plain = model.forecast_bands(series)
    ev_day = plain.index[5]
    ev = model.forecast_bands(series, event_dates=[ev_day], event_mult=2.0)
    w_plain = plain["p90"] - plain["p10"]
    w_ev = ev["p90"] - ev["p10"]
    assert np.allclose(w_plain.iloc[:5], w_ev.iloc[:5])
    assert (w_ev.iloc[5:] > w_plain.iloc[5:]).all()


def test_coverage_in_unit_interval(series):
    c = model.coverage(series, h=10, test_days=200)
    assert isinstance(c, float)
    assert 0.0 <= c <= 1.0


def test_coverage_on_gaussian_random_walk():
    c = model.coverage(_random_walk(), h=10, test_days=500)
    assert 0.70 <= c <= 0.90


def test_coverage_does_not_use_future_data():
    s = _random_walk()
    altered = s.copy()
    altered.iloc[2000:] *= np.exp(np.linspace(0, 3, len(s) - 2000))
    v1 = model._ewma_var(np.log(s).diff().dropna(), 0.94)
    v2 = model._ewma_var(np.log(altered).diff().dropna(), 0.94)
    assert np.allclose(v1.iloc[:1998], v2.iloc[:1998])
    # identical history up to the last origin + h gives identical coverage
    assert model.coverage(s.iloc[:1500], h=10) == model.coverage(altered.iloc[:1500], h=10)


def test_estimate_event_mult():
    s = _random_walk(n=600)
    r = np.log(s).diff()
    events = list(s.index[50:600:20])
    assert model.estimate_event_mult(s, events[:5]) == 1.0
    boosted = s.copy()
    lr = r.fillna(0).copy()
    lr[lr.index.isin(events)] *= 2.0
    boosted = 100 * np.exp(lr.cumsum())
    m = model.estimate_event_mult(boosted, events)
    assert 1.5 < m <= 3.0
    lr2 = r.fillna(0).copy()
    lr2[lr2.index.isin(events)] *= 10.0
    assert model.estimate_event_mult(100 * np.exp(lr2.cumsum()), events) == 3.0


def test_weekly_ranges(series):
    b = model.forecast_bands(series, horizon_days=30)
    w = model.weekly_ranges(b)
    assert list(w.columns) == ["week_start", "low", "high", "mid"]
    assert (w["week_start"].dt.day_of_week == 0).all()
    assert (w["low"] < w["mid"]).all() and (w["mid"] < w["high"]).all()
    assert w["low"].iloc[0] == pytest.approx(b["p10"][b.index < w["week_start"].iloc[0] + pd.Timedelta(days=7)].min())
