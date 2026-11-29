"""Forecast bundle for one pair (docs/v3_contracts.md, "Bundle").

Per fitted horizon h, on a walk-forward path of origins c (models refit every REFIT_EVERY_BD bd on rows whose
targets are complete by the refit date, i.e. t + h <= refit origin <= c):
  sigma_c  vol model (ewma | har | harx), mu_c gated direction ridge (0 when the gate is OFF),
  z_c = (y_ret_c - mu_c) / sigma_c.
Calibration (weekly): z over the last window_bd origins whose outcome is known at the latest recalibration weekday
(NGN: post-unification origins only), finite-sample quantiles per h <= per_h_max, pooled across h >= pooled_from_h beyond.
Forecast at origin T: P50 = S exp(mu), bounds = S exp(mu + q sigma), P(improve) = share of z above -mu/sigma.
All computation below `compute_bundle` uses only the inputs dict, so a trace can replay it without the warehouse.
"""
from __future__ import annotations

import hashlib
import json
from collections import OrderedDict

import numpy as np
import pandas as pd

import v3config
from models import conformal, direction, ridge, vol

NGN_UNIFICATION_PLACEHOLDER = "2023-06-14"  # TODO-verify: used only if calibration.ngn_unification_date is null
_CAL = v3config.load()["model"]["calibration"]
REFIT_EVERY_BD = int(_CAL["refit_every_bd"])
PATH_MARGIN_BD = int(_CAL["path_margin_bd"])  # extra origins before the calibration window (rolling coverage fallback)
_CACHE_SIZE = 32
_INPUTS: "OrderedDict[str, dict]" = OrderedDict()  # trace_id -> inputs, used by pipeline.trace.make_trace


def _fb():
    import features.build as fb  # G1

    return fb


# ---------------------------------------------------------------- helpers
def _f(x):
    if x is None:
        return None
    x = float(x)
    return x if np.isfinite(x) else None


def _s(x):
    return None if x is None or (isinstance(x, float) and x != x) else str(x)


def unification_date(cfg) -> pd.Timestamp:
    d = cfg["model"]["calibration"].get("ngn_unification_date") or NGN_UNIFICATION_PLACEHOLDER
    return pd.Timestamp(d)


def test_start_pos(dates: pd.DatetimeIndex, pair: str, cfg) -> int:
    """First position of the evaluation test period: last test_years (NGN: last ngn_test_fraction of post-unification)."""
    ev = cfg["model"]["evaluation"]
    if pair == "NGNGBP":
        u = int(dates.searchsorted(unification_date(cfg)))
        return u + int(np.floor((1 - ev["ngn_test_fraction"]) * (len(dates) - u)))
    return int(dates.searchsorted(dates[-1] - pd.DateOffset(years=ev["test_years"]), side="right"))


def recal_anchor(dates: pd.DatetimeIndex, T: int, cfg) -> int:
    wd = cfg["model"]["calibration"]["recalibrate_weekday"]
    for p in range(T, max(T - 7, -1), -1):
        if dates[p].weekday() == wd:
            return p
    return T


def feats_hash(feats: pd.DataFrame) -> str:
    h = hashlib.sha256(pd.util.hash_pandas_object(feats, index=True).to_numpy().tobytes())
    h.update(",".join(map(str, feats.columns)).encode())
    return h.hexdigest()[:16]


# ---------------------------------------------------------------- per-horizon walk-forward path
def horizon_path(feats, events, pair, h, kind, cfg, groups=None, start=0, end=None, gate=None, test_start=None):
    """mu, sigma, z arrays over positions (NaN outside [start, end]) plus the fit description at `end`."""
    fb = _fb()
    n = len(feats)
    end = n - 1 if end is None else end
    y_ret = fb.targets(feats["spot"], h)["y_ret"].to_numpy(float)
    y_lv = fb.targets(feats["spot"], h)["y_logvol"].to_numpy(float)
    cols = vol.columns_for(kind, cfg, groups)
    src = feats
    if kind == "ewma":
        src = feats.assign(**{vol.EWMA_COL: vol.ewma_daily_var(feats["logret"], cfg["model"]["vol"]["ewma_lambda"])})
    if any(c.startswith("event__") for c in cols):
        src = feats.join(fb.event_features(feats.index, events, pair, h, cfg)[cfg["features"]["groups"]["event"]])
    Xv = src.reindex(columns=cols).to_numpy(float)
    Xd = direction.design(feats, h, cfg).to_numpy(float)
    if gate is None:
        ts = test_start_pos(feats.index[: end + 1], pair, cfg) if test_start is None else test_start
        gate = direction.fit_gate(Xd[: max(ts - h, 0)], y_ret[: max(ts - h, 0)], cfg, h=h)
    min_obs = int(cfg["model"]["vol"]["train_min_obs"])
    dalpha = cfg["model"]["direction"]["ridge_alpha"]
    mu, sigma = np.full(n, np.nan), np.full(n, np.nan)
    desc = None
    for r in range(end, start - REFIT_EVERY_BD, -REFIT_EVERY_BD):
        lo, hi = max(r, start), min(r + REFIT_EVERY_BD, end + 1)
        if r < 0 or r - h + 1 < min_obs or lo >= hi:
            continue
        m = vol.fit(kind, Xv[: r - h + 1], y_lv[: r - h + 1], cfg)
        sigma[lo:hi] = vol.predict_sigma(m, Xv[lo:hi], h)
        if gate["gate_on"]:
            dm = ridge.fit(Xd[: r - h + 1], y_ret[: r - h + 1], dalpha)
            mu[lo:hi] = ridge.predict(dm, Xd[lo:hi]) if dm is not None else 0.0
        else:
            mu[lo:hi] = 0.0
        if r == end:
            desc = vol.describe(m, cols, Xv[end : end + 1], cfg)
    sigma = np.where(sigma > 1e-10, sigma, np.nan)
    z = (y_ret - mu) / sigma
    return {"h": h, "mu": mu, "sigma": sigma, "z": z, "y_ret": y_ret, "gate": gate, "desc": desc, "cols": cols}


def calib_positions(dates, anchor, h, cfg, pair, start=0) -> np.ndarray:
    c = cfg["model"]["calibration"]
    hi = anchor - h
    lo = max(hi - c["window_bd"] + 1, start)
    if pair == "NGNGBP":
        lo = max(lo, int(dates.searchsorted(unification_date(cfg))))
    return np.arange(lo, hi + 1) if hi >= lo else np.array([], int)


# ---------------------------------------------------------------- bundle
def _interp_days(fit: dict, H: list[int], max_h: int) -> list[dict]:
    """Fill h=1..max_h: mu linear in h, sigma (and q, normal_drop95) linear in sqrt(h); others from the lower fitted h."""
    out = []
    for h in range(1, max_h + 1):
        if h in fit:
            out.append(dict(fit[h], h=h, fitted=True))
            continue
        h1 = max(x for x in H if x < h)
        h2 = min(x for x in H if x > h)
        a, b = fit[h1], fit[h2]
        w = (h - h1) / (h2 - h1)
        ws = (np.sqrt(h) - np.sqrt(h1)) / (np.sqrt(h2) - np.sqrt(h1))
        d = dict(a, h=h, fitted=False, mu=a["mu"] + w * (b["mu"] - a["mu"]))
        for k in ("sigma", "normal_drop95", "q025", "q975", "q10", "q90"):
            d[k] = a[k] + ws * (b[k] - a[k])
        out.append(d)
    return out


def compute_bundle(inputs: dict, cfg: dict, vol_kind: str = "harx", groups=None) -> tuple[dict, dict]:
    """Pure function of inputs (feature frame, events, freshness, scores) -> (bundle, details)."""
    m = cfg["model"]
    pair, feats, events = inputs["pair"], inputs["feats"], inputs["events"]
    dates = feats.index
    T = len(feats) - 1
    S = float(feats["spot"].iloc[-1])
    H = sorted(m["fitted_horizons"])
    max_h = int(m["max_horizon_bd"])
    W = int(m["calibration"]["window_bd"])
    start = max(0, T - (W + max(H) + PATH_MARGIN_BD))
    anchor = recal_anchor(dates, T, cfg)
    ts = test_start_pos(dates, pair, cfg)

    paths = {h: horizon_path(feats, events, pair, h, vol_kind, cfg, groups, start=start, test_start=ts) for h in H}
    z_by_h = {h: paths[h]["z"][calib_positions(dates, anchor, h, cfg, pair, start)] for h in H}
    z_by_h = {h: z[np.isfinite(z)] for h, z in z_by_h.items()}
    zs = conformal.samples(z_by_h, cfg)
    q = conformal.calibrate(z_by_h, cfg)

    nd_win = int(m["plan"]["normal_drop_window_bd"])
    fit = {}
    for h in H:
        p, qh = paths[h], q[h]
        mu, sg = float(p["mu"][T]), float(p["sigma"][T])
        past = slice(max(T - nd_win + 1, 0), T + 1)
        drops = 1 - np.exp(p["mu"][past] + qh["q025"] * p["sigma"][past])
        fit[h] = {
            "mu": mu, "sigma": sg, "q025": qh["q025"], "q975": qh["q975"], "q10": qh["q10"], "q90": qh["q90"],
            "z": zs[h], "gate_on": bool(p["gate"]["gate_on"]), "hit_rate": p["gate"]["hit_rate"],
            "normal_drop95": float(np.nanmedian(drops)) if np.isfinite(drops).any() else np.nan,
        }

    day_sig = daily_sigma(paths, H, max_h)  # (n, max_h): per-day sigma implied by the fitted sigma_h curve
    lb = int(m["plan"]["high_sigma_lookback_bd"])
    past = day_sig[max(T - lb, 0) : T]
    thr = float(np.nanquantile(past, m["plan"]["high_sigma_quantile"])) if np.isfinite(past).any() else np.inf
    days = []
    for d in _interp_days(fit, H, max_h):
        mu, sg = d["mu"], d["sigma"]
        day_sigma = day_sig[T, d["h"] - 1]
        days.append({
            "h": d["h"], "date": (dates[T] + pd.offsets.BDay(d["h"])).date().isoformat(), "fitted": d["fitted"],
            "mu": _f(mu), "sigma": _f(sg), "p50": _f(S * np.exp(mu)),
            "lo95": _f(S * np.exp(mu + d["q025"] * sg)), "hi95": _f(S * np.exp(mu + d["q975"] * sg)),
            "lo80": _f(S * np.exp(mu + d["q10"] * sg)), "hi80": _f(S * np.exp(mu + d["q90"] * sg)),
            "p_improve": _f(conformal.p_improve(d["z"], mu, sg)), "gate_on": d["gate_on"], "hit_rate": _f(d["hit_rate"]),
            "normal_drop95": _f(d["normal_drop95"]), "high_sigma_day": bool(day_sigma > thr),
        })

    y_p90 = None
    if T >= 1 and np.isfinite(paths[1]["sigma"][T - 1]):
        y_p90 = _f(feats["spot"].iloc[-2] * np.exp(paths[1]["mu"][T - 1] + q[1]["q90"] * paths[1]["sigma"][T - 1]))

    cw = calib_positions(dates, anchor, 1, cfg, pair, start)
    ngn_min = int(m["calibration"]["ngn_min_window_bd"])
    end_date = dates[T] + pd.offsets.BDay(max_h)
    ev = events[(pd.to_datetime(events["date"]) > dates[T]) & (pd.to_datetime(events["date"]) <= end_date)]
    ccys = {m["pairs"][pair]["currency"], m["home"]["currency"], "USD"}
    ev = ev[ev["currency"].isin(ccys)].sort_values(["date", "event"])
    desc10 = paths[10]["desc"] if 10 in paths else None

    bundle = {
        "pair": pair, "as_of": inputs["as_of"], "spot": _f(S), "spot_date": dates[T].date().isoformat(),
        "model": vol_kind, "groups": sorted(vol.groups_for(vol_kind, cfg, groups)), "config_hash": v3config.config_hash(cfg),
        "days": days,
        "yesterday_p90_1d": y_p90,
        "contributions": {k: _f(v) for k, v in (desc10 or {}).get("contributions", {}).items()},
        "gate": {str(h): {"gate_on": bool(paths[h]["gate"]["gate_on"]), "oos_r2": _f(paths[h]["gate"]["oos_r2"]),
                          "hit_rate": _f(paths[h]["gate"]["hit_rate"])} for h in H},
        "events": [{"date": pd.Timestamp(r.date).date().isoformat(), "event": _s(r.event), "event_type": _s(r.event_type),
                    "currency": _s(r.currency), "source_url": _s(r.source_url)} for r in ev.itertuples()],
        "coverage_monitor": coverage_monitor(paths[1], dates, T, cfg, pair, start, inputs.get("scores95")),
        "calibration_window": {
            "start": dates[cw[0]].date().isoformat() if len(cw) else None,
            "end": dates[cw[-1]].date().isoformat() if len(cw) else None,
            "n": int(len(z_by_h[1])), "post_unification_only": pair == "NGNGBP",
            "anchor": dates[anchor].date().isoformat(),
            "sufficient": pair != "NGNGBP" or len(z_by_h[1]) >= ngn_min,
        },
        "freshness": inputs.get("freshness", []),
    }
    details = {
        "q": {str(h): {k: _f(v) for k, v in q[h].items()} for h in H},
        "coefficients": {str(h): {k: _f(v) for k, v in (paths[h]["desc"] or {}).get("coefficients", {}).items()} for h in H},
        "feats_hash": feats_hash(feats),
    }
    return bundle, details


def daily_sigma(paths: dict, H: list[int], max_h: int) -> np.ndarray:
    """Per-day sigma for future day k at every origin: sqrt((sigma_h2^2 - sigma_h1^2) / (h2 - h1)) for k in (h1, h2],
    between consecutive fitted horizons (sigma_0 = 0). Compared with the same quantity over the trailing year
    (pooled over k), so the high-sigma threshold is like-for-like across horizons."""
    n = len(paths[H[0]]["sigma"])
    out = np.full((n, max_h), np.nan)
    prev_h, prev_v = 0, np.zeros(n)
    for h in H:
        v = paths[h]["sigma"] ** 2
        out[:, prev_h:h] = np.sqrt(np.clip((v - prev_v) / (h - prev_h), 0, None))[:, None]
        prev_h, prev_v = h, v
    return out


def coverage_monitor(p1: dict, dates, T, cfg, pair, start, scores95=None) -> dict:
    """Rolling 95% coverage of the last `window` scored 1-day forecasts. Uses the warehouse `scores` table when given,
    else walk-forward on the path (each origin's quantiles from the window_bd z values before it)."""
    cm = cfg["model"]["calibration"]["coverage_monitor"]
    win = int(cm["window"])
    if scores95 is not None and len(scores95):
        hits = [bool(x) for x in scores95[-win:]]
    else:
        hits = []
        for c in range(max(T - win, start + 1), T):
            if not np.isfinite(p1["z"][c]):
                continue
            pos = calib_positions(dates, c, 1, cfg, pair, start)
            zc = p1["z"][pos]
            zc = zc[np.isfinite(zc)]
            if len(zc) < 50:
                continue
            qc = conformal.quantiles(zc, cfg)
            hits.append(bool(qc["q025"] <= p1["z"][c] <= qc["q975"]))
    n = len(hits)
    r = float(np.mean(hits)) if n else None
    return {"rolling95": r, "n": n, "flag": bool(n >= win and (r < cm["low"] or r > cm["high"]))}


# ---------------------------------------------------------------- warehouse I/O
def _read(con, sql, params=()):
    try:
        return con.execute(sql, list(params)).df()
    except Exception:  # noqa: BLE001 - table missing in a partial warehouse
        return pd.DataFrame()


def load_inputs(pair: str, as_of=None, con=None, cfg=None, vol_kind: str = "harx") -> dict:
    cfg = cfg or v3config.load()
    feats = _fb().build_features(pair, con=con, cfg=cfg).sort_index().astype(float)
    if as_of is not None:
        feats = feats[feats.index <= pd.Timestamp(as_of)]
    events = _read(con, "SELECT date, event, event_type, currency, source_url FROM events") if con is not None else pd.DataFrame()
    if events.empty:
        events = pd.DataFrame(columns=["date", "event", "event_type", "currency", "source_url"])
    fresh = _read(con, "SELECT source, max(last_data_date) AS last_data_date, arg_max(status, run_at) AS status, "
                       "max(run_at) AS run_at FROM source_health GROUP BY source ORDER BY source") if con is not None else pd.DataFrame()
    freshness = [{"source": r.source, "last_data_date": None if pd.isna(r.last_data_date) else str(pd.Timestamp(r.last_data_date).date()),
                  "status": r.status, "run_at": None if pd.isna(r.run_at) else str(r.run_at)} for r in fresh.itertuples()]
    sc = _read(con, "SELECT in95 FROM scores WHERE pair = ? AND model = ? AND h = 1 AND origin < ? ORDER BY origin",
               [pair, vol_kind, feats.index[-1]]) if con is not None else pd.DataFrame()
    return {"pair": pair, "as_of": (pd.Timestamp(as_of) if as_of is not None else feats.index[-1]).date().isoformat(),
            "feats": feats, "events": events, "freshness": freshness,
            "scores95": sc["in95"].astype(bool).tolist() if len(sc) else None}


def _trace_id(bundle: dict, details: dict) -> str:
    key = json.dumps([bundle["pair"], bundle["as_of"], bundle["model"], bundle["groups"], bundle["config_hash"],
                      details["feats_hash"]])
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def get_forecast(pair, as_of=None, con=None, groups=None, vol_kind="harx", cfg=None) -> dict:
    cfg = cfg or v3config.load()
    own = con is None
    if own:
        import duckdb

        from connectors._db import DB_PATH

        con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        inputs = load_inputs(pair, as_of, con, cfg, vol_kind)
    finally:
        if own:
            con.close()
    bundle, details = compute_bundle(inputs, cfg, vol_kind, groups)
    bundle["trace_id"] = _trace_id(bundle, details)
    _INPUTS[bundle["trace_id"]] = {"inputs": inputs, "cfg": cfg, "groups": groups, "details": details}
    while len(_INPUTS) > _CACHE_SIZE:
        _INPUTS.popitem(last=False)
    return bundle
