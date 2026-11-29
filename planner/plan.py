"""Turn a forecast bundle into a conversion plan.

Amounts are in the foreign currency; GBP values = amount x rate (rate = GBP per 1 foreign unit,
so a higher rate is better for the user).
"""
from __future__ import annotations

import math
from datetime import date

import holidays
import numpy as np

import v3config


def _plan_cfg(cfg: dict | None) -> dict:
    cfg = cfg or v3config.load()
    return cfg["model"] if "model" in cfg else cfg


def drop95(lo95: float, spot: float) -> float:
    """Fractional fall from spot to the lower 95% bound."""
    return 1.0 - lo95 / spot


def tolerance(normal_drop95: float, appetite: str, cfg: dict | None = None) -> float:
    plan = _plan_cfg(cfg)["plan"]
    if appetite not in plan["appetite"]:
        raise ValueError(f"unknown appetite {appetite!r}; choose from {sorted(plan['appetite'])}")
    if normal_drop95 is None or not math.isfinite(normal_drop95):
        raise ValueError("normal_drop95 is missing")
    lo, hi = plan["tol_clamp"]
    return float(min(max(plan["appetite"][appetite] * normal_drop95, lo), hi))


def direction_label(gate_on: bool, p_improve: float | None, cfg: dict | None = None) -> str:
    tilt = _plan_cfg(cfg)["plan"]["tilt"]
    if not gate_on or p_improve is None:
        return "Upcoming events may impact conversion rates favourably. Splitting the amount reduces your opportunity cost."
    if p_improve >= tilt["improve"]:
        return "Likely to improve for you"
    if p_improve <= tilt["worsen"]:
        return "Likely to worsen for you"
    return "Slight lean, not reliable"


def _to_date(x) -> date:
    return x if isinstance(x, date) else date.fromisoformat(str(x)[:10])


def _cents_split(total_cents: int, weights: np.ndarray) -> list[int]:
    """Split integer cents by weights (largest remainder), exactly summing to total."""
    raw = total_cents * weights / weights.sum()
    cents = np.floor(raw).astype(int)
    order = np.argsort(-(raw - cents), kind="stable")
    cents[order[: total_cents - cents.sum()]] += 1
    return cents.tolist()


def _pick_evenly(candidates: list, n: int) -> list:
    """n candidates at fractions 1/n, 2/n, ..., 1 of the window (last one nearest the deadline)."""
    m = len(candidates)
    idx = sorted({max(0, math.ceil(i * m / n) - 1) for i in range(1, n + 1)})
    return [candidates[i] for i in idx]


def public_holidays(pair: str | None, years, mcfg: dict) -> set:
    """UK (home) public holidays plus the foreign country's, for the given years."""
    hcfg = mcfg["plan"].get("holidays") or {}
    if not hcfg.get("skip", False):
        return set()
    home = hcfg["home"]
    out = set(holidays.country_holidays(home["country"], subdiv=home.get("subdiv"), years=years))
    country = (mcfg["pairs"].get(pair) or {}).get("country") if pair else None
    if country:
        out |= set(holidays.country_holidays(country, years=years))
    return out


def make_plan(bundle: dict, amount: float, deadline, tranches: int, appetite: str,
              cfg: dict | None = None, today: date | None = None) -> dict:
    mcfg = _plan_cfg(cfg)
    pcfg = mcfg["plan"]
    today = _to_date(today if today is not None else bundle["as_of"])
    deadline = _to_date(deadline)

    if amount is None or not math.isfinite(amount) or amount <= 0:
        raise ValueError("amount must be a positive number")
    if isinstance(tranches, bool) or int(tranches) != tranches \
            or not pcfg["tranches"]["min"] <= tranches <= pcfg["tranches"]["max"]:
        raise ValueError(f"tranches must be between {pcfg['tranches']['min']} and {pcfg['tranches']['max']}")
    tranches = int(tranches)
    if appetite not in pcfg["appetite"]:
        raise ValueError(f"unknown appetite {appetite!r}")
    if deadline <= today:
        raise ValueError("deadline must be after today")

    spot = float(bundle["spot"])
    days = [d for d in bundle["days"] if d["h"] <= mcfg["max_horizon_bd"]]
    future = [d for d in days if _to_date(d["date"]) > today]
    if not future:
        raise ValueError("no forecast days after today")
    # clamp to the forecast span: the deadline picker counts calendar days from today, not forecast weekdays
    deadline = min(max(deadline, _to_date(future[0]["date"])), _to_date(future[-1]["date"]))
    window = [d for d in future if _to_date(d["date"]) <= deadline]
    dl = window[-1]
    d_deadline = drop95(dl["lo95"], spot)
    tol = tolerance(dl["normal_drop95"], appetite, mcfg)

    # Candidate tranche days: skip public holidays, event days and high-sigma days.
    hols = public_holidays(bundle.get("pair"), range(today.year, deadline.year + 1), mcfg)
    window = [d for d in window if _to_date(d["date"]) not in hols] or window
    event_dates = {_to_date(e["date"]) for e in bundle.get("events", [])}
    candidates = [d for d in window if _to_date(d["date"]) not in event_dates and not d.get("high_sigma_day")]
    skipped = len(window) - len(candidates)
    reasons: list[str] = []
    if not candidates:
        candidates = [d for d in window if _to_date(d["date"]) not in event_dates] or window
        reasons.append("Every day before the deadline is an event or high-volatility day, so they could not all be avoided.")
    chosen = _pick_evenly(candidates, tranches)

    # Weights: even, or tilted later/earlier when the direction gate is on at the deadline horizon.
    gate_on, p_imp = bool(dl.get("gate_on")), dl.get("p_improve")
    n = len(chosen)
    pos = np.linspace(-1.0, 1.0, n) if n > 1 else np.zeros(1)
    tilt = 0
    if gate_on and p_imp is not None:
        if p_imp >= pcfg["tilt"]["improve"]:
            tilt = 1
        elif p_imp <= pcfg["tilt"]["worsen"]:
            tilt = -1
    weights = 1.0 + tilt * pcfg["tilt"]["strength"] * pos
    weights = weights / weights.sum()
    drops = np.array([drop95(d["lo95"], spot) for d in chosen])

    # Protect share: deadline rule, then raise until the combined worst case fits the tolerance.
    share_now = max(0.0, 1.0 - tol / d_deadline) if d_deadline > tol else 0.0
    combined = float(weights @ drops)
    if (1.0 - share_now) * combined > tol:
        share_now = 1.0 - tol / combined

    total_cents = int(round(amount * 100))
    now_cents = min(total_cents, math.ceil(round(share_now * total_cents, 6)))
    while True:
        tr_cents = _cents_split(total_cents - now_cents, weights)
        worst = float(np.dot(tr_cents, drops)) / total_cents
        if worst <= tol + 1e-12 or now_cents >= total_cents:
            break
        now_cents += 1
    assert worst <= tol + 1e-12, "combined 95% worst case exceeds tolerance"

    ccy = mcfg["pairs"].get(bundle["pair"], {}).get("currency", "")
    reasons.append(f"Your tolerance is a {tol:.1%} fall ({appetite}); the 95% worst case by the deadline is {d_deadline:.1%}.")
    if now_cents:
        reasons.append(f"Convert {now_cents / 100:,.2f} {ccy} now so the plan's 95% worst case stays within your tolerance.")
    if skipped:
        reasons.append(f"Skipped {skipped} event or high-volatility day(s) when scheduling.")
    if n < tranches:
        reasons.append(f"Only {n} suitable day(s) before the deadline, so {n} tranche(s) instead of {tranches}.")
    why = {1: "weighted later: the rate is likely to improve",
           -1: "weighted earlier: the rate is likely to worsen", 0: "evenly spaced"}[tilt]
    plan_tranches = []
    for i, (d, c) in enumerate(zip(chosen, tr_cents), 1):
        if c == 0:
            continue
        reason = f"Tranche {i} of {n}: {c / 100:,.2f} {ccy} on {d['date']} ({why})."
        plan_tranches.append({"date": str(d["date"])[:10], "amount": c / 100, "reason": reason})
        reasons.append(reason)

    p90 = bundle.get("yesterday_p90_1d")
    opportunity = p90 is not None and spot > p90
    if opportunity:
        reasons.append("Today's rate is above yesterday's 1-day 90th percentile: a good moment to convert.")
    fee = round(amount * spot * mcfg["pairs"][bundle["pair"]]["fee_estimate_pct"], 2)
    reasons.append(f"Estimated provider fee: about £{fee:,.2f} (estimate).")

    return {
        "convert_now_share": now_cents / total_cents,
        "convert_now_amount": now_cents / 100,
        "tranches": plan_tranches,
        "tol": tol,
        "drop95_deadline": d_deadline,
        "worst_case_95": worst,
        "protect": now_cents > 0,
        "opportunity": bool(opportunity),
        "fee_estimate_gbp": fee,
        "fee_is_estimate": True,
        "today_gbp": round(amount * spot, 2),
        "p50_gbp": round(amount * dl["p50"], 2),
        "lo95_gbp": round(amount * dl["lo95"], 2),
        "hi95_gbp": round(amount * dl["hi95"], 2),
        "direction": {"label": direction_label(gate_on, p_imp, mcfg), "p_improve": p_imp,
                      "hit_rate": dl.get("hit_rate"), "gate_on": gate_on},
        "reasons": reasons,
    }
