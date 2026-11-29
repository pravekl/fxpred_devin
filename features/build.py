"""Per-pair feature matrix, event counts and targets (contract: docs/v3_contracts.md, G1).

Every source value is joined as-of its *availability* date: date + lag (features.yaml `sources`),
so a feature at origin t only uses rows with availability <= t.
"""
from __future__ import annotations

from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

import v3config

ROOT = Path(__file__).resolve().parent.parent
FEATURES_DIR = ROOT / "data" / "features"

# Proposed yaml keys (see config_proposals): features.rv_floor, features.gpr_change_window, features.gpr_country_codes
RV_FLOOR = 1e-6  # RV of exactly 0 (pegged days) would give log(0) = -inf
GPR_CHANGE_WINDOW = 20
GPR_COUNTRY = {"US": "USA", "GB": "GBR", "IN": "IND", "NG": "NGA"}
CHG_WINDOW = 5  # the "_chg5" suffix in features.yaml


def _cfg(cfg):
    return cfg or v3config.load()


def _connect(con):
    if con is not None:
        return con
    from connectors._db import DB_PATH
    return duckdb.connect(str(DB_PATH), read_only=True)


def _query(con, sql: str, params=None) -> pd.DataFrame:
    try:
        return con.execute(sql, params or []).df()
    except duckdb.CatalogException:  # table not in warehouse yet
        return pd.DataFrame()


def available_date(dates, source: str, cfg=None, series: str | None = None) -> pd.Series:
    """Date from which a row dated `dates` may be used, per features.yaml `sources.<source>`."""
    spec = _cfg(cfg)["features"]["sources"][source]
    d = pd.to_datetime(pd.Series(dates)).dt.normalize()
    if "lag_days" in spec:
        return d + pd.Timedelta(days=int(spec["lag_days"]))
    lag = int((spec.get("series_lag_bd") or {}).get(series, spec["lag_bd"]))
    shifted = np.busday_offset(d.values.astype("datetime64[D]"), lag, roll="backward")
    # max() keeps weekend rows with lag 0 from becoming visible on the preceding Friday
    return pd.Series(np.maximum(pd.to_datetime(shifted).values, d.values), index=d.index)


def asof(index: pd.DatetimeIndex, df: pd.DataFrame, source: str, cfg=None, series: str | None = None) -> pd.Series:
    """Last value (by date) of df[date, value] whose availability date is <= each t in index."""
    if df.empty:
        return pd.Series(np.nan, index=index)
    df = df.dropna(subset=["value"]).copy()
    df["date"] = pd.to_datetime(df["date"])
    df["avail"] = available_date(df["date"], source, cfg, series).values
    df = df.sort_values(["avail", "date"]).drop_duplicates("avail", keep="last")
    df = df.sort_values("avail")
    # a later-available row with an earlier date must not override a newer observation
    df["value"] = df["value"].where(df["date"] >= df["date"].cummax())
    df["value"] = df["value"].ffill()
    left = pd.DataFrame({"t": index})
    out = pd.merge_asof(left, df[["avail", "value"]], left_on="t", right_on="avail", direction="backward")
    return pd.Series(out["value"].values, index=index, dtype=float)


def _logchg(x: pd.Series, k: int) -> pd.Series:
    lx = np.log(x.where(x > 0))
    return lx - lx.shift(k)


def _fx(con, pair: str) -> pd.Series:
    df = _query(con, "SELECT date, rate FROM fx_rates WHERE pair = ? ORDER BY date", [pair])
    if df.empty:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([], name="date"), name="spot")
    s = df.assign(date=pd.to_datetime(df["date"])).dropna().drop_duplicates("date", keep="last").set_index("date")["rate"]
    s = s[(s.index.day_of_week < 5) & (s > 0)].sort_index()
    s.index.name = "date"
    return s.rename("spot").astype(float)


def build_features(pair: str, con=None, cfg=None) -> pd.DataFrame:
    cfg = _cfg(cfg)
    con = _connect(con)
    m, f = cfg["model"], cfg["features"]
    pcfg = m["pairs"][pair]
    country, home = pcfg["country"], m["home"]["country"]

    spot = _fx(con, pair)
    idx = spot.index
    X = pd.DataFrame(index=idx)
    X["spot"] = spot
    X["logret"] = np.log(spot).diff()

    for k in m["vol"]["rv_windows"]:
        rv = np.sqrt((X["logret"] ** 2).rolling(k, min_periods=k).mean())
        X[f"har__log_rv{k}"] = np.log(rv.clip(lower=RV_FLOOR))

    fred = _query(con, "SELECT date, series_id, value FROM fred_series")
    for name, sid in f["fred_ids"].items():
        sub = fred[fred["series_id"] == sid] if not fred.empty else fred
        lvl = asof(idx, sub, "fred_series", cfg, series=sid)
        X[f"stress__{name}"] = lvl
        X[f"stress__{name}_chg{CHG_WINDOW}"] = _logchg(lvl, CHG_WINDOW)

    gprd_df = _query(con, "SELECT date, value FROM gpr_daily WHERE series = 'GPRD'")
    gprd = asof(idx, gprd_df, "gpr_daily", cfg)
    X["gpr__gprd"] = gprd
    X[f"gpr__gprd_chg{CHG_WINDOW}"] = _logchg(gprd, CHG_WINDOW)
    gc = _query(con, "SELECT date, value FROM gpr_country_monthly WHERE country = ?",
                [GPR_COUNTRY.get(country, country)])
    X["gpr__country"] = asof(idx, gc, "gpr_country_monthly", cfg)

    rates = _query(con, "SELECT date, country, rate AS value FROM policy_rates")

    def _rate(c):
        return asof(idx, rates[rates["country"] == c] if not rates.empty else rates, "policy_rates", cfg)

    X["rate__diff"] = _rate(country) - _rate(home)

    X["dir__carry"] = X["rate__diff"] / 100.0
    logs = np.log(spot)
    for w in m["direction"]["momentum_windows"]:
        X[f"dir__mom{w}"] = logs - logs.shift(w)
    X["dir__gpr_chg"] = _logchg(gprd, GPR_CHANGE_WINDOW)
    bw = m["direction"]["brent_change_window"]
    X[f"dir__brent_chg{bw}"] = _logchg(X["stress__brent"], bw) if pcfg["brent_feature"] else 0.0

    expected = ["spot", "logret"] + [c for g in ("har", "stress", "gpr", "rate") for c in f["groups"][g]] \
        + f["direction_features"]
    missing = [c for c in expected if c not in X.columns]
    if missing:
        raise KeyError(f"features.yaml lists columns not built: {missing}")
    return X[expected]


def event_features(index: pd.DatetimeIndex, events: pd.DataFrame, pair: str, h: int, cfg=None) -> pd.DataFrame:
    """Counts of scheduled events (pair currency, GBP or USD) with date in (t, t+h bd]."""
    cfg = _cfg(cfg)
    m = cfg["model"]
    ccys = {m["pairs"][pair]["currency"], m["home"]["currency"], "USD"}
    index = pd.DatetimeIndex(index)
    t = index.values.astype("datetime64[D]")
    end = np.busday_offset(t, h, roll="forward")
    ev = events.copy() if events is not None else pd.DataFrame(columns=["date", "event_type", "currency"])
    ev = ev[ev["currency"].isin(ccys)]
    ev_dates = pd.to_datetime(ev["date"]).values.astype("datetime64[D]")
    out = pd.DataFrame(index=index)
    for col, mask in (("event__count", np.ones(len(ev), bool)),
                      ("event__policy", (ev["event_type"] == "policy_decision").values),
                      ("event__cpi", (ev["event_type"] == "cpi_release").values)):
        d = np.sort(ev_dates[mask])
        out[col] = np.searchsorted(d, end, side="right") - np.searchsorted(d, t, side="right")
    return out


def targets(spot: pd.Series, h: int) -> pd.DataFrame:
    logs = np.log(spot.astype(float))
    lr2 = logs.diff() ** 2
    ss = lr2.rolling(h, min_periods=h).sum().shift(-h)  # sum over (t, t+h]
    with np.errstate(divide="ignore"):
        y_logvol = np.log(np.sqrt(ss))
    return pd.DataFrame({"y_ret": logs.shift(-h) - logs,
                         "y_logvol": y_logvol.replace(-np.inf, np.nan)}, index=spot.index)


def write_all(con=None, cfg=None, out_dir: Path | None = None) -> dict[str, Path]:
    cfg = _cfg(cfg)
    con = _connect(con)
    out_dir = Path(out_dir or FEATURES_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {}
    for pair in cfg["model"]["pairs"]:
        p = out_dir / f"{pair}.parquet"
        build_features(pair, con, cfg).to_parquet(p)
        paths[pair] = p
    return paths
