"""FX Timing Monitor: plan a currency conversion before a deadline."""
from __future__ import annotations

import datetime as dt
import os
import re

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from fx.data import FXDataError, fetch_history, list_currencies
from fx.events import event_dates_for_pair, load_events
from fx.model import coverage, estimate_event_mult, forecast_bands, weekly_ranges
from fx.plan import make_plan

st.set_page_config(page_title="FX Timing Monitor", page_icon="💱", layout="wide")

QUICK_PICKS = ["EUR", "INR", "CNY"]
SYMBOLS = {"GBP": "£", "EUR": "€", "USD": "$", "INR": "₹", "CNY": "¥", "JPY": "¥"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PRICE_LABEL = "Unlock full plan – £1.99"


def setting(name: str) -> str | None:
    value = os.environ.get(name)
    if value:
        return value
    try:
        return st.secrets.get(name)
    except Exception:
        return None


def money(amount: float, ccy: str) -> str:
    sym = SYMBOLS.get(ccy)
    return f"{sym}{amount:,.2f}" if sym else f"{amount:,.2f} {ccy}"


@st.cache_data(ttl=6 * 3600, show_spinner="Fetching 10 years of daily rates…")
def cached_history(base: str, quote: str) -> pd.Series:
    return fetch_history(base, quote, years=10)


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def cached_currencies() -> list[str]:
    return list_currencies()


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def cached_coverage(base: str, quote: str) -> float:
    return coverage(cached_history(base, quote), h=10)


@st.cache_data(show_spinner=False)
def cached_events() -> pd.DataFrame:
    return load_events()


# ---------------------------------------------------------------- login (mocked)
st.title("FX Timing Monitor")
st.caption("Plan a currency conversion before a deadline with honest, probabilistic ranges.")

if "email" not in st.session_state:
    with st.form("login"):
        email = st.text_input("Email", placeholder="you@example.com")
        submitted = st.form_submit_button("Continue")
    st.caption("Demo: authentication mocked.")
    if submitted:
        if EMAIL_RE.match(email.strip()):
            st.session_state["email"] = email.strip()
            st.rerun()
        else:
            st.error("Please enter a valid email address.")
    st.stop()

with st.sidebar:
    st.write(f"Signed in as **{st.session_state['email']}**")
    st.caption("Demo: authentication mocked.")
    if st.button("Sign out"):
        st.session_state.clear()
        st.rerun()

# ---------------------------------------------------------------- inputs
try:
    currencies = cached_currencies()
except FXDataError as exc:
    st.error(f"Couldn't load the currency list from the FX data provider. Please try again shortly. ({exc})")
    st.stop()

st.session_state.setdefault("quote", "INR" if "INR" in currencies else currencies[0])


def _pick(code: str) -> None:
    st.session_state["quote"] = code


st.subheader("1. Your conversion")
c1, c2, c3 = st.columns([1, 1, 2])
base = c1.selectbox("From (base)", currencies, index=currencies.index("GBP") if "GBP" in currencies else 0)
quote_options = [c for c in currencies if c != base]
if st.session_state["quote"] not in quote_options:
    st.session_state["quote"] = quote_options[0]
quote = c2.selectbox("To (quote)", quote_options, key="quote")
with c3:
    st.write("Quick picks")
    qcols = st.columns(len(QUICK_PICKS))
    for col, code in zip(qcols, QUICK_PICKS):
        col.button(code, on_click=_pick, args=(code,), disabled=code == base, width="stretch")

today = dt.date.today()
c4, c5, c6 = st.columns(3)
amount = c4.number_input(f"Amount ({base})", min_value=1.0, value=10_000.0, step=500.0, format="%.2f")
deadline = c5.date_input(
    "Deadline", value=today + dt.timedelta(days=30),
    min_value=today + dt.timedelta(days=1), max_value=today + dt.timedelta(days=90),
)
with c6:
    mode = st.radio("How to convert", ["Single transaction", "Tranches"], horizontal=True)
    tranches = st.number_input("Number of tranches", 2, 10, 4) if mode == "Tranches" else 1
    st.checkbox("Repeat", disabled=True, help="Coming soon")

# ---------------------------------------------------------------- data + model
try:
    history = cached_history(base, quote)
except FXDataError as exc:
    st.error(f"Couldn't get rates for {base}/{quote}: {exc}")
    st.stop()
except Exception:
    st.error("Something went wrong fetching FX data. Please try again in a minute.")
    st.stop()

try:
    events_df = cached_events()
    pair_events = event_dates_for_pair(events_df, base, quote)
except Exception:
    st.warning("Event calendar unavailable; bands shown without event-day widening.")
    events_df = pd.DataFrame(columns=["date", "event", "currency", "source_url"])
    pair_events = []

last_date = history.index[-1].normalize()
past_events = [d for d in pair_events if d <= last_date]
future_events = [d for d in pair_events if d > last_date]
event_mult = estimate_event_mult(history, past_events)
horizon = (pd.Timestamp(today + dt.timedelta(days=90)) - last_date).days
bands = forecast_bands(history, event_dates=future_events, horizon_days=horizon, event_mult=event_mult)
spot = float(history.iloc[-1])

# ---------------------------------------------------------------- free teaser
st.subheader("2. Snapshot")
weeks = weekly_ranges(bands)
next_week = weeks[weeks["week_start"] > last_date - pd.Timedelta(days=last_date.day_of_week)].iloc[0]
t1, t2 = st.columns(2)
t1.metric(f"Current rate (1 {base} → {quote})", f"{spot:,.4f}", help=f"ECB reference rate for {last_date:%d %b %Y}")
t2.metric(
    f"Next week ({next_week['week_start']:%d %b}) likely range, P10–P90",
    f"{next_week['low']:,.4f} – {next_week['high']:,.4f}",
)

# ---------------------------------------------------------------- paywall
paid = (
    st.session_state.get("paid", False)
    or st.query_params.get("paid") == "1"
    or os.environ.get("DEMO_MODE") == "1"
)
if not paid:
    st.subheader("3. Full plan")
    st.info("Unlock the full forecast chart, daily and weekly ranges, and your tranche schedule.")
    link = setting("STRIPE_PAYMENT_LINK")
    if link:
        st.link_button(PRICE_LABEL, link, type="primary")
    else:
        st.button(PRICE_LABEL, disabled=True, help="STRIPE_PAYMENT_LINK is not configured")
    if st.button("I've completed payment"):
        st.session_state["paid"] = True
        st.rerun()
    st.caption("Demo: payment verification mocked.")
    st.stop()

# ---------------------------------------------------------------- results
st.subheader("3. Your plan")
deadline_ts = pd.Timestamp(deadline)
to_deadline = bands[bands.index <= deadline_ts]

fig = go.Figure()
hist = history[history.index >= last_date - pd.Timedelta(days=180)]
fig.add_trace(go.Scatter(x=hist.index, y=hist.values, name="History", line=dict(color="#1f77b4")))
fx_idx = [last_date] + list(to_deadline.index)
fig.add_trace(go.Scatter(x=fx_idx, y=[spot] + list(to_deadline["p90"]), name="P90",
                         line=dict(width=0), showlegend=False, hoverinfo="skip"))
fig.add_trace(go.Scatter(x=fx_idx, y=[spot] + list(to_deadline["p10"]), name="P10–P90 band",
                         fill="tonexty", fillcolor="rgba(255,127,14,0.25)", line=dict(width=0)))
fig.add_trace(go.Scatter(x=fx_idx, y=[spot] + list(to_deadline["p50"]), name="P50 (today's rate)",
                         line=dict(color="#ff7f0e", dash="dash")))
ev_window = events_df[(events_df["date"] > last_date) & (events_df["date"] <= deadline_ts)
                      & events_df["date"].isin(future_events)]
for i, (date, grp) in enumerate(ev_window.groupby("date")):
    fig.add_shape(type="line", x0=date, x1=date, y0=0, y1=1, yref="paper", line=dict(dash="dot", color="grey"))
    fig.add_annotation(x=date, y=1 if i % 2 == 0 else 0.45, yref="paper", text=" / ".join(grp["event"]),
                       showarrow=False,
                       textangle=-90, xanchor="right", yanchor="top", font=dict(size=10))
fig.update_layout(height=480, margin=dict(t=30, b=10), yaxis_title=f"{quote} per {base}",
                  legend=dict(orientation="h", y=-0.15), hovermode="x unified")
st.plotly_chart(fig, width="stretch")

c7, c8 = st.columns(2)
with c7:
    st.markdown("**Next 10 business days**")
    daily = bands.head(10).copy()
    daily.index = daily.index.strftime("%a %d %b")
    st.dataframe(daily.round(4), width="stretch")
with c8:
    st.markdown("**Weekly ranges to your deadline**")
    wk = weekly_ranges(to_deadline).head(13) if not to_deadline.empty else weeks.head(1)
    wk["week_start"] = wk["week_start"].dt.strftime("%d %b %Y")
    st.dataframe(wk.round(4).set_index("week_start"), width="stretch")

try:
    plan, at_risk = make_plan(bands, amount, deadline_ts, tranches=int(tranches), event_dates=future_events)
except ValueError as exc:
    st.error(f"Couldn't build a plan: {exc}")
    st.stop()

c9, c10 = st.columns([2, 1])
with c9:
    st.markdown("**Suggested conversion schedule** (event days avoided)")
    show = plan.copy()
    show.index = show.index.strftime("%a %d %b %Y")
    show["amount"] = show["amount"].map(lambda v: money(v, base))
    st.dataframe(show, width="stretch")
    if len(plan) < tranches:
        st.caption(f"Only {len(plan)} non-event business day(s) before the deadline, "
                   f"so the plan uses {len(plan)} tranche(s) instead of {int(tranches)}.")
c10.metric("Money at risk if you wait to the deadline", money(at_risk, base),
           help="Amount × (1 − P10/P50) at the deadline: the shortfall in a bad-but-plausible (1-in-10) case.")

with st.expander("How this works / model honesty"):
    cov = cached_coverage(base, quote)
    st.markdown(
        f"""
- **P50 is a random walk:** the central line is simply today's rate ({spot:,.4f}). We do not predict direction.
- **Bands come from EWMA volatility:** daily variance is an exponentially weighted average of squared daily
  log returns (λ = 0.94) on 10 years of ECB reference rates. P10/P90 = spot × exp(∓1.2816 × cumulative σ).
- **Event days widen the bands:** on scheduled central-bank decisions and CPI releases for {base}, {quote}
  or USD, that day's variance is multiplied by the estimated event multiplier squared.
  Estimated multiplier for {base}/{quote}: **{event_mult:.2f}×** (from {len(past_events)} past events in the
  calendar; 1.00 means too few past events or no measurable effect).
- **Backtest:** over the last 500 days, the realised 10-day move stayed inside the 80% band
  **{cov:.1%}** of the time (target 80%).
- Rates are ECB reference rates via the Frankfurter API, last updated {last_date:%d %b %Y}.

**Not financial advice.**
"""
    )
    if not ev_window.empty:
        st.markdown("**Events before your deadline**")
        st.dataframe(ev_window.assign(date=ev_window["date"].dt.strftime("%d %b %Y")),
                     hide_index=True, width="stretch",
                     column_config={"source_url": st.column_config.LinkColumn("source")})
