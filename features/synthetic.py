"""Synthetic warehouse that follows the contract table schemas (for tests and offline development only)."""
from __future__ import annotations

import numpy as np
import pandas as pd

FX_START = {"USDGBP": 0.78, "INRGBP": 0.0095, "NGNGBP": 0.0021}
FX_VOL = {"USDGBP": 0.005, "INRGBP": 0.006, "NGNGBP": 0.004}
POLICY_START = {"US": 2.0, "GB": 1.5, "IN": 6.0, "NG": 12.0}
GPR_COUNTRIES = ["USA", "GBR", "IND", "NGA"]


def _write(con, table: str, df: pd.DataFrame) -> None:
    con.register("_syn", df)
    con.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM _syn")
    con.unregister("_syn")


def _walk(rng, n, start, vol, phi=0.995):
    """start x exp(AR(1)) — a mean-reverting positive level (phi=1 gives a random walk)."""
    x = np.zeros(n)
    e = rng.normal(0, vol, n)
    for i in range(1, n):
        x[i] = phi * x[i - 1] + e[i]
    return start * np.exp(x)


def make_synthetic_warehouse(con, start="2018-01-01", end="2020-12-31", seed=0) -> None:
    rng = np.random.default_rng(seed)
    bd = pd.bdate_range(start, end)
    cal = pd.date_range(start, end)
    months = pd.date_range(pd.Timestamp(start).to_period("M").to_timestamp(), end, freq="MS")
    n = len(bd)

    fx = []
    for pair, s0 in FX_START.items():
        rate = _walk(rng, n, s0, FX_VOL[pair], phi=1.0)
        if pair == "NGNGBP":  # pegged stretches + one devaluation, like the real series
            rate = np.where(rng.random(n) < 0.3, np.nan, rate)
            rate = pd.Series(rate).ffill().bfill().to_numpy(copy=True)
            rate[n // 2:] *= 0.6
        fx.append(pd.DataFrame({"date": bd.date, "pair": pair, "rate": rate, "provider": "SYNTHETIC"}))
    _write(con, "fx_rates", pd.concat(fx, ignore_index=True))

    fred = []
    for sid, s0, vol in (("VIXCLS", 18.0, 0.06), ("DTWEXBGS", 115.0, 0.003), ("DCOILBRENTEU", 65.0, 0.02)):
        v = _walk(rng, n, s0, vol)
        keep = rng.random(n) > 0.03  # holidays / missing prints
        fred.append(pd.DataFrame({"date": bd.date[keep], "series_id": sid, "value": v[keep]}))
    _write(con, "fred_series", pd.concat(fred, ignore_index=True))

    pol = []
    for c, r0 in POLICY_START.items():
        r = np.round(r0 + np.cumsum(np.where(rng.random(len(cal)) < 0.01, rng.choice([-0.25, 0.25], len(cal)), 0)), 2)
        df = pd.DataFrame({"date": cal.date, "country": c, "rate": r, "source": "synthetic"})
        if c == "NG":  # step series: only decision dates
            df = df[df["rate"].diff().fillna(1) != 0]
        elif c in ("GB", "IN"):
            df = df[pd.to_datetime(df["date"]).dt.day_of_week < 5]
        pol.append(df)
    _write(con, "policy_rates", pd.concat(pol, ignore_index=True))

    _write(con, "gpr_daily", pd.DataFrame({"date": cal.date, "series": "GPRD",
                                           "value": _walk(rng, len(cal), 100.0, 0.08)}))
    _write(con, "gpr_country_monthly", pd.concat(
        [pd.DataFrame({"date": months.date, "country": c, "value": _walk(rng, len(months), 0.5, 0.1)})
         for c in GPR_COUNTRIES], ignore_index=True))

    ev = []
    for ccy in ("USD", "GBP", "INR", "NGN"):
        for d in pd.date_range(start, end, freq="6W-WED"):
            ev.append((d.date(), f"{ccy} policy decision", "policy_decision", ccy, "synthetic://policy"))
        if ccy in ("USD", "GBP"):
            for d in pd.date_range(start, end, freq="MS") + pd.Timedelta(days=12):
                ev.append((d.date(), f"{ccy} CPI", "cpi_release", ccy, "synthetic://cpi"))
    _write(con, "events", pd.DataFrame(ev, columns=["date", "event", "event_type", "currency", "source_url"]))

    _write(con, "gdelt_daily", pd.concat(
        [pd.DataFrame({"date": cal.date, "currency": c, "query": f"{c} currency",
                       "volume": rng.poisson(50, len(cal)).astype(float), "tone": rng.normal(-1, 1, len(cal))})
         for c in ("USD", "INR", "NGN")], ignore_index=True))
    _write(con, "context_slow", pd.concat(
        [pd.DataFrame({"date": months.date, "country": c, "indicator": ind,
                       "value": _walk(rng, len(months), v0, 0.02), "source": "synthetic"})
         for c in ("US", "GB", "IN", "NG") for ind, v0 in (("cli", 100.0), ("reserves_months", 6.0))],
        ignore_index=True))
    _write(con, "wise_quotes", pd.DataFrame({"date": bd.date[-5:], "pair": "USDGBP", "source_amount": 1000.0,
                                             "fee": 4.5, "rate": FX_START["USDGBP"]}))
    _write(con, "source_health", pd.DataFrame({
        "source": ["fx_rates", "fred_series", "policy_rates", "gpr_daily", "events"],
        "last_data_date": [bd[-1].date()] * 5, "rows_added": [0] * 5, "status": ["synthetic"] * 5,
        "run_at": [pd.Timestamp(end)] * 5}))
