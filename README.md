# FX Timing Monitor

A small Streamlit app for planning a currency conversion before a deadline. It shows a probabilistic
P10/P50/P90 band for the exchange rate and suggests a tranche schedule. P50 is a random walk (today's rate).
The bands come from EWMA volatility and widen on scheduled central-bank and CPI event days. This is not a
trading tool and not financial advice.

## Setup
```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q                      # offline, no network needed
cp .env.example .env           # optional: fill in values, then export them
DEMO_MODE=1 streamlit run app.py
```

## Environment variables
| Name | Purpose |
| --- | --- |
| `STRIPE_PAYMENT_LINK` | Stripe Payment Link URL opened by "Unlock full plan – £1.99". Read from env or `st.secrets`. |
| `DEMO_MODE` | Set to `1` to skip the paywall. You can also add `?paid=1` to the URL. |

Payment verification and login are mocked for the demo.

## Data
- Rates: [Frankfurter API v2](https://frankfurter.dev) `/v2/rates` with `providers=ecb` (ECB reference
  rates, business days, fetched one year per request, cached for 6 hours).
- Events: `data/events.csv` (`date,event,currency,source_url`). Every row links to the official source.
  Past rows are used to estimate the event multiplier; future rows widen the bands.

## Deploy to Streamlit Community Cloud
1. Push this repo to GitHub.
2. Go to https://share.streamlit.io, click **Create app**, pick the repo/branch and set the main file to `app.py`.
3. Under **Advanced settings**, choose Python 3.11 and add secrets, e.g.
   `STRIPE_PAYMENT_LINK = "https://buy.stripe.com/..."` (and `DEMO_MODE = "1"` for a demo).
4. Deploy. Dependencies are installed from `requirements.txt`.
