"""G1: build per-pair features, write the data dictionary and (optionally) data/features/<pair>.parquet.

    .venv/bin/python scripts/g1_build.py                 # real warehouse (WAREHOUSE_PATH or data/warehouse.duckdb)
    .venv/bin/python scripts/g1_build.py --synthetic     # synthetic warehouse (no parquet written)
    .venv/bin/python scripts/g1_build.py --write         # also write data/features/<pair>.parquet
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import v3config  # noqa: E402
from features import build  # noqa: E402
from features.synthetic import make_synthetic_warehouse  # noqa: E402

OUT = build.ROOT / "checkpoints" / "G1" / "data_dictionary.md"


def describe(cfg) -> dict[str, tuple[str, str, str]]:
    """feature -> (source table / series, lag, transform)."""
    src = cfg["features"]["sources"]
    m = cfg["model"]
    lag = lambda s: (f"{src[s]['lag_bd']} bd" if "lag_bd" in src[s] else f"{src[s]['lag_days']} calendar days")  # noqa: E731
    k = build.CHG_WINDOW
    d = {"spot": ("fx_rates.rate (pair)", lag("fx_rates"), "level, GBP per 1 foreign unit; Mon–Fri rows only"),
         "logret": ("fx_rates.rate", lag("fx_rates"), "log S_t − log S_{t−1}")}
    for w in m["vol"]["rv_windows"]:
        d[f"har__log_rv{w}"] = ("fx_rates.rate", lag("fx_rates"),
                                f"log(sqrt(mean of last {w} squared logret incl. t)), RV floored at {build.RV_FLOOR:g}")
    for name, sid in cfg["features"]["fred_ids"].items():
        d[f"stress__{name}"] = (f"fred_series {sid}", lag("fred_series"), "as-of level (forward-filled)")
        d[f"stress__{name}_chg{k}"] = (f"fred_series {sid}", lag("fred_series"), f"{k}-bd log change of the as-of level")
    d["gpr__gprd"] = ("gpr_daily GPRD", lag("gpr_daily"), "as-of level")
    d[f"gpr__gprd_chg{k}"] = ("gpr_daily GPRD", lag("gpr_daily"), f"{k}-bd log change")
    d["gpr__country"] = ("gpr_country_monthly (USA/IND/NGA for the pair's country)", lag("gpr_country_monthly"),
                         "as-of monthly level, available from month start + lag_days")
    d["rate__diff"] = ("policy_rates (foreign country, GB)", lag("policy_rates"),
                       "foreign − UK policy rate, percentage points (step series forward-filled)")
    d["dir__carry"] = ("policy_rates", lag("policy_rates"), "rate__diff / 100 (annual decimal; model scales by h/252)")
    for w in m["direction"]["momentum_windows"]:
        d[f"dir__mom{w}"] = ("fx_rates.rate", lag("fx_rates"), f"log S_t − log S_(t−{w} bd)")
    d["dir__gpr_chg"] = ("gpr_daily GPRD", lag("gpr_daily"), f"{build.GPR_CHANGE_WINDOW}-bd log change")
    bw = m["direction"]["brent_change_window"]
    d[f"dir__brent_chg{bw}"] = ("fred_series DCOILBRENTEU", lag("fred_series"),
                                f"{bw}-bd log change; 0.0 for pairs with brent_feature: false (USDGBP)")
    return d


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    cfg = v3config.load()
    if args.synthetic:
        con = duckdb.connect()
        make_synthetic_warehouse(con, start="2016-01-01", end="2026-11-27", seed=0)
        label = "SYNTHETIC warehouse (`features.synthetic.make_synthetic_warehouse`, 2016-01-01..2026-11-27, seed 0)"
    else:
        from connectors._db import DB_PATH
        con = duckdb.connect(str(DB_PATH), read_only=True)
        label = f"real warehouse built by `connectors.run_all` (`{DB_PATH.name}`)"
    pairs = list(cfg["model"]["pairs"])
    feats = {p: build.build_features(p, con, cfg) for p in pairs}
    if args.write and not args.synthetic:
        print(build.write_all(con, cfg))

    desc = describe(cfg)
    lines = ["# G1 data dictionary", "",
             "Every feature at origin t uses only source rows with availability date ≤ t: `date + lag_bd` business days",
             "(weekend rows never become visible before their own date), or `month start + lag_days` for monthly GPR.",
             "Lags come from `config/features.yaml: sources`. Values are forward-filled as-of joins on the pair's FX",
             "business dates. Missing source tables/series give NaN — nothing is imputed or invented.",
             "Event features (`event__count/policy/cpi`, built per horizon by `event_features`) count scheduled events",
             "for the pair currency, GBP or USD with date in (t, t+h bd]; scheduled dates are known in advance (lag 0).",
             "", f"**% missing computed on: {label}.**", ""]
    rng = " · ".join(f"{p}: {f.index.min().date() if len(f) else '–'} → {f.index.max().date() if len(f) else '–'}"
                     f" ({len(f)} rows)" for p, f in feats.items())
    lines += [f"Rows: {rng}", "", "| feature | source table / series | lag | transform | " +
              " | ".join(f"% missing {p}" for p in pairs) + " |", "|---|---|---|---|" + "---|" * len(pairs)]
    for col in feats[pairs[0]].columns:
        src, lag, tr = desc.get(col, ("?", "?", "?"))
        miss = " | ".join(f"{100 * feats[p][col].isna().mean():.1f}" if len(feats[p]) else "100.0" for p in pairs)
        lines.append(f"| `{col}` | {src} | {lag} | {tr} | {miss} |")
    lines += ["", "Warm-up NaNs (first 1–60 rows from rolling windows/changes) are included in % missing.", ""]
    tables = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}
    absent = [t for t in ("fx_rates", "fred_series", "policy_rates", "gpr_daily", "gpr_country_monthly", "events")
              if t not in tables]
    if absent:
        lines += [f"**Source tables absent from this warehouse:** {', '.join(absent)} — the dependent features are",
                  "100% NaN here (not imputed). Re-run this script once those connectors are merged.", ""]
    OUT.write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
