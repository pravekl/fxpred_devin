"""Test-only stand-ins for pipeline.api / pipeline.trace / planner, built on the SYNTHETIC fixture bundle.

The shipped app always imports the real modules; tests (and the synthetic screenshot runner) install these
into sys.modules instead.
"""
from __future__ import annotations

import copy
import json
import math
import types
from pathlib import Path

import pandas as pd

import v3config

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "bundle_sample.json"


def fixture_bundle(pair: str) -> dict:
    b = json.loads(FIXTURE.read_text())["bundles"][pair]
    b["_synthetic"] = True
    return b


def get_forecast(pair, as_of=None, con=None, groups=None, vol_kind="harx", cfg=None) -> dict:
    b = fixture_bundle(pair)
    if vol_kind == "ewma":  # baseline: a bit narrower, no direction signal
        b["model"] = "ewma"
        for d in b["days"]:
            d["sigma"] *= 0.9
            for k, z in (("lo95", -2.02), ("hi95", 2.02), ("lo80", -1.3), ("hi80", 1.3)):
                d[k] = b["spot"] * math.exp(z * d["sigma"])
    if groups is not None:
        b["contributions"] = {g: v for g, v in b["contributions"].items() if g in groups}
    return b


def make_trace(bundle: dict) -> dict:
    return {"bundle": copy.deepcopy(bundle), "config_hash": bundle.get("config_hash")}


def make_plan(bundle, amount, deadline, tranches, appetite, cfg=None, today=None) -> dict:
    """Minimal plan shim following the docs/v3_contracts.md return shape (not the real planner)."""
    pc = (cfg or v3config.load())["model"]["plan"]
    spot = bundle["spot"]
    days = [d for d in bundle["days"] if pd.Timestamp(d["date"]) <= pd.Timestamp(deadline)] or bundle["days"][:1]
    last = days[-1]
    drop = 1 - last["lo95"] / spot
    lo, hi = pc["tol_clamp"]
    tol = min(max(pc["appetite"][appetite] * last["normal_drop95"], lo), hi)
    cand = [d for d in days if not d["high_sigma_day"]] or days
    n = min(int(tranches), len(cand))
    picks = [cand[round((i + 1) * len(cand) / n) - 1] for i in range(n)]
    mean_drop = sum(1 - d["lo95"] / spot for d in picks) / n
    now = max(0.0, 1 - tol / mean_drop) if mean_drop > 0 else 0.0
    each = amount * (1 - now) / n
    fee_pct = (cfg or v3config.load())["model"]["pairs"][bundle["pair"]]["fee_estimate_pct"]
    gate = bool(last["gate_on"])
    label = ("Slight lean towards a worse rate by your deadline." if gate and last["p_improve"] < 0.5
             else "Upcoming events may impact conversion rates favourably. Splitting the amount reduces your opportunity cost.")
    return {
        "convert_now_share": now, "convert_now_amount": amount * now,
        "tranches": [{"date": d["date"], "amount": each, "reason": "even spacing, avoids event / high-volatility days"}
                     for d in picks],
        "tol": tol, "drop95_deadline": drop, "worst_case_95": (1 - now) * mean_drop,
        "protect": now > 0, "opportunity": bool(bundle.get("yesterday_p90_1d") and spot > bundle["yesterday_p90_1d"]),
        "fee_estimate_gbp": amount * spot * fee_pct, "today_gbp": amount * spot,
        "p50_gbp": amount * last["p50"], "lo95_gbp": amount * last["lo95"], "hi95_gbp": amount * last["hi95"],
        "direction": {"label": label, "p_improve": last["p_improve"], "hit_rate": last["hit_rate"], "gate_on": gate},
        "reasons": [f"Converting {now:.0%} now keeps the combined 95% worst case within your {tol:.1%} tolerance.",
                    "Tranches skip scheduled event days and the most volatile forecast days."],
    }


def install(monkeypatch=None, **overrides) -> None:
    """Put fake pipeline.api / pipeline.trace / planner modules into sys.modules."""
    import sys

    api = types.ModuleType("pipeline.api")
    api.get_forecast = overrides.get("get_forecast", get_forecast)
    trace = types.ModuleType("pipeline.trace")
    trace.make_trace = make_trace
    planner = types.ModuleType("planner")
    planner.make_plan = overrides.get("make_plan", make_plan)
    for name, mod in (("pipeline.api", api), ("pipeline.trace", trace), ("planner", planner)):
        if monkeypatch is not None:
            monkeypatch.setitem(sys.modules, name, mod)
        else:
            sys.modules[name] = mod
