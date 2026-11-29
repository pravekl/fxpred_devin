"""Split conformal on z = (y_ret - mu) / sigma with finite-sample-corrected empirical quantiles."""
from __future__ import annotations

import math

import numpy as np

KEYS = {"q95": ("q025", "q975"), "q80": ("q10", "q90")}


def fs_quantile(z, p: float) -> float:
    """Upper tail: the ceil((n+1)p)-th order statistic; lower tail: the floor((n+1)p)-th (both clipped to 1..n)."""
    z = np.sort(np.asarray(z, float)[np.isfinite(z)])
    n = len(z)
    if n == 0:
        return float("nan")
    k = math.ceil((n + 1) * p) if p >= 0.5 else math.floor((n + 1) * p)
    return float(z[min(max(k, 1), n) - 1])


def samples(z_by_h: dict, cfg: dict) -> dict:
    """Per pair x h for h <= per_h_max; z pooled across all h >= pooled_from_h for longer horizons."""
    c = cfg["model"]["calibration"]
    pooled = [np.asarray(z, float) for h, z in z_by_h.items() if h >= c["pooled_from_h"]]
    pool = np.concatenate(pooled) if pooled else np.array([])
    return {h: (np.asarray(z, float) if h <= c["per_h_max"] else pool) for h, z in z_by_h.items()}


def quantiles(z, cfg: dict) -> dict:
    out = {"n": int(np.isfinite(np.asarray(z, float)).sum())}
    for name, (lo, hi) in cfg["model"]["calibration"]["quantiles"].items():
        klo, khi = KEYS[name]
        out[klo], out[khi] = fs_quantile(z, lo), fs_quantile(z, hi)
    return out


def calibrate(z_by_h: dict, cfg: dict) -> dict:
    return {h: quantiles(z, cfg) for h, z in samples(z_by_h, cfg).items()}


def p_improve(z, mu: float, sigma: float) -> float:
    """Share of calibration z above -mu/sigma, i.e. P(S_{t+h} > S_t)."""
    z = np.asarray(z, float)
    z = z[np.isfinite(z)]
    return float(np.mean(z > -mu / sigma)) if len(z) and sigma > 0 else 0.5
