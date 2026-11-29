"""Closed-form ridge on standardised inputs (intercept not penalised)."""
from __future__ import annotations

import numpy as np

MIN_FINITE_SHARE = 0.5  # a column with fewer finite training values is ignored (coef 0)
MIN_ROWS = 30


def fit(X, y, alpha: float) -> dict | None:
    X = np.array(X, dtype=float, ndmin=2)
    y = np.asarray(y, dtype=float)
    k = X.shape[1]
    use = np.isfinite(X).mean(axis=0) >= MIN_FINITE_SHARE if len(X) else np.zeros(k, bool)
    Xu = np.where(use, X, 0.0)
    ok = np.isfinite(y) & np.isfinite(Xu).all(axis=1)
    if ok.sum() < MIN_ROWS:
        return None
    Xu, y = Xu[ok], y[ok]
    mean, sd = Xu.mean(axis=0), Xu.std(axis=0)
    const = ~use | (sd < 1e-12)
    mean[const], sd[const] = 0.0, 1.0
    Z = (Xu - mean) / sd
    Z[:, const] = 0.0
    ym = float(y.mean())
    beta = np.linalg.solve(Z.T @ Z + alpha * np.eye(k), Z.T @ (y - ym))
    beta[const] = 0.0
    return {"mean": mean, "sd": sd, "beta": beta, "intercept": ym, "resid": y - ym - Z @ beta, "n": int(ok.sum())}


def zscore(m: dict, X) -> np.ndarray:
    Z = (np.array(X, dtype=float, ndmin=2) - m["mean"]) / m["sd"]
    Z[~np.isfinite(Z)] = 0.0  # missing value at prediction time -> training mean
    return Z


def predict(m: dict, X) -> np.ndarray:
    return m["intercept"] + zscore(m, X) @ m["beta"]
