"""Direction ridge for y_ret(h) with a walk-forward gate; mu = 0 unless the gate is ON."""
from __future__ import annotations

import numpy as np
import pandas as pd

from models import ridge

MIN_OOS_PREDICTIONS = 100


def design(feats: pd.DataFrame, h: int, cfg: dict) -> pd.DataFrame:
    cols = cfg["features"]["direction_features"]
    X = feats.reindex(columns=cols).astype(float).copy()
    X["dir__carry"] = X["dir__carry"] * h / 252.0
    return X


def walk_forward(X, y, cfg: dict, h: int = 1) -> np.ndarray:
    """OOS predictions: refit every N bd on rows whose target is fully observed (t + h <= refit origin)."""
    d = cfg["model"]["direction"]
    X, y = np.asarray(X, float), np.asarray(y, float)
    n, step = len(y), int(d["walk_forward_refit_every_bd"])
    start = int(cfg["model"]["vol"]["train_min_obs"])
    pred = np.full(n, np.nan)
    for r in range(start, n, step):
        m = ridge.fit(X[: r - h + 1], y[: r - h + 1], d["ridge_alpha"])
        if m is not None:
            pred[r : r + step] = ridge.predict(m, X[r : r + step])
    return pred


def fit_gate(X, y, cfg, h: int = 1) -> dict:
    """X, y = pre-test rows only (caller drops the test period). OOS R2 is versus the zero forecast (the mu=0 fallback)."""
    d = cfg["model"]["direction"]
    y = np.asarray(y, float)
    pred = walk_forward(X, y, cfg, h)
    ok = np.isfinite(pred) & np.isfinite(y)
    n = int(ok.sum())
    if n < MIN_OOS_PREDICTIONS:
        return {"gate_on": False, "oos_r2": None, "hit_rate": None, "n_oos": n, "mu_model": None}
    p, t = pred[ok], y[ok]
    oos_r2 = float(1 - np.sum((t - p) ** 2) / np.sum(t**2))
    nz = t != 0
    hit = float(np.mean(np.sign(p[nz]) == np.sign(t[nz]))) if nz.any() else 0.0
    gate_on = bool(oos_r2 > d["gate_min_oos_r2"] and hit > d["gate_min_hit_rate"])
    m = ridge.fit(X, y, d["ridge_alpha"]) if gate_on else None
    return {"gate_on": gate_on, "oos_r2": oos_r2, "hit_rate": hit, "n_oos": n, "mu_model": m}
