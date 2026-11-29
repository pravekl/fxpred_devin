"""G2 checkpoint report: coverage / width / interval score per pair x h x model on the held-out test period,
drop-one feature-group ablation, direction gate, standardised HAR-X coefficients, normal_drop95 and tolerance.

Usage: python -m scripts.g2_report [--synthetic] [--out checkpoints/G2/report.md]
Real data needs `features.build` (G1) and a warehouse; otherwise (or with --synthetic) synthetic GARCH data is used.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import v3config  # noqa: E402
from models import conformal, synthetic  # noqa: E402
from pipeline import api  # noqa: E402

KINDS = ("ewma", "har", "harx")
ABLATION_H = (1, 10, 65)


def _tolerance(nd, appetite, cfg):
    try:
        from planner import tolerance

        return tolerance(nd, appetite, cfg)
    except Exception:  # noqa: BLE001 - planner (other agent) not merged: same formula as the contract
        lo, hi = cfg["model"]["plan"]["tol_clamp"]
        return float(np.clip(cfg["model"]["plan"]["appetite"][appetite] * nd, lo, hi))


def evaluate(feats, events, pair, kind, cfg, groups=None, gates=None, horizons=None):
    """Walk-forward test-period evaluation. For each test origin c the quantiles come from the calibration window
    ending at c's recalibration anchor (z of origins with outcome known by then) — never from test outcomes at/after c."""
    m = cfg["model"]
    H = sorted(m["fitted_horizons"])
    dates, n = feats.index, len(feats)
    ts = api.test_start_pos(dates, pair, cfg)
    start = max(0, ts - m["calibration"]["window_bd"] - max(H) - 10)
    need = set(horizons or H)
    if any(h > m["calibration"]["per_h_max"] for h in need):
        need |= {h for h in H if h >= m["calibration"]["pooled_from_h"]}
    paths = {h: api.horizon_path(feats, events, pair, h, kind, cfg, groups, start=start, test_start=ts,
                                 gate=(gates or {}).get(h)) for h in sorted(need)}
    spot = feats["spot"].to_numpy()
    res = {}
    for h in horizons or H:
        c95 = c80 = 0
        widths, iscores = [], []
        for c in range(ts, n - h):
            a = api.recal_anchor(dates, c, cfg)
            zb = {k: p["z"][api.calib_positions(dates, a, k, cfg, pair, start)] for k, p in paths.items()}
            q = conformal.quantiles(conformal.samples(zb, cfg)[h], cfg)
            p = paths[h]
            mu, sg, y = p["mu"][c], p["sigma"][c], p["y_ret"][c]
            if not (np.isfinite(sg) and np.isfinite(y)):
                continue
            lo, hi = np.exp(mu + q["q025"] * sg), np.exp(mu + q["q975"] * sg)
            l8, h8 = np.exp(mu + q["q10"] * sg), np.exp(mu + q["q90"] * sg)
            r = np.exp(y)
            c95 += lo <= r <= hi
            c80 += l8 <= r <= h8
            widths.append(hi - lo)
            iscores.append((hi - lo) + 40 * max(lo - r, 0) + 40 * max(r - hi, 0))
        k = len(widths)
        res[h] = {"n": k, "cov95": c95 / k if k else np.nan, "cov80": c80 / k if k else np.nan,
                  "width95": 100 * np.mean(widths) if k else np.nan, "is95": 100 * np.mean(iscores) if k else np.nan,
                  "gate": paths[h]["gate"]}
    return res, ts, start


def _flag(v, lo, hi):
    return f"{v:.3f}" + ("" if lo <= v <= hi else " **!**")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "checkpoints" / "G2" / "report.md"))
    args = ap.parse_args(argv)
    cfg = v3config.load()
    m = cfg["model"]
    pairs = list(m["pairs"])
    source = "synthetic"
    data = {}
    if not args.synthetic:
        try:
            import duckdb

            from connectors._db import DB_PATH

            con = duckdb.connect(str(DB_PATH), read_only=True)
            for p in pairs:
                data[p] = api.load_inputs(p, con=con, cfg=cfg)
            source = f"real warehouse ({DB_PATH})"
        except Exception as exc:  # noqa: BLE001
            print(f"real data unavailable ({type(exc).__name__}: {exc}); using synthetic")
            data = {}
    if not data:
        frames, evs = {}, []
        for i, p in enumerate(pairs):
            f, ev = synthetic.make(p, n=2600, seed=100 + i, cfg=cfg, vol_scale=[1.0, 1.3, 2.5][i])
            frames[p] = f
            evs.append(ev)
        ev = pd.concat(evs).drop_duplicates(["date", "event", "currency"]).reset_index(drop=True)
        api._fb = lambda: synthetic.stub_module(frames)
        data = {p: {"pair": p, "as_of": frames[p].index[-1].date().isoformat(), "feats": frames[p], "events": ev,
                    "freshness": [], "scores95": None} for p in pairs}

    t0 = time.time()
    tc = m["evaluation"]["coverage_targets"]
    L = ["# G2 report — volatility, direction gate, split conformal", "",
         f"Data: **{source}**. Config hash `{v3config.config_hash(cfg)}`. Runtime: see footer.", "",
         "## Splits (no tuning on test)",
         f"- Test: last {m['evaluation']['test_years']} years per pair (NGN: last {m['evaluation']['ngn_test_fraction']:.0%} of "
         f"post-unification data, unification {api.unification_date(cfg).date()}).",
         f"- Train: expanding window, refit every {api.REFIT_EVERY_BD} bd on rows with t + h <= refit origin "
         f"(min {m['vol']['train_min_obs']} obs).",
         f"- Calibration: z over the last {m['calibration']['window_bd']} origins whose outcome is known at the weekly "
         f"recalibration anchor (NGN: post-unification only); finite-sample quantiles; per h <= {m['calibration']['per_h_max']}, "
         f"pooled over h >= {m['calibration']['pooled_from_h']} beyond.",
         "- Direction gate: walk-forward on pre-test rows only (refit every "
         f"{m['direction']['walk_forward_refit_every_bd']} bd); ON iff OOS R2 > {m['direction']['gate_min_oos_r2']} and "
         f"hit rate > {m['direction']['gate_min_hit_rate']}.",
         "- No hyper-parameters were tuned; all values are the config defaults.", ""]
    results, gates_by_pair = {}, {}
    for p in pairs:
        d = data[p]
        for kind in ("harx", "har", "ewma"):
            res, ts, _ = evaluate(d["feats"], d["events"], p, kind, cfg, gates=gates_by_pair.get(p))
            gates_by_pair.setdefault(p, {h: r["gate"] for h, r in res.items()})
            results[(p, kind)] = res
        dates = d["feats"].index
        L.append(f"- {p}: {dates[0].date()} .. {dates[-1].date()} ({len(dates)} bd); test from {dates[ts].date()}.")
    L += ["", "## Coverage on the test period",
          f"Flags (**!**): 95% outside {tc['q95']}, 80% outside {tc['q80']}. Width and interval score (alpha=0.05) in % of spot.", "",
          "| pair | h | n | EWMA 95 | HAR 95 | HAR-X 95 | EWMA 80 | HAR 80 | HAR-X 80 | width95 E/H/X | IS95 E/H/X |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for p in pairs:
        for h in m["fitted_horizons"]:
            r = {k: results[(p, k)][h] for k in KINDS}
            L.append(f"| {p} | {h} | {r['harx']['n']} | " + " | ".join(_flag(r[k]["cov95"], *tc["q95"]) for k in KINDS) + " | "
                     + " | ".join(_flag(r[k]["cov80"], *tc["q80"]) for k in KINDS) + " | "
                     + "/".join(f"{r[k]['width95']:.2f}" for k in KINDS) + " | "
                     + "/".join(f"{r[k]['is95']:.2f}" for k in KINDS) + " |")

    L += ["", "## Ablation (HAR-X, drop one feature group)", "95% coverage / mean interval score (% of spot).", "",
          "| pair | h | all | " + " | ".join(f"-{g}" for g in cfg["features"]["groups"]) + " |",
          "|---|---|---|" + "---|" * len(cfg["features"]["groups"])]
    for p in pairs:
        d = data[p]
        abl = {g: evaluate(d["feats"], d["events"], p, "harx", cfg, groups=[x for x in cfg["features"]["groups"] if x != g],
                           gates=gates_by_pair[p], horizons=ABLATION_H)[0] for g in cfg["features"]["groups"]}
        for h in ABLATION_H:
            base = results[(p, "harx")][h]
            L.append(f"| {p} | {h} | {base['cov95']:.3f} / {base['is95']:.2f} | "
                     + " | ".join(f"{abl[g][h]['cov95']:.3f} / {abl[g][h]['is95']:.2f}" for g in cfg["features"]["groups"]) + " |")

    L += ["", "## Direction gate (pre-test walk-forward)", "", "| pair | h | gate | OOS R2 | hit rate | n OOS |", "|---|---|---|---|---|---|"]
    for p in pairs:
        for h in m["fitted_horizons"]:
            g = gates_by_pair[p][h]
            r2 = "n/a" if g["oos_r2"] is None else f"{g['oos_r2']:.4f}"
            hr = "n/a" if g["hit_rate"] is None else f"{g['hit_rate']:.3f}"
            L.append(f"| {p} | {h} | {'ON' if g['gate_on'] else 'OFF'} | {r2} | {hr} | {g['n_oos']} |")

    L += ["", "## Standardised HAR-X coefficients at h=10 (fit at the last origin)", ""]
    bundles = {p: api.compute_bundle(data[p], cfg, "harx") for p in pairs}
    cols = cfg["features"]["groups"]
    allc = [c for g in cols.values() for c in g]
    L += ["| feature | " + " | ".join(pairs) + " |", "|---|" + "---|" * len(pairs)]
    for c in allc:
        L.append(f"| {c} | " + " | ".join(f"{bundles[p][1]['coefficients']['10'].get(c) or 0:.4f}" for p in pairs) + " |")

    L += ["", "## normal_drop95 and tolerance (HAR-X, last origin)",
          f"tol = clamp(appetite x normal_drop95, {m['plan']['tol_clamp']}).", "",
          "| pair | h | normal_drop95 | " + " | ".join(f"tol {a}" for a in m["plan"]["appetite"]) + " |",
          "|---|---|---|" + "---|" * len(m["plan"]["appetite"])]
    for p in pairs:
        for h in (10, 65):
            nd = bundles[p][0]["days"][h - 1]["normal_drop95"]
            L.append(f"| {p} | {h} | {nd:.4f} | " + " | ".join(f"{_tolerance(nd, a, cfg):.4f}" for a in m["plan"]["appetite"]) + " |")
    L += ["", f"_Runtime {time.time() - t0:.0f} s._", ""]
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text("\n".join(L))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
