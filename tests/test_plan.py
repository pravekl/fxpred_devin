import numpy as np
import pandas as pd
import pytest

from fx import model
from fx.plan import make_plan


@pytest.fixture
def bands():
    idx = pd.bdate_range("2020-01-01", periods=400)
    s = pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, 0.005, 400))), index=idx)
    return model.forecast_bands(s, horizon_days=90)


def test_single_tranche_first_candidate(bands):
    plan, risk = make_plan(bands, 10_000, bands.index[30])
    assert len(plan) == 1
    assert plan.index[0] == bands.index[0]
    assert plan["amount"].iloc[0] == 10_000
    row = bands.loc[bands.index[30]]
    assert risk == round(10_000 * (1 - row["p10"] / row["p50"]), 2)
    assert risk > 0


@pytest.mark.parametrize("n", [2, 3, 7, 10])
def test_tranches_count_and_sum(bands, n):
    plan, _ = make_plan(bands, 12_345.67, bands.index[40], tranches=n)
    assert len(plan) == n
    assert plan["amount"].sum() == pytest.approx(12_345.67)
    assert plan.index.is_monotonic_increasing
    assert plan.index[0] == bands.index[0]
    assert plan.index[-1] == bands.index[40]


def test_event_days_excluded(bands):
    events = list(bands.index[:3]) + [bands.index[20]]
    plan, _ = make_plan(bands, 5_000, bands.index[20], tranches=4, event_dates=events)
    assert not set(plan.index) & set(events)
    assert plan.index[0] == bands.index[3]
    single, _ = make_plan(bands, 5_000, bands.index[20], event_dates=events)
    assert single.index[0] == bands.index[3]


def test_weekend_deadline_uses_last_business_day(bands):
    sat = next(d for d in pd.date_range(bands.index[10], periods=7) if d.weekday() == 5)
    plan, risk = make_plan(bands, 1_000, sat, tranches=2)
    assert plan.index[-1] <= sat
    row = bands[bands.index <= sat].iloc[-1]
    assert risk == round(1_000 * (1 - row["p10"] / row["p50"]), 2)


def test_value_errors(bands):
    with pytest.raises(ValueError):
        make_plan(bands, 1_000, bands.index[0] - pd.Timedelta(days=1))
    with pytest.raises(ValueError):
        make_plan(bands, 0, bands.index[10])
    with pytest.raises(ValueError):
        make_plan(bands, -5, bands.index[10])
