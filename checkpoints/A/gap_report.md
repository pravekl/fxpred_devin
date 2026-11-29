# Step A — Gap report (spec v3 vs `feat/mvp` @ f894973)

Branch `feat/v3` created from `feat/mvp`. No code changed in this step. `feat/mvp` (PR #1) stays runnable.

Status key: **done** = already meets v3 · **change** = exists, needs change · **missing** · **remove**

## 1. Scope
| # | Requirement | Status | Files | Est. (min) |
|---|---|---|---|---|
| 1.1 | Pairs only USDGBP, INRGBP, NGNGBP (GBP per 1 foreign) | change — app is GBP→X, any pair, EUR/INR/CNY quick picks | app.py, fx/data.py | 10 |
| 1.2 | Horizons 1–10, 15…65 business days | missing — current is calendar days to deadline | new model code, config/model.yaml | 5 |
| 1.3 | 95% headline + 80% details | change — only P10/P90 (80%) | model, app | incl. in model |

## 2. Remove
| # | Item | Status | Files | Est. |
|---|---|---|---|---|
| 2.1 | Fan chart / all forecast charts in app | remove (plotly chart, lines 185–204) | app.py, requirements.txt (plotly) | 5 |
| 2.2 | Hand-set `event_mult=1.5` | remove — default in `forecast_bands`; `estimate_event_mult` heuristic also goes | fx/model.py, tests/test_model.py | 5 |
| 2.3 | EUR/CNY paths, events, tests | remove — 3 EUR/ECB rows in events.csv, quick picks, SYMBOLS, test fixtures mention EUR | app.py, data/events.csv, tests/* | 10 |

## 3. Data connectors (→ `connectors/<name>.py`, `fetch(since)` → `data/warehouse.duckdb`)
| # | Connector | Status | Notes / risks | Est. |
|---|---|---|---|---|
| 3.0 | DuckDB warehouse + upsert helper + `source_health` | missing | adds `duckdb` dep | 15 |
| 3.1 | fx_frankfurter (10y backfill + daily) | change — `fx/data.py` reusable (retry, chunking) but forces `providers=ecb` | **ECB does not quote NGN** (verified: 422). Blended v2 returns daily NGN→GBP (verified Nov 2026); provider behind it and history depth unverified → G0. Rate limits on 10y backfill (seen 429s). | 20 |
| 3.1b | fx_cbn (CBN official) | missing, conditional | only if Frankfurter NGN isn't genuinely daily | 25 if needed |
| 3.2 | fred: VIX, broad TWI USD, Brent | missing | **`FRED_API_KEY` not set** in env — needed before G0 | 15 |
| 3.3 | bis_policy_rates US/UK/IN(+NG) | missing | BIS SDMX API, Nigeria coverage unverified; fallback `data/manual/cbn_mpr.csv` | 20 |
| 3.4 | gpr daily global + monthly country | missing | XLS download from matteoiacoviello.com; Nigeria in country set unverified | 15 |
| 3.5 | events 2016–now + next 120d: FOMC, BoE MPC, RBI MPC, CBN MPC, UK/US CPI | change — have 77 rows, Nov-2026→Mar-2027 future + sparse past (mostly FOMC). Missing: pre-2026 BoE/RBI, all CBN, most historical CPI. Remove 3 ECB rows | ~10 years × 6 series ≈ 500+ rows to verify with source_url; **largest data risk** | 40 |
| 3.6 | gdelt_doc daily volume/tone (context only) | missing | `gdeltdoc` dep; stores from today only | 10 |
| 3.7 | context_slow: OECD CRC (manual CSV), OECD CLI, WB reserves months + inflation | missing | | 20 |
| 3.8 | wise_quotes, disabled without `WISE_TOKEN` | missing | `WISE_TOKEN` not set → stub + disabled path only | 10 |
| 3.9 | `connectors/run_all.py` isolated failures + source_health | missing | | 10 |
| 3.10 | `.github/workflows/daily_refresh.yml` weekdays 16:30 UTC | missing | needs `FRED_API_KEY` repo secret; commits duckdb file | 10 |

## 4. Model (replace EWMA bands; keep EWMA as baseline)
| # | Requirement | Status | Files | Est. |
|---|---|---|---|---|
| 4.0 | Feature build per pair (RV 1/5/22d, stress levels+5d chg, events in (t,t+h], GPR, rate diff, momentum, Brent) with per-source lag; parquet | missing | features/, config/features.yaml | 30 |
| 4.A | HAR-X ridge vol per pair×h; baselines EWMA λ0.94 + plain HAR | change — EWMA exists (`_ewma_var`), HAR/HAR-X missing | fx/model.py → models/ | 30 |
| 4.B | Direction ridge + walk-forward gate (OOS R²>0, hit>52%) | missing | | 20 |
| 4.C | P50/bounds/P(improve) from μ̂, σ̂, q | change — current P50 = spot, Z80 fixed | | 10 |
| 4.D | Split conformal: 500-day window, per-origin refits, finite-sample quantiles, per h≤20 / pooled h>20, weekly recalibration, daily scoring + 60-forecast coverage flag | missing | per-origin refits × 3 pairs × 15 horizons is compute-heavy; plan: refit ridge cheaply (closed form) | 35 |
| 4.E | NGN post-unification only, cited date, ≥250 days | missing | unification date to verify/cite in G0 | 5 |
| 4.F | `coverage()` backtest | change — has no lookahead, but tied to EWMA/Z80; replaced by G2 report | | — |

## 5. Plan (replace even split)
| # | Requirement | Status | Est. |
|---|---|---|---|
| 5.1 | drop95, normal_drop95 (trailing 250d median), tol = clamp(appetite×normal, 0.005, 0.15) | missing | 15 |
| 5.2 | Protect share = 1 − tol/drop95(deadline) | missing | 5 |
| 5.3 | N tranches 1–8 (default 4), skip event days + top-20% σ̂ days; tilt by P(improve) when gate ON | change — `make_plan` has even spacing, event skip, cent conservation (reuse); σ̂-day skip + tilt missing | 15 |
| 5.4 | Opportunity flag: today > yesterday's 1-day P90 | missing — needs stored forecasts | 5 |
| 5.5 | Configurable fee estimate per pair | missing | 5 |
| 5.6 | Combined 95% worst case ≤ tol (assert + test) | missing — needs a defined aggregation (see Q2) | 10 |

## 6. App
| # | Requirement | Status | Est. |
|---|---|---|---|
| 6.1 | Keep login, inputs shell, paywall | done (reuse) | — |
| 6.2 | Inputs: pair USD/INR/NGN→GBP, amount in foreign ccy, deadline ≤90d, tranches 1–8, appetite | change — currently GBP base, amount in GBP, tranches 2–10, no appetite | 10 |
| 6.3 | Plain-English result card, direction line, plan text + reasons, Protect/Opportunity banners | missing (replaces chart + metrics) | 20 |
| 6.4 | See details: day 1–10 table + weekly table | change — tables exist with P10/P50/P90; need 95/80/P(improve) | 10 |
| 6.5 | "Why this forecast": σ̂ contributions, gate/hit rate, events w/ links, GDELT pulse, country risk, freshness | change — honesty expander exists (EWMA text) | 20 |
| 6.6 | Admin `?admin=1`: feature toggles, appetite multipliers, re-run, EWMA comparison, trace JSON download | missing | 20 |
| 6.7 | Trace record + replay identical | missing | 15 |

## 7. Tests
| Test | Status | Est. |
|---|---|---|
| No-lookahead (features) | missing (only EWMA lookahead test exists) | 10 |
| Conformal coverage on synthetic data | missing | 10 |
| Direction gate OFF on pure noise | missing | 5 |
| tol higher for high-vol than low-vol synthetic | missing | 5 |
| Plan worst case ≤ tol | missing | 5 |
| Trace replay identical | missing | 5 |
| run_all survives one failing connector | missing | 5 |
| Delete: event_mult, Z80 band, EUR currency-list, even-split tests | remove | 5 |
| Keep: Frankfurter parsing/retry/429, cent conservation, event loading | done (adapt) | 5 |

## Conflicts in current code with new rules
- **Charts:** plotly fan chart in app.py (rule: NO forecast charts).
- **Hardcoded numbers:** `Z80=1.2816`, `lam=0.94`, `event_mult=1.5`, `test_days=500`, clamp `[1.0, 3.0]`, min 10 events, `ttl=6h`, 180-day history window, 90-day max deadline, 2–10 tranche limits all inline in code → move to `config/*.yaml`.
- **Hand-set event multiplier:** `event_mult=1.5` default (spec 2.2).
- **Lookahead:** none found in model (EWMA uses t−1 only; coverage backtest walks forward). `estimate_event_mult` uses all past events with no as-of date — removed anyway. Events CSV has no "published/known since" date; scheduled dates are treated as known in advance (standard; will state in data_dictionary).
- **ECB-only provider** excludes NGN.
- **Pair direction** is inverted (GBP→X vs v3's X→GBP).

## Totals vs time-boxes
| Gate | Box | My estimate | Gap |
|---|---|---|---|
| G0 Data | 15 | ~170 (connectors + events research + verification) | **large overrun** |
| G1 Features | 25 | ~45 | overrun |
| G2 Models+calibration | 40 | ~100 | overrun |
| G3 App+workflow+trace | 35 | ~110 | overrun |

The full spec does not fit the boxes. **Proposed cuts (my recommendation):**
1. G0: historical events 2016–now only for FOMC, BoE MPC and US/UK CPI from official archive pages; RBI/CBN past dates from 2020+ if archives are hard to scrape; list gaps as unverified.
2. G0: context_slow (OECD CLI, WB) and GDELT as thin connectors with minimal tests; OECD CRC manual CSV.
3. G2: go straight to the fallback model scope if per-origin conformal refits are slow (HAR + conformal + direction gate), HAR-X ablation reduced to feature-group drop-one at h ∈ {1,10,65}.
4. G3: admin page limited to feature toggles + EWMA comparison + trace download (no live appetite editing UI beyond the yaml values).

## Needed from you before G0
1. **`FRED_API_KEY`** — not present in the environment (needed for VIX, TWI, Brent).
2. **"Combined 95% worst case ≤ tol"**: I propose worst case = Σ over tranches of share_i × drop95(h_i) (conservative, ignores diversification), with convert-now share at 0. If that's > tol, the protect share is increased until it holds. OK?
3. **NGN source:** if Frankfurter's blended NGN series is daily but not from an official source, accept it, or require CBN?
4. **Time:** accept the cuts above, or reprioritise?
