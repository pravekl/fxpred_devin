import numpy as np
import pandas as pd
import pytest

import v3config
from models import conformal, direction, synthetic, vol
from pipeline import api

CFG = v3config.load()


@pytest.fixture(scope="module")
def synth(monkeypatch_module):
    f, ev = synthetic.make("USDGBP", n=3000, seed=1, cfg=CFG)
    monkeypatch_module.setattr(api, "_fb", lambda: synthetic.stub_module({"USDGBP": f}))
    return f, ev


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


def test_fs_quantile_finite_sample_correction():
    z = np.arange(1, 101, dtype=float)  # n=100
    assert conformal.fs_quantile(z, 0.975) == 99.0  # ceil(101*0.975)=99
    assert conformal.fs_quantile(z, 0.025) == 2.0  # floor(101*0.025)=2
    assert conformal.fs_quantile(z[:10], 0.975) == 10.0  # clipped to n


def test_calibrate_pools_long_horizons():
    rng = np.random.default_rng(0)
    z = {h: rng.normal(size=300) for h in [1, 10, 20, 25, 65]}
    q = conformal.calibrate(z, CFG)
    assert q[25] == q[65] and q[25]["n"] == 4 * 300  # pooled over h >= 10
    assert q[1]["n"] == 300 and q[1]["q025"] < q[1]["q10"] < 0 < q[1]["q90"] < q[1]["q975"]


def _rolling_coverage(path, h, first):
    W = CFG["model"]["calibration"]["window_bd"]
    hit95, hit80 = [], []
    for c in range(first, len(path["z"]) - h):
        zc = path["z"][max(c - h - W + 1, 0) : c - h + 1]
        zc = zc[np.isfinite(zc)]
        if len(zc) < W or not np.isfinite(path["z"][c]):
            continue
        q = conformal.quantiles(zc, CFG)
        hit95.append(q["q025"] <= path["z"][c] <= q["q975"])
        hit80.append(q["q10"] <= path["z"][c] <= q["q90"])
    return np.mean(hit95), np.mean(hit80), len(hit95)


@pytest.mark.parametrize("kind,h", [("harx", 1), ("harx", 10), ("ewma", 5)])
def test_conformal_coverage_on_synthetic_garch(synth, kind, h):
    f, ev = synth
    p = api.horizon_path(f, ev, "USDGBP", h, kind, CFG, start=550)
    c95, c80, n = _rolling_coverage(p, h, first=1100)
    assert n > 1500
    assert 0.92 <= c95 <= 0.98, c95
    assert 0.75 <= c80 <= 0.85, c80


def test_direction_gate_off_on_pure_noise():
    rng = np.random.default_rng(3)
    X = rng.normal(size=(2500, 5))
    y = rng.normal(scale=0.01, size=2500)
    g = direction.fit_gate(X, y, CFG, h=10)
    assert g["gate_on"] is False and g["mu_model"] is None
    assert g["hit_rate"] is not None


def test_direction_gate_on_with_real_signal():
    rng = np.random.default_rng(4)
    X = rng.normal(size=(2500, 5))
    y = 0.01 * X[:, 1] + rng.normal(scale=0.01, size=2500)
    g = direction.fit_gate(X, y, CFG, h=1)
    assert g["gate_on"] and g["oos_r2"] > 0 and g["hit_rate"] > 0.52


def test_vol_fit_predict_groups_and_contributions(synth):
    f, ev = synth
    h = 10
    tg = synthetic.targets(f["spot"], h)
    X = f.join(synthetic.event_features(f.index, ev, "USDGBP", h, CFG))
    s_harx, info = vol.fit_predict("harx", X.iloc[:-h], tg["y_logvol"].iloc[:-h], X.iloc[[-1]], CFG, h=h)
    assert s_harx > 0 and set(info["contributions"]) == {"har", "stress", "event", "gpr", "rate"}
    s_drop, info2 = vol.fit_predict("harx", X.iloc[:-h], tg["y_logvol"].iloc[:-h], X.iloc[[-1]], CFG,
                                    groups=["har", "stress"], h=h)
    assert set(info2["contributions"]) == {"har", "stress"} and s_drop != s_harx
    _, info3 = vol.fit_predict("har", X.iloc[:-h], tg["y_logvol"].iloc[:-h], X.iloc[[-1]], CFG, h=h)
    assert set(info3["coefficients"]) == set(CFG["features"]["groups"]["har"])
    X["ewma__var"] = vol.ewma_daily_var(f["logret"], CFG["model"]["vol"]["ewma_lambda"])
    s_e, _ = vol.fit_predict("ewma", X.iloc[:-h], None, X.iloc[[-1]], CFG, h=h)
    assert s_e == pytest.approx(np.sqrt(h * X["ewma__var"].iloc[-1]))


def test_calibration_path_has_no_lookahead(synth):
    """mu/sigma/z inputs at origin c are identical when everything after c is removed."""
    f, ev = synth
    c, h = 2400, 5
    full = api.horizon_path(f, ev, "USDGBP", h, "harx", CFG, start=c - 20, end=c)
    cut = api.horizon_path(f.iloc[: c + 1], ev, "USDGBP", h, "harx", CFG, start=c - 20, end=c)
    sl = slice(c - 20, c + 1)
    np.testing.assert_array_equal(full["sigma"][sl], cut["sigma"][sl])
    np.testing.assert_array_equal(full["mu"][sl], cut["mu"][sl])
