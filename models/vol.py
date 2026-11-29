"""Volatility models for the h-day log return: EWMA baseline, plain HAR, HAR-X (ridge on log realised vol).

HAR/HAR-X predict y_logvol = log RV_h. exp(prediction) is a median-type estimate of RV, biased low versus the return
standard deviation (strongly so at h=1). We apply Duan's smearing on the squared scale,
sigma_h = exp(pred) * sqrt(mean(exp(2 * train residual))) ~= sqrt(E[RV_h^2]), so sigmas are on the return-sd scale for every h.
Split conformal (models/conformal.py) then corrects any remaining miscalibration.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from models import ridge

EWMA_COL = "ewma__var"


def ewma_daily_var(logret: pd.Series, lam: float) -> pd.Series:
    """EWMA of squared log returns; value at t uses returns up to and including t."""
    return (logret.fillna(0.0) ** 2).ewm(alpha=1 - lam, adjust=False).mean()


def groups_for(kind: str, cfg: dict, groups=None) -> list[str]:
    if kind == "ewma":
        return []
    use = ["har"] if kind == "har" else list(cfg["features"]["groups"])
    return [g for g in use if groups is None or g in groups]


def columns_for(kind: str, cfg: dict, groups=None) -> list[str]:
    if kind == "ewma":
        return [EWMA_COL]
    g = cfg["features"]["groups"]
    return [c for grp in groups_for(kind, cfg, groups) for c in g[grp]]


def fit(kind: str, X_train, y_train, cfg: dict) -> dict | None:
    if kind == "ewma":
        return {"kind": "ewma"}
    m = ridge.fit(X_train, y_train, cfg["model"]["vol"]["ridge_alpha"])
    if m is None:
        return None
    m["kind"] = kind
    m["smear"] = float(np.sqrt(np.mean(np.exp(2 * m["resid"]))))
    return m


def predict_sigma(m: dict | None, X, h: int) -> np.ndarray:
    X = np.array(X, dtype=float, ndmin=2)
    if m is None:
        return np.full(len(X), np.nan)
    if m["kind"] == "ewma":
        return np.sqrt(h * X[:, 0])
    return np.exp(ridge.predict(m, X)) * m["smear"]


def describe(m: dict | None, cols: list[str], x_now, cfg: dict) -> dict:
    """Standardised coefficients and per-group contributions (coef x standardised value at the origin, log-sigma scale)."""
    if m is None or m["kind"] == "ewma":
        return {"coefficients": {}, "contributions": {}, "intercept": None, "smear": None, "n_train": None}
    z = ridge.zscore(m, x_now)[0]
    contrib = {}
    for grp, gcols in cfg["features"]["groups"].items():
        idx = [i for i, c in enumerate(cols) if c in gcols]
        if idx:
            contrib[grp] = float(np.sum(m["beta"][idx] * z[idx]))
    return {
        "coefficients": {c: float(b) for c, b in zip(cols, m["beta"])},
        "contributions": contrib,
        "intercept": float(m["intercept"]),
        "smear": m["smear"],
        "n_train": m["n"],
    }


def fit_predict(kind, X_train, y_train, X_now, cfg, groups=None, h: int = 1):
    """Contract entry point. X_* are DataFrames holding (at least) columns_for(kind); returns (sigma_h, info)."""
    cols = columns_for(kind, cfg, groups)
    Xt = pd.DataFrame(X_train).reindex(columns=cols).to_numpy(float)
    Xn = pd.DataFrame(X_now).reindex(columns=cols).to_numpy(float)[-1:]
    m = fit(kind, Xt, np.asarray(y_train, float), cfg)
    sigma = float(predict_sigma(m, Xn, h)[0])
    return sigma, {"kind": kind, "columns": cols, **describe(m, cols, Xn, cfg)}
