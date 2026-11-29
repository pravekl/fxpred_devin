# FX Timing Monitor (v3)

A Streamlit app for people who need to convert **USD, INR or NGN into GBP** before a deadline (≤ 90 days).
It tells you, in plain English, what you'd receive today, the most likely and 19-in-20 range at your deadline,
your realistic worst case against a tolerance for your risk appetite, and a tranche plan. There are no forecast
charts. This is not a trading tool and not financial advice.

## Setup
```bash
uv venv --python 3.11 .venv && uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/pytest -q                                   # offline, fast
cp .env.example .env                                  # optional: fill in values, then export them
.venv/bin/python -m connectors.run_all                # build/refresh data/warehouse.duckdb
.venv/bin/python -m pipeline.run                      # daily forecasts + scoring
DEMO_MODE=1 .venv/bin/streamlit run app.py
```
Demo on the synthetic fixture (no warehouse needed): `DEMO_MODE=1 .venv/bin/streamlit run checkpoints/G3/run_synthetic.py`.

## Environment variables
| Name | Purpose |
| --- | --- |
| `FRED_API_KEY` | Optional. FRED API key for VIX, broad USD index and Brent (connectors fall back or mark the source unhealthy without it). |
| `WISE_TOKEN` | Optional. Wise API token for live quotes/fees; the `wise_quotes` connector is disabled without it. |
| `STRIPE_PAYMENT_LINK` | Stripe Payment Link opened by "Unlock full plan – £1.99". Read from env or `st.secrets`. |
| `DEMO_MODE` | `1` skips the paywall. `?paid=1` in the URL does the same. |
| `WAREHOUSE_PATH` | Optional. DuckDB path (default `data/warehouse.duckdb`). |

Login and payment verification are mocked for the demo.

## Data sources (`connectors/`, all free, written to `data/warehouse.duckdb`)
- FX: Frankfurter v2 (ECB reference rates; CBN official rate for NGN).
- FRED: VIX (`VIXCLS`), broad USD index (`DTWEXBGS`), Brent (`DCOILBRENTEU`).
- Policy rates for US, UK, India, Nigeria; geopolitical risk (GPR) daily and country indices.
- Scheduled events: FOMC, BoE MPC, RBI MPC, CBN MPC, UK/US CPI, each row with an official source link.
- Context only (not used in the model): GDELT news volume/tone (DOC API; falls back to raw GKG 2.1 files when the API returns 429 from cloud IPs), slow country-risk indicators.
- `source_health` records each connector's last data date and status; the app shows it under "Why this forecast".

Every feature at date *t* uses only source rows dated ≤ *t* minus the source's publication lag (`config/features.yaml`).

## Model (summary; tunables in `config/model.yaml`)
- Volatility: HAR-X ridge per pair × horizon (1–10, 15…65 business days) on realised-vol, stress, event, GPR and
  rate-differential features. EWMA (λ 0.94) and plain HAR are baselines.
- Direction: ridge on carry, momentum, GPR and Brent changes, used only if a walk-forward gate passes
  (out-of-sample R² > 0 and hit rate > 52%); otherwise the most likely value is today's rate.
- Ranges: split-conformal calibration on the last 500 business days (NGN: post-unification data only), giving
  95% and 80% bounds and the chance of improving.
- Plan (`planner/`): tolerance = appetite × normal 95% drop (clamped), convert-now share raised until the combined
  95% worst case is within tolerance, remaining tranches skip event and high-volatility days.

## Daily refresh
`.github/workflows/daily_refresh.yml` runs weekdays at 16:30 UTC: install, `python -m connectors.run_all`,
`python -m pipeline.run`, then commits `data/warehouse.duckdb` if it changed. Add `FRED_API_KEY` and `WISE_TOKEN`
as repository secrets if you have them.

## Admin
Open `?admin=1` to toggle feature groups and appetite multipliers, re-run, compare HAR-X with the EWMA baseline,
and download the trace JSON (`pipeline.trace.make_trace`) for an exact replay.

## Deploy to Streamlit Community Cloud
Create an app from this repo with main file `app.py`, Python 3.11, and secrets such as
`STRIPE_PAYMENT_LINK = "https://buy.stripe.com/..."` (and `DEMO_MODE = "1"` for a demo).
