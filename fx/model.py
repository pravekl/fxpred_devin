"""Random-walk forecast with EWMA volatility bands that widen on event days."""
from __future__ import annotations

import numpy as np
import pandas as pd

Z80 = 1.2816


def _to_index(dates) -> pd.DatetimeIndex:
    if dates is None or len(dates) == 0:
        return pd.DatetimeIndex([])
    return pd.DatetimeIndex(pd.to_datetime(list(dates))).normalize()


def _log_returns(s: pd.Series) -> pd.Series:
    return np.log(s.astype(float)).diff().dropna()


def _ewma_var(r: pd.Series, lam: float) -> pd.Series:
    """EWMA of squared log returns; the value at t uses returns up to and including t."""
    return (r**2).ewm(alpha=1 - lam, adjust=False).mean()


def forecast_bands(s: pd.Series, event_dates=(), horizon_days: int = 90,
                   lam: float = 0.94, event_mult: float = 1.5) -> pd.DataFrame:
    s = s.dropna().sort_index()
    if len(s) < 3:
        raise ValueError("need at least 3 observations")
    spot = float(s.iloc[-1])
    last = pd.Timestamp(s.index[-1]).normalize()
    var = float(_ewma_var(_log_returns(s), lam).iloc[-1])

    idx = pd.bdate_range(last + pd.offsets.BDay(1), last + pd.Timedelta(days=horizon_days))
    daily = np.full(len(idx), var)
    daily[idx.isin(_to_index(event_dates))] *= event_mult**2
    cum_sd = np.sqrt(np.cumsum(daily))

    return pd.DataFrame(
        {"p10": spot * np.exp(-Z80 * cum_sd), "p50": spot, "p90": spot * np.exp(Z80 * cum_sd)},
        index=pd.DatetimeIndex(idx, name="date"),
    )


def coverage(s: pd.Series, h: int = 10, test_days: int = 500, lam: float = 0.94) -> float:
    s = s.dropna().sort_index()
    logp = np.log(s.astype(float))
    var = _ewma_var(logp.diff().dropna(), lam).reindex(s.index).to_numpy()
    lp = logp.to_numpy()
    n = len(lp)
    last_origin = n - 1 - h
    first_origin = max(1, last_origin - test_days + 1)
    if last_origin < first_origin:
        raise ValueError("not enough data for backtest")
    t = np.arange(first_origin, last_origin + 1)
    move = lp[t + h] - lp[t]
    band = Z80 * np.sqrt(var[t] * h)
    return float(np.mean(np.abs(move) <= band))


def estimate_event_mult(s: pd.Series, past_event_dates) -> float:
    r = _log_returns(s.dropna().sort_index()).abs()
    r.index = r.index.normalize()
    ev = _to_index(past_event_dates)
    is_event = r.index.isin(ev)
    if is_event.sum() < 10:
        return 1.0
    ratio = r[is_event].mean() / r[~is_event].mean()
    return float(np.clip(ratio, 1.0, 3.0))


def weekly_ranges(bands: pd.DataFrame) -> pd.DataFrame:
    idx = bands.index.normalize()
    week_start = idx - pd.to_timedelta(idx.day_of_week, unit="D")
    g = bands.groupby(week_start)
    out = pd.DataFrame({"low": g["p10"].min(), "high": g["p90"].max(), "mid": g["p50"].mean()})
    out.index.name = "week_start"
    return out.reset_index()
