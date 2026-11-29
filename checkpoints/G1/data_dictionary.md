# G1 data dictionary

Every feature at origin t uses only source rows with availability date ≤ t: `date + lag_bd` business days
(weekend rows never become visible before their own date), or `month start + lag_days` for monthly GPR.
Lags come from `config/features.yaml: sources`. Values are forward-filled as-of joins on the pair's FX
business dates. Missing source tables/series give NaN — nothing is imputed or invented.
Event features (`event__count/policy/cpi`, built per horizon by `event_features`) count scheduled events
for the pair currency, GBP or USD with date in (t, t+h bd]; scheduled dates are known in advance (lag 0).

**% missing computed on: real warehouse built by `connectors.run_all` (`w.duckdb`) from feat/v3 @ dfed7d3 (G0 fx, macro, events merged; misc not yet), 2026-11-29.**

Rows: USDGBP: 2016-11-30 → 2026-11-27 (2558 rows) · INRGBP: 2016-11-30 → 2026-11-27 (2558 rows) · NGNGBP: 2016-11-30 → 2026-11-27 (2434 rows)

| feature | source table / series | lag | transform | % missing USDGBP | % missing INRGBP | % missing NGNGBP |
|---|---|---|---|---|---|---|
| `spot` | fx_rates.rate (pair) | 0 bd | level, GBP per 1 foreign unit; Mon–Fri rows only | 0.0 | 0.0 | 0.0 |
| `logret` | fx_rates.rate | 0 bd | log S_t − log S_{t−1} | 0.0 | 0.0 | 0.0 |
| `har__log_rv1` | fx_rates.rate | 0 bd | log(sqrt(mean of last 1 squared logret incl. t)), RV floored at 1e-06 | 0.0 | 0.0 | 0.0 |
| `har__log_rv5` | fx_rates.rate | 0 bd | log(sqrt(mean of last 5 squared logret incl. t)), RV floored at 1e-06 | 0.2 | 0.2 | 0.2 |
| `har__log_rv22` | fx_rates.rate | 0 bd | log(sqrt(mean of last 22 squared logret incl. t)), RV floored at 1e-06 | 0.9 | 0.9 | 0.9 |
| `stress__vix` | fred_series VIXCLS | 1 bd | as-of level (forward-filled) | 0.0 | 0.0 | 0.0 |
| `stress__vix_chg5` | fred_series VIXCLS | 1 bd | 5-bd log change of the as-of level | 0.2 | 0.2 | 0.2 |
| `stress__usd_twi` | fred_series DTWEXBGS | 1 bd | as-of level (forward-filled) | 0.0 | 0.0 | 0.0 |
| `stress__usd_twi_chg5` | fred_series DTWEXBGS | 1 bd | 5-bd log change of the as-of level | 0.2 | 0.2 | 0.2 |
| `stress__brent` | fred_series DCOILBRENTEU | 1 bd | as-of level (forward-filled) | 0.0 | 0.0 | 0.0 |
| `stress__brent_chg5` | fred_series DCOILBRENTEU | 1 bd | 5-bd log change of the as-of level | 0.2 | 0.2 | 0.2 |
| `gpr__gprd` | gpr_daily GPRD | 1 bd | as-of level | 100.0 | 100.0 | 100.0 |
| `gpr__gprd_chg5` | gpr_daily GPRD | 1 bd | 5-bd log change | 100.0 | 100.0 | 100.0 |
| `gpr__country` | gpr_country_monthly (USA/IND/NGA for the pair's country) | 45 calendar days | as-of monthly level, available from month start + lag_days | 100.0 | 100.0 | 100.0 |
| `rate__diff` | policy_rates (foreign country, GB) | 1 bd | foreign − UK policy rate, percentage points (step series forward-filled) | 0.0 | 0.0 | 0.0 |
| `dir__carry` | policy_rates | 1 bd | rate__diff / 100 (annual decimal; model scales by h/252) | 0.0 | 0.0 | 0.0 |
| `dir__mom20` | fx_rates.rate | 0 bd | log S_t − log S_(t−20 bd) | 0.8 | 0.8 | 0.8 |
| `dir__mom60` | fx_rates.rate | 0 bd | log S_t − log S_(t−60 bd) | 2.3 | 2.3 | 2.5 |
| `dir__gpr_chg` | gpr_daily GPRD | 1 bd | 20-bd log change | 100.0 | 100.0 | 100.0 |
| `dir__brent_chg20` | fred_series DCOILBRENTEU | 1 bd | 20-bd log change; 0.0 for pairs with brent_feature: false (USDGBP) | 0.0 | 0.8 | 0.8 |

Warm-up NaNs (first 1–60 rows from rolling windows/changes) are included in % missing.

**Source tables absent from this warehouse:** gpr_daily, gpr_country_monthly — the dependent features are
100% NaN here (not imputed). Re-run this script once those connectors are merged.
