"""FX Timing Monitor (spec v3): plan converting USD, INR or NGN into GBP before a deadline."""
from __future__ import annotations

import copy
import datetime as dt
import importlib
import json
import logging
import os
import re
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

import v3config

st.set_page_config(page_title="FX Timing Monitor", page_icon="💱", layout="wide")

CFG = v3config.load()
MC = CFG["model"]
PLAN_CFG = MC["plan"]
ROOT = Path(__file__).resolve().parent
PAIRS = {f"{v['currency']} → GBP": k for k, v in MC["pairs"].items()}
SYMBOLS = {"GBP": "£", "USD": "$", "INR": "₹", "NGN": "₦"}
DEFAULT_AMOUNT = {"USD": 10_000.0, "INR": 1_000_000.0, "NGN": 10_000_000.0}
ISO3 = {"US": "USA", "GB": "GBR", "IN": "IND", "NG": "NGA"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PRICE_LABEL = "Unlock full plan – £1.99"
FRIENDLY_ERROR = "We couldn't build your forecast right now. Please try again in a few minutes."
FIXTURE_ENV = "FX_BUNDLE_FIXTURE"  # dev only: JSON of synthetic bundles used if pipeline.api is not installed
log = logging.getLogger("fx_app")


def setting(name: str) -> str | None:
    value = os.environ.get(name)
    if value:
        return value
    try:
        return st.secrets.get(name)
    except Exception:
        return None


def gbp(x: float) -> str:
    return f"£{x:,.2f}"


def money(x: float, ccy: str) -> str:
    return f"{SYMBOLS.get(ccy, '')}{x:,.2f}" if ccy in SYMBOLS else f"{x:,.2f} {ccy}"


def fmt_date(d) -> str:
    return pd.Timestamp(d).strftime("%d %b %Y")


# ---------------------------------------------------------------- model + plan (real modules, imported lazily)
@st.cache_data(ttl=MC["app"]["cache_ttl_seconds"], show_spinner="Building your forecast…")
def load_bundle(pair: str, groups: tuple[str, ...] | None = None, vol_kind: str = "harx") -> dict:
    try:
        api = importlib.import_module("pipeline.api")
    except ImportError:
        fixture = os.environ.get(FIXTURE_ENV)
        if not fixture:
            raise
        bundle = json.loads(Path(fixture).read_text())["bundles"][pair]
        return {**bundle, "_synthetic": True}
    return api.get_forecast(pair, groups=list(groups) if groups is not None else None, vol_kind=vol_kind)


def run_plan(bundle: dict, amount: float, deadline: dt.date, tranches: int, appetite: str, cfg: dict) -> dict:
    planner = importlib.import_module("planner")
    return planner.make_plan(bundle, amount, deadline, int(tranches), appetite, cfg=cfg, today=dt.date.today())


def friendly(fn, *args, **kwargs):
    """Call fn; on any failure show a plain message (details go to the server log) and stop the page."""
    try:
        return fn(*args, **kwargs)
    except Exception:
        log.exception("forecast/plan failed")
        st.error(FRIENDLY_ERROR)
        st.stop()


@st.cache_data(ttl=MC["app"]["cache_ttl_seconds"], show_spinner=False)
def warehouse(sql: str, params: tuple = ()) -> pd.DataFrame:
    """Read-only query on the DuckDB warehouse; empty frame if the file or table isn't there yet."""
    path = Path(os.environ.get("WAREHOUSE_PATH", ROOT / "data" / "warehouse.duckdb"))
    if not path.exists():
        return pd.DataFrame()
    try:
        with duckdb.connect(str(path), read_only=True) as con:
            return con.execute(sql, list(params)).df()
    except Exception:
        return pd.DataFrame()


def deadline_day(bundle: dict, deadline: dt.date) -> dict:
    days = [d for d in bundle["days"] if pd.Timestamp(d["date"]).date() <= deadline]
    return days[-1] if days else bundle["days"][0]


# ---------------------------------------------------------------- result sections
def result_card(bundle: dict, plan: dict, ccy: str, deadline: dt.date) -> None:
    if plan.get("protect"):
        st.warning(f"**Protect:** convert {plan['convert_now_share']:.0%} now so that your realistic worst case "
                   f"stays within your {plan['tol']:.1%} tolerance.")
    if plan.get("opportunity"):
        st.success("**Opportunity:** today's rate is above yesterday's 1-day high forecast (P90). "
                   "It may be a good day to convert more.")
    d = plan["direction"]
    with st.container(border=True):
        st.markdown(f"Today you'd receive **{gbp(plan['today_gbp'])}** (mid-market, est. fee "
                    f"{gbp(plan['fee_estimate_gbp'])}).")
        st.markdown(f"By {fmt_date(deadline)}: most likely **{gbp(plan['p50_gbp'])}**. "
                    f"In 19 out of 20 cases between {gbp(plan['lo95_gbp'])} and {gbp(plan['hi95_gbp'])}.")
        st.markdown(f"Worst realistic case: **{gbp(plan['lo95_gbp'])}** ({plan['drop95_deadline']:.1%} less than "
                    f"today). Your tolerance for {ccy}: {plan['tol']:.1%}.")
        line = d["label"].rstrip()
        line += "" if line.endswith((".", "!", "?")) else "."
        if d.get("gate_on"):
            line += (f" This signal was right {d['hit_rate']:.0%} of the time over the last "
                     f"{MC['evaluation']['test_years']} years.")
        st.markdown(line)
        steps = "; ".join(f"{fmt_date(t['date'])}: {money(t['amount'], ccy)}" for t in plan["tranches"])
        st.markdown(f"Plan: Convert {plan['convert_now_share']:.0%} now"
                    + (f", then: {steps}." if steps else "."))
        for r in plan.get("reasons", []):
            st.markdown(f"- {r}")
    cw = bundle.get("calibration_window") or {}
    if cw.get("post_unification_only"):
        unif = MC["calibration"]["ngn_unification_date"]
        st.info(f"NGN: this model uses only data from after the naira's unification on "
                f"{fmt_date(unif)}; its ranges are calibrated on the last {cw.get('n', '?')} business days "
                f"(from {fmt_date(cw['start'])}).")


def details(bundle: dict, plan: dict, amount: float, ccy: str, deadline: dt.date) -> None:
    days = pd.DataFrame(bundle["days"])
    days["date"] = pd.to_datetime(days["date"])
    st.caption(f"Pounds you'd receive for {money(amount, ccy)} at the mid-market rate, before fees.")
    cols = {"lo95": "Low 95%", "p50": "Most likely", "hi95": "High 95%", "lo80": "Low 80%", "hi80": "High 80%"}
    first = days[days["h"] <= 10]
    daily = pd.DataFrame({"Date": first["date"].dt.strftime("%a %d %b %Y")})
    for k, name in cols.items():
        daily[name] = (first[k] * amount).map(gbp)
    daily["Chance of improving"] = first["p_improve"].map(lambda p: f"{p:.0%}")
    st.markdown("**Next 10 business days**")
    st.dataframe(daily, hide_index=True, width="stretch")

    to_dl = days[days["date"].dt.date <= deadline]
    if to_dl.empty:
        to_dl = days.head(1)
    wk = to_dl.groupby(to_dl["date"].dt.to_period("W-SUN").dt.start_time).agg(
        lo95=("lo95", "min"), p50=("p50", "last"), hi95=("hi95", "max"))
    weekly = pd.DataFrame({"Week starting": wk.index.strftime("%d %b %Y"),
                           "Low 95%": (wk["lo95"] * amount).map(gbp).values,
                           "Most likely (end of week)": (wk["p50"] * amount).map(gbp).values,
                           "High 95%": (wk["hi95"] * amount).map(gbp).values})
    st.markdown("**Weekly ranges to your deadline**")
    st.dataframe(weekly, hide_index=True, width="stretch")

    if plan["tranches"]:
        st.markdown("**Conversion schedule**")
        st.dataframe(pd.DataFrame([{"Date": fmt_date(t["date"]), "Amount": money(t["amount"], ccy),
                                    "Why this day": t.get("reason", "")} for t in plan["tranches"]]),
                     hide_index=True, width="stretch")


def why(bundle: dict, pair: str, deadline: dt.date) -> None:
    ccy, country = MC["pairs"][pair]["currency"], MC["pairs"][pair]["country"]
    st.markdown("**What drives the width of the range** (contribution to log-volatility at 10 business days; "
                "positive = wider range)")
    contrib = pd.Series(bundle.get("contributions") or {}, dtype=float)
    if contrib.empty:
        st.caption("No contribution breakdown for this model.")
    else:
        contrib = contrib.reindex(contrib.abs().sort_values(ascending=False).index)
        st.dataframe(pd.DataFrame({"Feature group": contrib.index, "Contribution": contrib.round(3).values}),
                     hide_index=True, width="stretch")

    last = deadline_day(bundle, deadline)
    st.markdown(f"**Direction signal:** {'ON' if last.get('gate_on') else 'OFF'} for your deadline "
                f"(historical hit rate {last.get('hit_rate', float('nan')):.0%}). When OFF the most likely value "
                "is today's rate.")
    gate = bundle.get("gate") or {}
    if gate:
        g = pd.DataFrame([{"Horizon (business days)": int(h), "Signal on": "yes" if v["gate_on"] else "no",
                           "Out-of-sample R²": round(v["oos_r2"], 4), "Hit rate": f"{v['hit_rate']:.0%}"}
                          for h, v in gate.items()]).sort_values("Horizon (business days)")
        st.dataframe(g, hide_index=True, width="stretch")

    st.markdown("**Scheduled events before your deadline**")
    ev = pd.DataFrame(bundle.get("events") or [], columns=["date", "event", "event_type", "currency", "source_url"])
    ev = ev[pd.to_datetime(ev["date"]).dt.date <= deadline]
    if ev.empty:
        st.caption("No scheduled events in the window.")
    else:
        st.dataframe(ev, hide_index=True, width="stretch",
                     column_config={"source_url": st.column_config.LinkColumn("Source")})

    st.markdown("**News pulse (GDELT)** — context, not used in the model")
    news = warehouse("SELECT date, query, volume, tone FROM gdelt_daily WHERE currency = ? "
                     "ORDER BY date DESC LIMIT 30", (ccy,))
    if news.empty:
        st.caption("No news-pulse data in the warehouse yet.")
    else:
        st.dataframe(news, hide_index=True, width="stretch")

    st.markdown(f"**Slow-moving country risk ({country})** — context, not used in the model")
    risk = warehouse("SELECT indicator, max_by(value, date) AS value, max(date) AS date, "
                     "max_by(source, date) AS source FROM context_slow WHERE country IN (?, ?) "
                     "GROUP BY indicator ORDER BY indicator", (country, ISO3.get(country, country)))
    if risk.empty:
        st.caption("No country-risk data in the warehouse yet.")
    else:
        st.dataframe(risk, hide_index=True, width="stretch")

    st.markdown("**Data freshness**")
    fresh = pd.DataFrame(bundle.get("freshness") or [])
    if fresh.empty:
        st.caption("No freshness information.")
    else:
        st.dataframe(fresh, hide_index=True, width="stretch")
    cm, cw = bundle.get("coverage_monitor") or {}, bundle.get("calibration_window") or {}
    st.caption(f"Model {bundle.get('model')} · forecast as of {bundle.get('as_of')} · config {bundle.get('config_hash')}"
               f" · calibrated on {cw.get('start')} to {cw.get('end')} ({cw.get('n')} days)"
               + (f" · last {cm['n']} forecasts inside the 95% range: {cm['rolling95']:.0%}"
                  + (" (outside target, under review)" if cm.get("flag") else "") if cm.get("n") else "")
               + ". Not financial advice.")


def admin(pair: str, amount: float, deadline: dt.date, tranches: int, appetite: str) -> None:
    st.subheader("Admin")
    all_groups = list(CFG["features"]["groups"])
    with st.form("admin"):
        groups = st.multiselect("Feature groups in the volatility model", all_groups, default=all_groups)
        cols = st.columns(len(PLAN_CFG["appetite"]))
        mults = {k: c.number_input(f"{k} multiplier", 0.0, 5.0, float(v), 0.1)
                 for c, (k, v) in zip(cols, PLAN_CFG["appetite"].items())}
        st.form_submit_button("Re-run")
    cfg = copy.deepcopy(CFG)
    cfg["model"]["plan"]["appetite"] = mults
    sel = None if set(groups) == set(all_groups) else tuple(sorted(groups))
    harx = friendly(load_bundle, pair, sel, "harx")
    ewma = friendly(load_bundle, pair, None, "ewma")
    plans = {name: friendly(run_plan, b, amount, deadline, tranches, appetite, cfg)
             for name, b in (("HAR-X (selected groups)", harx), ("EWMA baseline", ewma))}
    rows = {}
    for (name, p), b in zip(plans.items(), (harx, ewma)):
        d = deadline_day(b, deadline)
        rows[name] = {"model": b.get("model"), "sigma at deadline": f"{d['sigma']:.4f}",
                      "low 95% (£)": gbp(p["lo95_gbp"]), "most likely (£)": gbp(p["p50_gbp"]),
                      "high 95% (£)": gbp(p["hi95_gbp"]), "tolerance": f"{p['tol']:.1%}",
                      "convert now": f"{p['convert_now_share']:.0%}", "combined worst case": f"{p['worst_case_95']:.1%}"}
    st.markdown("**HAR-X vs EWMA baseline**")
    st.dataframe(pd.DataFrame(rows), width="stretch")
    st.markdown("**Contributions (selected groups)**")
    st.json(harx.get("contributions") or {})
    try:
        trace = importlib.import_module("pipeline.trace").make_trace(harx)
        st.download_button("Download trace JSON", json.dumps(trace, indent=1, default=str),
                           file_name=f"trace_{pair}_{harx.get('as_of')}.json", mime="application/json")
    except Exception:
        log.exception("trace failed")
        st.info("Trace export isn't available right now.")


# ---------------------------------------------------------------- login (mocked)
st.title("FX Timing Monitor")
st.caption("Plan converting money into pounds before a deadline, with honest ranges instead of predictions.")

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
st.subheader("1. Your conversion")
today = dt.date.today()
tr = PLAN_CFG["tranches"]
appetites = list(PLAN_CFG["appetite"])
c1, c2, c3 = st.columns(3)
pair = PAIRS[c1.selectbox("Currency pair", list(PAIRS))]
ccy = MC["pairs"][pair]["currency"]
amount = c2.number_input(f"Amount ({ccy})", min_value=1.0, value=DEFAULT_AMOUNT.get(ccy, 10_000.0),
                         step=DEFAULT_AMOUNT.get(ccy, 10_000.0) / 20, format="%.2f", key=f"amount_{ccy}")
deadline = c3.date_input("Deadline", value=today + dt.timedelta(days=30), min_value=today + dt.timedelta(days=1),
                         max_value=today + dt.timedelta(days=MC["max_deadline_days"]))
c4, c5 = st.columns(2)
tranches = c4.number_input("Number of tranches", tr["min"], tr["max"], tr["default"])
appetite = c5.radio("Risk appetite", appetites, index=appetites.index(PLAN_CFG["default_appetite"]), horizontal=True)

bundle = friendly(load_bundle, pair)
if bundle.get("_synthetic"):
    st.warning("SYNTHETIC DATA: demo bundle, not a real forecast.")

st.subheader("2. Snapshot")
st.metric(f"Mid-market rate (1 {ccy} → GBP)", f"£{bundle['spot']:.6g}",
          help=f"Latest rate, dated {fmt_date(bundle['spot_date'])}")

if st.query_params.get("admin") == "1":
    admin(pair, amount, deadline, int(tranches), appetite)
    st.stop()

# ---------------------------------------------------------------- paywall
paid = (
    st.session_state.get("paid", False)
    or st.query_params.get("paid") == "1"
    or os.environ.get("DEMO_MODE") == "1"
)
if not paid:
    st.subheader("3. Full plan")
    st.info("Unlock your plan: expected pounds at your deadline, realistic worst case, and a tranche schedule.")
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
plan = friendly(run_plan, bundle, amount, deadline, int(tranches), appetite, CFG)
result_card(bundle, plan, ccy, deadline)
with st.expander("See details"):
    details(bundle, plan, amount, ccy, deadline)
with st.expander("Why this forecast"):
    why(bundle, pair, deadline)
