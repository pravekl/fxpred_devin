import json

import duckdb
import numpy as np
import pandas as pd
import pytest

import v3config
from models import synthetic
from pipeline import api, run, trace

CFG = v3config.load()
PAIRS = list(CFG["model"]["pairs"])


@pytest.fixture(scope="module")
def world():
    frames, events = {}, []
    for i, pair in enumerate(PAIRS):
        f, ev = synthetic.make(pair, n=2600, seed=10 + i, cfg=CFG)
        frames[pair] = f
        events.append(ev)
    ev = pd.concat(events).drop_duplicates(["date", "event", "currency"]).reset_index(drop=True)
    ev.loc[0, "source_url"] = None
    mp = pytest.MonkeyPatch()
    mp.setattr(api, "_fb", lambda: synthetic.stub_module(frames))
    con = duckdb.connect(":memory:")
    con.register("ev_df", ev)
    con.execute("CREATE TABLE events AS SELECT * FROM ev_df")
    fx = pd.concat([pd.DataFrame({"date": f.index, "pair": p, "rate": f["spot"].to_numpy(), "provider": "synthetic"})
                    for p, f in frames.items()])
    con.register("fx_df", fx)
    con.execute("CREATE TABLE fx_rates AS SELECT * FROM fx_df")
    yield frames, con
    mp.undo()


@pytest.fixture(scope="module")
def bundle(world):
    frames, con = world
    return api.get_forecast("USDGBP", as_of=frames["USDGBP"].index[-30], con=con, cfg=CFG)


def test_bundle_shape(bundle):
    days = bundle["days"]
    assert [d["h"] for d in days] == list(range(1, 66))
    assert {d["h"] for d in days if d["fitted"]} == set(CFG["model"]["fitted_horizons"])
    for d in days:
        assert d["lo95"] < d["lo80"] < d["p50"] < d["hi80"] < d["hi95"]
        assert 0 <= d["p_improve"] <= 1 and 0 < d["normal_drop95"] < 1
    assert days[64]["sigma"] > days[0]["sigma"]
    assert sum(d["high_sigma_day"] for d in days) < 40
    assert set(bundle["gate"]) == {str(h) for h in CFG["model"]["fitted_horizons"]}
    assert bundle["calibration_window"]["n"] == CFG["model"]["calibration"]["window_bd"]
    assert bundle["events"] and all(pd.Timestamp(e["date"]) > pd.Timestamp(bundle["spot_date"]) for e in bundle["events"])
    json.dumps(bundle)


def test_trace_replay_identical(bundle):
    tr = json.loads(json.dumps(trace.make_trace(bundle)))
    out = trace.replay(tr)
    assert out["identical"] and out["feats_hash_ok"]
    assert out["bundle"] == bundle


def test_forecast_unchanged_when_data_after_origin_is_perturbed(world, bundle):
    frames, con = world
    f = frames["USDGBP"]
    origin = f.index[-30]
    noisy = f.copy()
    after = noisy.index > origin
    noisy.loc[after] = noisy.loc[after] * (1 + np.random.default_rng(0).normal(0, 0.05, noisy.loc[after].shape))
    mp = pytest.MonkeyPatch()
    mp.setattr(api, "_fb", lambda: synthetic.stub_module({**frames, "USDGBP": noisy}))
    try:
        b2 = api.get_forecast("USDGBP", as_of=origin, con=con, cfg=CFG)
    finally:
        mp.undo()
    assert b2["days"] == bundle["days"] and b2["coverage_monitor"] == bundle["coverage_monitor"]


def test_ngn_calibration_post_unification_only(world):
    frames, con = world
    b = api.get_forecast("NGNGBP", con=con, vol_kind="ewma", cfg=CFG)
    cw = b["calibration_window"]
    assert cw["post_unification_only"] and pd.Timestamp(cw["start"]) >= api.unification_date(CFG)
    assert cw["n"] >= CFG["model"]["calibration"]["ngn_min_window_bd"] and cw["sufficient"]


def test_run_daily_writes_and_scores(world):
    frames, con = world
    d1 = frames["USDGBP"].index[-3]
    run.run_daily(con=con, as_of=d1, models=("ewma",))
    n_f = con.execute("SELECT count(*) FROM forecasts").fetchone()[0]
    assert n_f == len(PAIRS) * CFG["model"]["max_horizon_bd"]
    run.run_daily(con=con, as_of=frames["USDGBP"].index[-1], models=("ewma",))
    s = con.execute("SELECT * FROM scores WHERE h <= 2").df()
    assert len(s) == 2 * len(PAIRS) and s["in95"].dtype == bool
    b = api.get_forecast("USDGBP", con=con, vol_kind="ewma", cfg=CFG)
    assert b["coverage_monitor"]["n"] == 1  # from the warehouse scores table (h=1 only)
