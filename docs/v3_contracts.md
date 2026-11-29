# v3 module contracts (shared by parallel agents — do not change signatures without the lead)

All tunables: `config/model.yaml`, `config/features.yaml` (load via `v3config.load()` → dict with keys `model`, `features`).
Pairs are `USDGBP`, `INRGBP`, `NGNGBP` = GBP per 1 unit of foreign currency. "bd" = business day (Mon–Fri).

## Warehouse tables (DuckDB `data/warehouse.duckdb`, written by `connectors/*`)
| table | columns | keys |
|---|---|---|
| fx_rates | date DATE, pair VARCHAR, rate DOUBLE, provider VARCHAR | date, pair |
| fred_series | date, series_id (VIXCLS, DTWEXBGS, DCOILBRENTEU), value | date, series_id |
| policy_rates | date, country (US, GB, IN, NG), rate (percent), source | date, country |
| gpr_daily | date, series (GPRD, ...), value | date, series |
| gpr_country_monthly | date (month start), country (IND, NGA?, GBR, USA), value | date, country |
| events | date, event, event_type (policy_decision / cpi_release), currency, source_url | date, event, currency |
| gdelt_daily | date, currency, query, volume, tone | date, currency |
| context_slow | date, country, indicator, value, source | date, country, indicator |
| wise_quotes | date, pair, source_amount, fee, rate | |
| source_health | source, last_data_date, rows_added, status, run_at | |
| forecasts (pipeline) | origin, pair, h, target_date, model, mu, sigma, p50, lo95, hi95, lo80, hi80, p_improve, gate_on | origin, pair, h, model |
| scores (pipeline) | origin, pair, h, model, realised, in95, in80 | origin, pair, h, model |

## G1 — `features/` (owner: features agent)
```python
features.build.build_features(pair: str, con=None, cfg=None) -> pd.DataFrame
```
Index: DatetimeIndex of the pair's FX business dates (ascending). Columns:
`spot`, `logret` (log S_t − log S_{t−1}), every column in `features.yaml: groups.har/stress/gpr/rate` and
`direction_features` (`dir__brent_chg20` = 0.0 for pairs with `brent_feature: false`). Each value at t uses only source
rows with `date + lag <= t` (forward-filled as-of join). RV_k = sqrt(mean of last k squared logret incl. t); `har__log_rv*` = log(RV_k).
`*_chg5` = 5-bd log change (level change for rates). `dir__carry` = (foreign rate − UK rate)/100 (annual, decimal); the model
multiplies by h/252. `dir__mom20/60` = log S_t − log S_{t−20/60}. `rate__diff` = foreign − UK policy rate (pct points).
```python
features.build.event_features(index: pd.DatetimeIndex, events: pd.DataFrame, pair: str, h: int, cfg=None) -> pd.DataFrame
```
Columns `event__count`, `event__policy`, `event__cpi` = number of events for the pair's currency, GBP or USD with
date in (t, t+h bd]. Scheduled dates are known in advance, so this is not lookahead.
```python
features.build.targets(spot: pd.Series, h: int) -> pd.DataFrame
```
Columns `y_ret` = log(S_{t+h}/S_t); `y_logvol` = log(sqrt(sum of squared logret over (t, t+h]))  (NaN at the tail).
`features.build.write_all(con=None)` writes `data/features/<pair>.parquet`.

## G2 — `models/` and `pipeline/` (owner: model agent)
```python
models.vol.fit_predict(kind: "ewma"|"har"|"harx", X_train, y_train, X_now, cfg, groups=None) -> (sigma_h: float, info: dict)
models.direction.fit_gate(X, y, cfg) -> dict(gate_on, oos_r2, hit_rate, mu_model)   # walk-forward on pre-test data
models.conformal.calibrate(z_by_h: dict[int, np.ndarray], cfg) -> dict[int, dict(q025,q975,q10,q90)]
pipeline.api.get_forecast(pair, as_of=None, con=None, groups=None, vol_kind="harx", cfg=None) -> dict  # "bundle", below
pipeline.run.run_daily(con=None, as_of=None) -> None   # forecasts for all pairs, score yesterday, weekly recalibration
pipeline.trace.make_trace(bundle) -> dict ; pipeline.trace.replay(trace) -> dict  # replay(trace)["bundle"] == bundle
```
### Bundle (JSON-serialisable dict; this is what the app and plan consume)
```
pair, as_of (YYYY-MM-DD), spot, spot_date, model ("harx"|"har"|"ewma"), config_hash,
days: list for every bd h=1..65: {h, date, fitted (bool: h in fitted_horizons, else interpolated),
       mu, sigma, p50, lo95, hi95, lo80, hi80, p_improve, gate_on, hit_rate, normal_drop95, high_sigma_day (bool)}
yesterday_p90_1d: float | null      # yesterday's 1-day P90 (opportunity flag)
contributions: {group: float} at h=10 (coef x standardised value, log-sigma scale)
gate: {h: {gate_on, oos_r2, hit_rate}} for fitted horizons
events: [{date, event, event_type, currency, source_url}] within the 65-bd window
coverage_monitor: {rolling95, n, flag}
calibration_window: {start, end, n, post_unification_only (bool)}
freshness: [{source, last_data_date, status, run_at}]
```
drop95(h) = 1 − lo95(h)/spot. normal_drop95(h) = median drop95(h) over the trailing 250 bd origins.

## Plan — `planner/` (owner: plan agent)
```python
planner.tolerance(normal_drop95: float, appetite: str, cfg) -> float     # clamp(appetite x normal, 0.005, 0.15)
planner.make_plan(bundle: dict, amount: float, deadline: date, tranches: int, appetite: str, cfg=None,
                  today: date | None = None) -> dict
```
Returns `{convert_now_share, convert_now_amount, tranches: [{date, amount, reason}], tol, drop95_deadline,
worst_case_95 (combined, fraction), protect (bool), opportunity (bool), fee_estimate_gbp, today_gbp, p50_gbp, lo95_gbp, hi95_gbp,
direction: {label, p_improve, hit_rate, gate_on}, reasons: [str]}`. Amount is in the foreign currency; GBP values = amount x rate.
Combined worst case = convert_now_share x 0 + Σ_i share_i x drop95(h_i) (conservative); must be ≤ tol (protect share raised until it holds).

## G3 — `app.py`, `pipeline/` CLI glue, `.github/workflows/daily_refresh.yml` (owner: app agent)
App calls `pipeline.api.get_forecast` and `planner.make_plan` only. Until those exist, use `tests/fixtures/bundle_sample.json`.
