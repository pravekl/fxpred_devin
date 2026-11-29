"""Synthetic inputs that follow docs/v3_contracts.md (G1 feature frame, events, targets). For tests / offline report only."""
from __future__ import annotations

import types

import numpy as np
import pandas as pd


def targets(spot: pd.Series, h: int) -> pd.DataFrame:
    lp = np.log(spot.astype(float))
    r2 = (lp.diff() ** 2).fillna(0.0)
    csum = r2.cumsum()
    rv2 = csum.shift(-h) - csum
    with np.errstate(divide="ignore"):
        y_lv = np.log(np.sqrt(rv2))
    return pd.DataFrame({"y_ret": lp.shift(-h) - lp, "y_logvol": y_lv}, index=spot.index)


def event_features(index: pd.DatetimeIndex, events: pd.DataFrame, pair: str, h: int, cfg=None) -> pd.DataFrame:
    ccy = (cfg or {}).get("model", {}).get("pairs", {}).get(pair, {}).get("currency")
    ev = events if ccy is None else events[events["currency"].isin([ccy, "GBP", "USD"])]
    end = index + pd.offsets.BDay(h)
    out = {}
    for col, typ in [("event__count", None), ("event__policy", "policy_decision"), ("event__cpi", "cpi_release")]:
        d = np.sort(pd.to_datetime(ev["date"] if typ is None else ev.loc[ev["event_type"] == typ, "date"]).to_numpy())
        out[col] = (np.searchsorted(d, end.to_numpy(), "right") - np.searchsorted(d, index.to_numpy(), "right")).astype(float)
    return pd.DataFrame(out, index=index)


def make(pair: str = "USDGBP", n: int = 2600, seed: int = 0, cfg=None, start: str = "2016-01-04",
         drift_signal: float = 0.0, vol_scale: float = 1.0):
    """GARCH(1,1)-ish returns with event-day vol bumps and stress features correlated with vol.
    drift_signal > 0 makes y_ret depend on dir__mom20 (for gate-ON checks); 0 = pure noise direction."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n)
    ev_dates = idx[rng.choice(n, size=n // 15, replace=False)]
    events = pd.DataFrame({
        "date": ev_dates, "event": "synthetic", "currency": rng.choice(["GBP", "USD"], len(ev_dates)),
        "event_type": rng.choice(["policy_decision", "cpi_release"], len(ev_dates)), "source_url": "synthetic",
    }).sort_values("date").reset_index(drop=True)
    is_ev = idx.isin(ev_dates)
    w, a, b = 0.03e-4 * vol_scale**2, 0.06, 0.92
    var, r = np.empty(n), np.empty(n)
    var[0] = w / (1 - a - b)
    for t in range(n):
        if t:
            var[t] = w + a * r[t - 1] ** 2 + b * var[t - 1]
        r[t] = np.sqrt(var[t] * (2.0 if is_ev[t] else 1.0)) * rng.standard_t(6) / np.sqrt(1.5)
    r[0] = 0.0
    lp = np.cumsum(r)
    if drift_signal:
        mom = pd.Series(lp).diff(20).fillna(0).to_numpy()
        lp = lp + drift_signal * np.cumsum(np.r_[0, mom[:-1]])
    spot = pd.Series(np.exp(lp), index=idx)
    logret = np.log(spot).diff()
    f = pd.DataFrame({"spot": spot, "logret": logret}, index=idx)
    for k in (1, 5, 22):
        rv = np.sqrt((logret**2).rolling(k, min_periods=1).mean())
        f[f"har__log_rv{k}"] = np.log(rv.clip(lower=1e-6))
    vix = 15 + 4000 * pd.Series(np.sqrt(var), index=idx).shift(1).bfill() + rng.normal(0, 1, n)
    f["stress__vix"], f["stress__vix_chg5"] = vix, np.log(vix).diff(5)
    twi = pd.Series(100 + np.cumsum(rng.normal(0, 0.2, n)), index=idx)
    f["stress__usd_twi"], f["stress__usd_twi_chg5"] = twi, np.log(twi).diff(5)
    br = pd.Series(70 * np.exp(np.cumsum(rng.normal(0, 0.02, n))), index=idx)
    f["stress__brent"], f["stress__brent_chg5"] = br, np.log(br).diff(5)
    g = pd.Series(100 + np.cumsum(rng.normal(0, 1, n)), index=idx)
    f["gpr__gprd"], f["gpr__gprd_chg5"], f["gpr__country"] = g, np.log(g.clip(lower=1)).diff(5), 1.0
    f["rate__diff"] = 1.0
    f["dir__carry"] = 0.01
    f["dir__mom20"] = np.log(spot).diff(20)
    f["dir__mom60"] = np.log(spot).diff(60)
    f["dir__gpr_chg"] = f["gpr__gprd_chg5"]
    brent_on = bool((cfg or {}).get("model", {}).get("pairs", {}).get(pair, {}).get("brent_feature", False))
    f["dir__brent_chg20"] = np.log(br).diff(20) if brent_on else 0.0
    return f, events


def stub_module(frames: dict) -> types.SimpleNamespace:
    """Stand-in for `features.build` serving pre-built synthetic frames ({pair: feature DataFrame})."""
    return types.SimpleNamespace(
        build_features=lambda pair, con=None, cfg=None: frames[pair].copy(),
        event_features=event_features,
        targets=targets,
    )
