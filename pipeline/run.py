"""Daily job: score matured forecasts, then write today's forecasts for every pair x model.

Weekly recalibration: conformal quantiles are frozen at the latest `calibration.recalibrate_weekday` (see
pipeline.api.recal_anchor), so they change once a week; mu/sigma are refreshed daily.
Coverage monitor: rolling 95% hit rate of the last `coverage_monitor.window` scored 1-day forecasts per pair x model.
"""
from __future__ import annotations

import pandas as pd

import v3config
from connectors._db import connect, upsert
from pipeline import api

MODELS = ("harx", "har", "ewma")
FORECAST_COLS = ["origin", "pair", "h", "target_date", "model", "mu", "sigma", "p50", "lo95", "hi95", "lo80", "hi80",
                 "p_improve", "gate_on"]


def forecast_rows(bundle: dict) -> pd.DataFrame:
    rows = [{"origin": pd.Timestamp(bundle["spot_date"]), "pair": bundle["pair"], "h": d["h"],
             "target_date": pd.Timestamp(d["date"]), "model": bundle["model"],
             **{k: d[k] for k in FORECAST_COLS[5:]}} for d in bundle["days"]]
    return pd.DataFrame(rows, columns=FORECAST_COLS)


def score(con, as_of=None) -> int:
    """Score every stored forecast whose target date has a realised fx rate and is not yet scored."""
    try:
        f = con.execute(
            "SELECT f.origin, f.pair, f.h, f.model, f.target_date, f.lo95, f.hi95, f.lo80, f.hi80 FROM forecasts f "
            "LEFT JOIN scores s USING (origin, pair, h, model) WHERE s.origin IS NULL").df()
    except Exception:  # noqa: BLE001 - scores table not created yet
        try:
            f = con.execute("SELECT origin, pair, h, model, target_date, lo95, hi95, lo80, hi80 FROM forecasts").df()
        except Exception:  # noqa: BLE001 - nothing stored yet
            return 0
    if f.empty:
        return 0
    fx = con.execute("SELECT date, pair, rate FROM fx_rates").df()
    fx["date"] = pd.to_datetime(fx["date"])
    if as_of is not None:
        fx = fx[fx["date"] <= pd.Timestamp(as_of)]
    f["target_date"] = pd.to_datetime(f["target_date"])
    m = f.merge(fx.rename(columns={"date": "target_date", "rate": "realised"}), on=["target_date", "pair"])
    if m.empty:
        return 0
    m["in95"] = (m["lo95"] <= m["realised"]) & (m["realised"] <= m["hi95"])
    m["in80"] = (m["lo80"] <= m["realised"]) & (m["realised"] <= m["hi80"])
    return upsert(con, "scores", m[["origin", "pair", "h", "model", "realised", "in95", "in80"]],
                  ["origin", "pair", "h", "model"])


def run_daily(con=None, as_of=None, models=MODELS) -> None:
    cfg = v3config.load()
    con = con or connect()
    n_scored = score(con, as_of)
    print(f"scored {n_scored} forecasts")
    for pair in cfg["model"]["pairs"]:
        for kind in models:
            try:
                b = api.get_forecast(pair, as_of=as_of, con=con, vol_kind=kind, cfg=cfg)
            except Exception as exc:  # noqa: BLE001 - one pair/model failing must not stop the rest
                print(f"{pair} {kind}: error {type(exc).__name__}: {exc}")
                continue
            upsert(con, "forecasts", forecast_rows(b), ["origin", "pair", "h", "model"])
            cm = b["coverage_monitor"]
            print(f"{pair} {kind}: origin {b['spot_date']} rolling95={cm['rolling95']} n={cm['n']} flag={cm['flag']}")


if __name__ == "__main__":
    run_daily()
