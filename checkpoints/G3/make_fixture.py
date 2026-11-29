"""Generate tests/fixtures/bundle_sample.json: a SYNTHETIC bundle per pair that follows docs/v3_contracts.md.

Spots, sigmas and gate stats are made-up but plausible. Events are real scheduled rows from data/events.csv.
Run: .venv/bin/python checkpoints/G3/make_fixture.py
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
AS_OF = "2026-11-27"
FITTED = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65]
PAIRS = {
    # spot, daily sigma, drift per bd, gate_on, hit_rate, currency, yesterday_p90 factor
    "USDGBP": (0.7880, 0.0045, 0.0, False, 0.50, "USD", 1.006),
    "INRGBP": (0.008921, 0.0048, -0.00006, True, 0.56, "INR", 1.006),
    "NGNGBP": (0.000526, 0.0110, 0.0, False, 0.49, "NGN", 0.998),
}


def phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bundle(pair: str) -> dict:
    spot, s1, drift, gate_on, hit, ccy, p90f = PAIRS[pair]
    ev = pd.read_csv(ROOT / "data" / "events.csv", parse_dates=["date"])
    dates = pd.bdate_range(pd.Timestamp(AS_OF) + pd.offsets.BDay(1), periods=65)
    ev = ev[ev["currency"].isin([ccy, "GBP", "USD"]) & ev["date"].between(dates[0], dates[-1])]
    ev_days = set(ev["date"])
    days, var = [], 0.0
    for h, d in enumerate(dates, start=1):
        var += (s1 * (1.6 if d in ev_days else 1.0)) ** 2
        sigma = math.sqrt(var)
        mu = drift * h if gate_on else 0.0
        days.append({
            "h": h, "date": d.strftime("%Y-%m-%d"), "fitted": h in FITTED,
            "mu": round(mu, 6), "sigma": round(sigma, 6), "p50": spot * math.exp(mu),
            "lo95": spot * math.exp(mu - 2.02 * sigma), "hi95": spot * math.exp(mu + 2.02 * sigma),
            "lo80": spot * math.exp(mu - 1.30 * sigma), "hi80": spot * math.exp(mu + 1.30 * sigma),
            "p_improve": round(phi(mu / sigma), 4), "gate_on": gate_on, "hit_rate": hit,
            "normal_drop95": round(1 - math.exp(-2.02 * s1 * 0.95 * math.sqrt(h)), 6),
            "high_sigma_day": d in ev_days,
        })
    post = pair == "NGNGBP"
    return {
        "pair": pair, "as_of": AS_OF, "spot": spot, "spot_date": AS_OF, "model": "harx",
        "config_hash": "synthetic000",
        "days": days,
        "yesterday_p90_1d": spot * p90f,
        "contributions": {"har": 0.14, "stress": 0.06, "event": 0.03, "gpr": -0.01, "rate": 0.0},
        "gate": {str(h): {"gate_on": gate_on, "oos_r2": 0.004 if gate_on else -0.003, "hit_rate": hit}
                 for h in FITTED},
        "events": [{"date": r.date.strftime("%Y-%m-%d"), "event": r.event,
                    "event_type": "cpi_release" if "CPI" in r.event else "policy_decision",
                    "currency": r.currency, "source_url": r.source_url} for r in ev.itertuples()],
        "coverage_monitor": {"rolling95": 0.95, "n": 60, "flag": False},
        "calibration_window": {"start": "2024-11-29" if post else "2024-12-02", "end": "2026-11-26",
                               "n": 250 if post else 500, "post_unification_only": post},
        "freshness": [
            {"source": "fx_frankfurter", "last_data_date": AS_OF, "status": "ok", "run_at": "2026-11-27 16:35:00"},
            {"source": "fred", "last_data_date": "2026-11-26", "status": "ok", "run_at": "2026-11-27 16:35:10"},
            {"source": "wise_quotes", "last_data_date": None, "status": "disabled", "run_at": "2026-11-27 16:35:20"},
        ],
    }


if __name__ == "__main__":
    out = {"_synthetic": True,
           "_note": "SYNTHETIC test fixture (not real forecasts). Shape follows docs/v3_contracts.md bundle.",
           "bundles": {p: bundle(p) for p in PAIRS}}
    path = ROOT / "tests" / "fixtures" / "bundle_sample.json"
    path.write_text(json.dumps(out, indent=1))
    print("wrote", path)
