import json
import math
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import v3config
from planner import direction_label, make_plan, tolerance

FIXTURE = Path(__file__).parent / "fixtures" / "planner_bundle.json"
CFG = v3config.load()


def synthetic_bundle(daily_vol: float, seed: int = 0, as_of: str = "2026-11-27", pair: str = "USDGBP",
                     events=(), high_sigma=(), gate_on=False, p_improve=0.5) -> dict:
    """Bundle from a synthetic random-walk series with a simple rolling-sigma estimate (z = 1.96)."""
    rng = np.random.default_rng(seed)
    n = 600
    logret = rng.normal(0, daily_vol, n)
    spot_path = 0.8 * np.exp(np.cumsum(logret))
    sig = pd.Series(logret).rolling(60).std().to_numpy()
    spot, sigma1 = float(spot_path[-1]), float(sig[-1])
    trailing = sig[-250:]
    dates = pd.bdate_range(pd.Timestamp(as_of) + pd.offsets.BDay(1), periods=65)
    days = []
    for h, d in enumerate(dates, 1):
        s = sigma1 * math.sqrt(h)
        normal = float(np.median(1 - np.exp(-1.96 * trailing * math.sqrt(h))))
        days.append({
            "h": h, "date": d.date().isoformat(), "fitted": True, "mu": 0.0, "sigma": s,
            "p50": spot, "lo95": spot * math.exp(-1.96 * s), "hi95": spot * math.exp(1.96 * s),
            "lo80": spot * math.exp(-1.2816 * s), "hi80": spot * math.exp(1.2816 * s),
            "p_improve": p_improve, "gate_on": gate_on, "hit_rate": 0.55 if gate_on else 0.5,
            "normal_drop95": normal, "high_sigma_day": d.date().isoformat() in high_sigma,
        })
    return {
        "pair": pair, "as_of": as_of, "spot": spot, "spot_date": as_of, "model": "ewma", "config_hash": "synthetic",
        "days": days, "yesterday_p90_1d": spot * math.exp(1.2816 * sigma1),
        "contributions": {}, "gate": {}, "coverage_monitor": {"rolling95": None, "n": 0, "flag": False},
        "events": [{"date": e, "event": "Synthetic CPI", "event_type": "cpi_release", "currency": "USD",
                    "source_url": "https://example.invalid"} for e in events],
        "calibration_window": {"start": None, "end": None, "n": 0, "post_unification_only": False},
        "freshness": [],
    }


@pytest.fixture(scope="module")
def bundle():
    return json.loads(FIXTURE.read_text())


def test_tolerance_clamp_and_appetite():
    assert tolerance(0.02, "balanced", CFG) == pytest.approx(0.02)
    assert tolerance(0.02, "cautious", CFG) == pytest.approx(0.01)
    assert tolerance(0.02, "relaxed", CFG) == pytest.approx(0.03)
    assert tolerance(0.0001, "balanced", CFG) == 0.005
    assert tolerance(0.5, "relaxed", CFG) == 0.15
    with pytest.raises(ValueError):
        tolerance(0.02, "yolo", CFG)


def test_tol_higher_for_high_vol_series():
    low, high = synthetic_bundle(0.002), synthetic_bundle(0.008)
    dl = date(2027, 1, 29)
    p_low = make_plan(low, 1000, dl, 4, "balanced", CFG)
    p_high = make_plan(high, 1000, dl, 4, "balanced", CFG)
    assert p_high["tol"] > p_low["tol"]


@pytest.mark.parametrize("vol", [0.002, 0.006, 0.02])
def test_worst_case_within_tol_grid(vol):
    b = synthetic_bundle(vol, seed=3, events=["2026-12-10"], high_sigma=["2026-12-15"])
    for appetite in CFG["model"]["plan"]["appetite"]:
        for n in range(1, 9):
            for h in (1, 5, 20, 40, 65):
                dl = date.fromisoformat(b["days"][h - 1]["date"])
                p = make_plan(b, 12345.67, dl, n, appetite, CFG)
                assert p["worst_case_95"] <= p["tol"] + 1e-12
                cents = round(p["convert_now_amount"] * 100) + sum(round(t["amount"] * 100) for t in p["tranches"])
                assert cents == 1234567


def test_cents_conserved(bundle):
    for amount in (0.01, 1.0, 999.99, 100000.03):
        p = make_plan(bundle, amount, date(2027, 2, 26), 7, "relaxed", CFG)
        total = p["convert_now_amount"] + sum(t["amount"] for t in p["tranches"])
        assert round(total, 2) == amount
        assert all(round(t["amount"], 2) == t["amount"] for t in p["tranches"])


def test_event_and_high_sigma_days_skipped(bundle):
    p = make_plan(bundle, 5000, date(2027, 2, 26), 8, "relaxed", CFG)
    dates = {t["date"] for t in p["tranches"]}
    events = {e["date"] for e in bundle["events"]}
    high = {d["date"] for d in bundle["days"] if d["high_sigma_day"]}
    assert events and high
    assert not dates & events and not dates & high
    assert any("Skipped" in r for r in p["reasons"])


def test_skip_specific_days():
    b = synthetic_bundle(0.004, events=["2026-12-04"], high_sigma=["2026-12-03"])
    # 5 bd window: Nov 30 .. Dec 4; one tranche lands nearest the deadline but must avoid Dec 3/4.
    p = make_plan(b, 100, date(2026, 12, 4), 1, "relaxed", CFG)
    assert [t["date"] for t in p["tranches"]] in ([], ["2026-12-02"])


def test_protect_triggers():
    b = synthetic_bundle(0.006)
    for d in b["days"]:
        d["normal_drop95"] *= 0.3  # today is much riskier than normal
    p = make_plan(b, 1000, date(2027, 2, 26), 4, "balanced", CFG)
    assert p["protect"] and p["convert_now_share"] > 0
    assert p["convert_now_share"] >= 1 - p["tol"] / p["drop95_deadline"] - 1e-9


def test_no_protect_when_normal(bundle):
    p = make_plan(bundle, 1000, date(2026, 12, 18), 4, "relaxed", CFG)
    assert p["drop95_deadline"] <= p["tol"]
    assert not p["protect"] and p["convert_now_amount"] == 0


def test_tilt_direction():
    later = make_plan(synthetic_bundle(0.001, gate_on=True, p_improve=0.6), 1000, date(2027, 1, 29), 4, "relaxed", CFG)
    earlier = make_plan(synthetic_bundle(0.001, gate_on=True, p_improve=0.4), 1000, date(2027, 1, 29), 4, "relaxed", CFG)
    even = make_plan(synthetic_bundle(0.001, gate_on=False, p_improve=0.6), 1000, date(2027, 1, 29), 4, "relaxed", CFG)
    for p in (later, earlier, even):
        assert not p["protect"]
    a_later = [t["amount"] for t in later["tranches"]]
    a_earlier = [t["amount"] for t in earlier["tranches"]]
    assert a_later == sorted(a_later) and a_later[-1] > a_later[0]
    assert a_earlier == sorted(a_earlier, reverse=True) and a_earlier[0] > a_earlier[-1]
    assert [t["amount"] for t in even["tranches"]] == [250.0] * 4


def test_direction_labels():
    assert direction_label(True, 0.6, CFG) == "Likely to improve for you"
    assert direction_label(True, 0.4, CFG) == "Likely to worsen for you"
    assert direction_label(True, 0.5, CFG) == "Slight lean, not reliable"
    assert direction_label(False, 0.9, CFG).startswith("Upcoming events may impact")


def test_opportunity_and_fee(bundle):
    b = dict(bundle, yesterday_p90_1d=bundle["spot"] * 0.99)
    p = make_plan(b, 1000, date(2027, 1, 29), 4, "balanced", CFG)
    assert p["opportunity"]
    assert not make_plan(dict(bundle, yesterday_p90_1d=None), 1000, date(2027, 1, 29), 4, "balanced", CFG)["opportunity"]
    pct = CFG["model"]["pairs"][bundle["pair"]]["fee_estimate_pct"]
    assert p["fee_estimate_gbp"] == round(1000 * bundle["spot"] * pct, 2)
    assert p["today_gbp"] == round(1000 * bundle["spot"], 2)
    json.dumps(p)


@pytest.mark.parametrize("kwargs", [
    {"amount": 0}, {"amount": -5}, {"amount": float("nan")},
    {"deadline": date(2026, 11, 20)}, {"deadline": date(2026, 11, 27)},
    {"tranches": 0}, {"tranches": 9}, {"tranches": 2.5}, {"appetite": "yolo"},
])
def test_bad_inputs(bundle, kwargs):
    args = {"amount": 1000, "deadline": date(2027, 1, 29), "tranches": 4, "appetite": "balanced"} | kwargs
    with pytest.raises(ValueError):
        make_plan(bundle, cfg=CFG, **args)


if __name__ == "__main__":  # regenerate the fixture
    b = synthetic_bundle(0.005, seed=7, gate_on=True, p_improve=0.57,
                         events=["2026-12-10", "2026-12-18", "2027-01-14", "2027-02-04"],
                         high_sigma=["2026-12-11", "2027-01-15", "2027-02-05", "2027-02-26"])
    FIXTURE.write_text(json.dumps(b, indent=1) + "\n")


def test_public_holidays_skipped():
    b = synthetic_bundle(0.004, pair="NGNGBP")
    plan = make_plan(b, 1_000_000.0, "2027-01-08", 8, "balanced")
    dates = {t["date"] for t in plan["tranches"]}
    assert not dates & {"2026-12-25", "2026-12-28", "2027-01-01"}


def test_deadline_beyond_forecast_is_clamped():
    b = synthetic_bundle(0.004)
    last = max(d["date"] for d in b["days"])
    plan = make_plan(b, 10_000.0, date(2027, 6, 1), 4, "balanced")
    assert max(t["date"] for t in plan["tranches"]) <= last
