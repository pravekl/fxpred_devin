"""FX Timing Monitor (spec v3): plan converting USD, INR or NGN into GBP before a deadline."""
from __future__ import annotations

import copy
import datetime as dt
import importlib
import json
import logging
import math
import os
import re
from pathlib import Path

from html import escape

import duckdb
import pandas as pd
import streamlit as st

import v3config
from connectors import events_upcoming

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
GREEN, RED = "#1a7f37", "#cf222e"
OUTLOOK_COLOURS = [("2%+ cheaper", "#8bb4e3", "#0b1f45"), ("Slightly cheaper", "#d6e4f5", "#0b1f45"),
                   ("Slightly more expensive", "#5f7393", "#ffffff"), ("2%+ more expensive", "#0b1f45", "#ffffff")]
CSS = (
    "<style>"
    ".fx-snap{display:flex;gap:48px;flex-wrap:wrap;padding:6px 4px}"
    ".fx-snap .k{font-size:.9rem;opacity:.75}.fx-snap .v{font-size:2.3rem;font-weight:700;line-height:1.2}"
    ".fx-tbl th.grp{text-align:center;border-bottom:2px solid rgba(128,128,128,.35)}"
    ".fx-tbl .ev{opacity:.7;font-size:.78rem}"
    ".fx-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(175px,1fr));gap:10px;margin:4px 0 14px}"
    ".fx-cell{border:1px solid rgba(128,128,128,.35);border-radius:12px;padding:10px 12px;line-height:1.35}"
    ".fx-cell .d{font-weight:700;font-size:1rem}.fx-cell .s,.fx-ev .s{opacity:.7;font-size:.72rem}"
    ".fx-cell .lbl{opacity:.65;font-size:.72rem;margin-top:8px;text-transform:uppercase;letter-spacing:.03em}"
    ".fx-cell .big{font-size:1.35rem}"
    ".fx-ev{margin-top:8px;padding:5px 8px;border-radius:8px;font-size:.78rem;line-height:1.3}"
    ".fx-ev.High{background:rgba(207,34,46,.10);border-left:3px solid #cf222e}"
    ".fx-ev.Medium{background:rgba(212,167,44,.14);border-left:3px solid #d4a72c}"
    ".fx-more summary{cursor:pointer;font-size:.75rem;margin-top:6px;color:#0969da}"
    ".fx-row .evs{grid-column:2/4;margin-top:-6px}.fx-row .evs .fx-ev{display:inline-block;margin-right:6px}"
    ".fx-tbl{width:100%;border-collapse:collapse;font-size:.92rem;margin-bottom:8px}"
    ".fx-tbl th,.fx-tbl td{padding:6px 10px;border-bottom:1px solid rgba(128,128,128,.25);text-align:right}"
    ".fx-tbl th:first-child,.fx-tbl td:first-child{text-align:left}.fx-tbl tr.tot td{font-weight:700}"
    f".up{{color:{GREEN};font-weight:600}}.down{{color:{RED};font-weight:600}}"
    ".fx-row{display:grid;grid-template-columns:120px 1fr 190px;gap:14px;align-items:center;margin:10px 0}"
    ".fx-bar{display:flex;height:32px;border-radius:8px;overflow:hidden;font-size:.82rem;font-weight:600}"
    ".fx-bar div{display:flex;align-items:center;justify-content:center}"
    ".fx-r{text-align:right;font-size:.85rem;line-height:1.3}"
    ".fx-leg{font-size:.82rem;opacity:.85}.fx-leg span{display:inline-block;width:12px;height:12px;"
    "border-radius:3px;margin:0 5px 0 14px;vertical-align:middle}"
    "</style>"
)


def html(s: str) -> None:
    """Raw HTML block; '$' is entity-escaped so Streamlit doesn't treat it as LaTeX."""
    st.markdown(s.replace("$", "&#36;"), unsafe_allow_html=True)


def md(s: str) -> str:
    return s.replace("$", "\\$")


def per_gbp(rate: float, ccy: str) -> str:
    """Foreign currency per £1 for a GBP-per-foreign rate."""
    x = 1.0 / rate
    return f"{SYMBOLS.get(ccy, '')}{x:,.4f}" if x < 10 else f"{SYMBOLS.get(ccy, '')}{x:,.2f}"


def gbp0(x: float) -> str:
    return f"£{x:,.0f}"


def diff(x: float, digits: int = 0) -> str:
    cls, sign = ("up", "+") if x >= 0 else ("down", "−")
    return f'<span class="{cls}">{sign}£{abs(x):,.{digits}f}</span>'


def by_date(bundle: dict) -> dict:
    return {str(d["date"])[:10]: d for d in bundle["days"]}


def parse_amount(text: str) -> float | None:
    text = text.strip()
    if not re.fullmatch(r"(\d+|\d{1,3}(,\d{3})+|\d{1,2}(,\d{2})*,\d{3})(\.\d+)?", text):
        return None
    try:
        x = float(text.replace(",", ""))
    except ValueError:
        return None
    return x if x > 0 and x == x and x != float("inf") else None


@st.cache_data(ttl=MC["app"]["cache_ttl_seconds"], show_spinner=False)
def upcoming_events(pair: str) -> pd.DataFrame:
    df = warehouse("SELECT * FROM events_upcoming")
    if df.empty:
        try:
            df = events_upcoming.load()
        except Exception:
            log.exception("upcoming events unavailable")
            return pd.DataFrame()
    return events_upcoming.for_pair(df.fillna(""), pair)


def event_chips(evs: pd.DataFrame) -> str:
    """Most important event in full; the rest behind 'See more'."""
    if evs is None or evs.empty:
        return ""
    def chip(r) -> str:
        return (f'<div class="fx-ev {escape(r["impact_prior"])}" title="{escape(r.get("ui_detail", ""))}">'
                f'<b>{escape(r["impact_prior"])}</b> · {escape(r["title"])}<br>'
                f'<span class="s">{escape(r.get("ui_label", ""))}</span></div>')
    rows = [r for _, r in evs.iterrows()]
    more = "".join(chip(r) for r in rows[1:])
    more = f'<details class="fx-more"><summary>See more ({len(rows) - 1})</summary>{more}</details>' if more else ""
    return chip(rows[0]) + more


def events_between(evs: pd.DataFrame, start: dt.date, end: dt.date) -> pd.DataFrame:
    if evs is None or evs.empty:
        return pd.DataFrame()
    bd = pd.to_datetime(evs["bday"]).dt.date
    return evs[(bd > start) & (bd <= end)].sort_values(["_rank", "_breadth", "_conf"], ascending=False)


def calendar(bundle: dict, amount: float, ccy: str, evs: pd.DataFrame) -> None:
    today_gbp = amount * bundle["spot"]
    cells = []
    for d in [d for d in bundle["days"] if pd.Timestamp(d["date"]).date() > dt.date.today()][:10]:
        day = pd.Timestamp(d["date"]).date()
        lo, hi = amount * d["lo95"] - today_gbp, amount * d["hi95"] - today_gbp
        chips = event_chips(events_between(evs, day - dt.timedelta(days=1), day))
        cells.append(f'<div class="fx-cell"><div class="d">{day:%a} {fmt_date(day)}</div>'
                     f'<div class="lbl">Low (95%)</div><div class="big">{diff(lo)}</div>'
                     f'<div class="lbl">High (95%)</div><div class="big">{diff(hi)}</div>{chips}</div>')
    st.markdown(md(f"**Next 10 business days** · gain/loss vs {gbp(today_gbp)} today"))
    html(f'{CSS}<div class="fx-cards">{"".join(cells)}</div>')


def snapshot(bundle: dict, amount: float, ccy: str) -> None:
    fee = amount * bundle["spot"] * MC["pairs"][bundle["pair"]]["fee_estimate_pct"]
    with st.container(border=True):
        html(f'{CSS}<div class="fx-snap"><div><div class="k">Rate today</div>'
             f'<div class="v">£1 = {per_gbp(bundle["spot"], ccy)}</div></div>'
             f'<div><div class="k">You get today for {money(amount, ccy)}</div>'
             f'<div class="v">{gbp(amount * bundle["spot"])}</div></div></div>')
        st.caption(md(f"Rate dated {fmt_date(bundle['spot_date'])}. Before fees (est. {gbp(fee)})."))


def plan_table(bundle: dict, plan: dict, ccy: str) -> None:
    spot, days = bundle["spot"], by_date(bundle)
    head = "<tr><th>When</th><th>Convert</th><th>You get</th><th>vs today</th></tr>"
    rows, tot_amt, tot_lo, tot_hi = [], 0.0, 0.0, 0.0
    if plan["convert_now_amount"] > 0:
        a = plan["convert_now_amount"]
        rows.append(f"<tr><td>Today</td><td>{money(a, ccy)}</td><td>{gbp(a * spot)}</td><td>—</td></tr>")
        tot_amt, tot_lo, tot_hi = a, a * spot, a * spot
    for t in plan["tranches"]:
        d, a = days.get(str(t["date"])[:10]), t["amount"]
        if d is None:
            continue
        lo, hi, now = a * d["lo95"], a * d["hi95"], a * spot
        rows.append(f"<tr><td>{fmt_date(t['date'])}</td><td>{money(a, ccy)}</td>"
                    f"<td>{gbp(lo)}–{gbp(hi)}</td><td>{diff(lo - now, 2)} / {diff(hi - now, 2)}</td></tr>")
        tot_amt, tot_lo, tot_hi = tot_amt + a, tot_lo + lo, tot_hi + hi
    today = tot_amt * spot
    rows.append(f'<tr class="tot"><td>Total</td><td>{money(tot_amt, ccy)}</td>'
                f"<td>{gbp(tot_lo)}–{gbp(tot_hi)}</td><td>{diff(tot_lo - today, 2)} / {diff(tot_hi - today, 2)}</td></tr>")
    st.markdown("**Your plan** · 95% range per date; the total adds these up, so it is wider than 95%")
    html(f'{CSS}<table class="fx-tbl">{head}{"".join(rows)}</table>')


def result_card(bundle: dict, plan: dict, ccy: str, deadline: dt.date, amount: float) -> None:
    if plan.get("protect"):
        st.warning(f"**Protect:** convert {plan['convert_now_share']:.0%} now. A fall bigger than your "
                   f"{plan['tol']:.1%} tolerance is possible by {fmt_date(deadline)}.")
    if plan.get("opportunity"):
        st.success("**Opportunity:** today's rate is better than yesterday's 1-day forecast high (P90).")
    d = plan["direction"]
    with st.container(border=True):
        line = d["label"].rstrip()
        line += "" if line.endswith((".", "!", "?")) else "."
        if d.get("gate_on"):
            line += (f" This signal was right {d['hit_rate']:.0%} of the time over the last "
                     f"{MC['evaluation']['test_years']} years.")
        st.caption(line)
        calendar(bundle, amount, ccy, upcoming_events(bundle["pair"]))
        plan_table(bundle, plan, ccy)
    cw = bundle.get("calibration_window") or {}
    if cw.get("post_unification_only"):
        unif = MC["calibration"]["ngn_unification_date"]
        st.info(f"NGN: this model uses only data from after the naira's unification on "
                f"{fmt_date(unif)}; its ranges are calibrated on the last {cw.get('n', '?')} business days "
                f"(from {fmt_date(cw['start'])}).")


def _phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def outlook_probs(d: dict, spot: float, large: float) -> list[float]:
    """P(£1 costs 2%+ less, slightly less, slightly more, 2%+ more) from the day's calibrated 95% band."""
    lo, hi = math.log(d["lo95"] / spot), math.log(d["hi95"] / spot)
    c, s = (lo + hi) / 2, max((hi - lo) / (2 * 1.959964), 1e-12)
    dearer = 1 - d["p_improve"]  # model's calibrated P(rate falls), i.e. £1 costs more foreign currency
    dearer_large = min(_phi((-math.log(1 + large) - c) / s), dearer)
    cheaper_large = min(1 - _phi((-math.log(1 - large) - c) / s), 1 - dearer)
    return [cheaper_large, 1 - dearer - cheaper_large, dearer - dearer_large, dearer_large]


def details(bundle: dict, plan: dict, amount: float, ccy: str, deadline: dt.date) -> None:
    ocfg = MC["app"]["outlook"]
    large = float(ocfg["large_move"])
    by_h = {d["h"]: d for d in bundle["days"]}
    dl = deadline_day(bundle, deadline)
    rows = [(r["bd"], r["label"], False) for r in ocfg["horizons"] if r["bd"] < dl["h"] and r["bd"] in by_h]
    near = "" if pd.Timestamp(dl["date"]).date() == deadline else " (nearest forecast day)"
    rows.append((dl["h"], f"Deadline<br><small>{fmt_date(dl['date'])}{near}</small>", True))
    st.markdown(f"**Outlook: will £1 cost more or less {ccy} than today?**")
    st.caption(f"Chance that £1 costs more {ccy} than today (bad for you) at each date. "
               f"A large move is {large:.0%} or more.")
    out, evs, prev = [], upcoming_events(bundle["pair"]), dt.date.today()
    for h, label, bold in rows:
        d = by_h[h]
        day = pd.Timestamp(d["date"]).date()
        chips, prev = event_chips(events_between(evs, prev, day)), day
        probs = outlook_probs(d, bundle["spot"], large)
        segs = "".join(
            f'<div style="width:{p * 100:.2f}%;background:{bg};color:{fg}">{f"{p:.0%}" if p >= 0.06 else ""}</div>'
            for p, (_, bg, fg) in zip(probs, OUTLOOK_COLOURS))
        w = "font-weight:700" if bold else ""
        out.append(f'<div class="fx-row"><div style="{w}">{label}</div><div class="fx-bar">{segs}</div>'
                   f'<div class="fx-r" style="{w}">{probs[2] + probs[3]:.0%} more expensive ·<br>'
                   f"{gbp0(amount * d['lo95'])}–{gbp0(amount * d['hi95'])}</div>"
                   f'{f"<div class=evs>{chips}</div>" if chips else ""}</div>')
    legend = "".join(f'<span style="background:{bg}"></span>{name}' for name, bg, _ in OUTLOOK_COLOURS)
    html(f'{CSS}{"".join(out)}<div class="fx-leg">{legend}</div>')
    st.caption(f"Right: chance £1 costs more {ccy}, and the 95% range of pounds you'd receive for "
               f"{md(money(amount, ccy))}, before fees.")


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
                f"(historical hit rate {last.get('hit_rate', float('nan')):.0%}). When OFF the ranges "
                "are centred on today's rate.")
    gate = bundle.get("gate") or {}
    if gate:
        g = pd.DataFrame([{"Horizon (business days)": int(h), "Signal on": "yes" if v["gate_on"] else "no",
                           "Out-of-sample R²": round(v["oos_r2"], 4), "Hit rate": f"{v['hit_rate']:.0%}"}
                          for h, v in gate.items()]).sort_values("Horizon (business days)")
        st.dataframe(g, hide_index=True, width="stretch")

    st.markdown("**Scheduled events before your deadline**")
    ev = pd.DataFrame(bundle.get("events") or [], columns=["date", "event", "event_type", "currency", "source_url"])
    ev = ev[pd.to_datetime(ev["date"]).dt.date <= deadline].assign(date=lambda x: x["date"].map(fmt_date))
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
        st.dataframe(news.assign(date=news["date"].map(fmt_date)), hide_index=True, width="stretch")

    st.markdown(f"**Slow-moving country risk ({country})** — context, not used in the model")
    risk = warehouse("SELECT indicator, max_by(value, date) AS value, max(date) AS date, "
                     "max_by(source, date) AS source FROM context_slow WHERE country IN (?, ?) "
                     "GROUP BY indicator ORDER BY indicator", (country, ISO3.get(country, country)))
    if risk.empty:
        st.caption("No country-risk data in the warehouse yet.")
    else:
        st.dataframe(risk.assign(date=risk["date"].map(fmt_date)), hide_index=True, width="stretch")

    st.markdown("**Data freshness**")
    fresh = pd.DataFrame(bundle.get("freshness") or [])
    if fresh.empty:
        st.caption("No freshness information.")
    else:
        st.dataframe(fresh, hide_index=True, width="stretch")
    cm, cw = bundle.get("coverage_monitor") or {}, bundle.get("calibration_window") or {}
    st.caption(f"Model {bundle.get('model')} · forecast as of {fmt_date(bundle.get('as_of'))} · config {bundle.get('config_hash')}"
               f" · calibrated on {fmt_date(cw.get('start'))} to {fmt_date(cw.get('end'))} ({cw.get('n')} days)"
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
h_title, h_email, h_out = st.columns([8, 3, 1], vertical_alignment="center")
h_title.title("FX Timing Monitor")
if "email" in st.session_state:
    h_email.markdown(f"<div style='text-align:right'>{st.session_state['email']}</div>", unsafe_allow_html=True)
    if h_out.button("Sign out"):
        st.session_state.clear()
        st.rerun()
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


# ---------------------------------------------------------------- inputs
st.subheader("1. Your conversion")
today = dt.date.today()
tr = PLAN_CFG["tranches"]
appetites = list(PLAN_CFG["appetite"])
c1, c2, c3 = st.columns(3)
pair = PAIRS[c1.selectbox("Currency pair", list(PAIRS))]
ccy = MC["pairs"][pair]["currency"]
amount = parse_amount(c2.text_input(f"Amount ({ccy})", value=f"{DEFAULT_AMOUNT.get(ccy, 10_000.0):,.0f}",
                                    key=f"amount_{ccy}"))
if amount is None:
    st.error("Please enter a positive amount, e.g. 10,000.")
    st.stop()
c2.caption(md(money(amount, ccy)))
deadlines = [today + dt.timedelta(days=i) for i in range(1, MC["max_deadline_days"] + 1)]
deadline = c3.selectbox("Deadline", deadlines, index=min(29, len(deadlines) - 1), format_func=fmt_date)
c4, c5 = st.columns(2)
tranches = c4.number_input("Number of tranches", tr["min"], tr["max"], tr["default"])
appetite = c5.radio("Risk appetite (optional)", appetites, index=None, horizontal=True, format_func=str.capitalize,
                    help=f"Leave blank to use {PLAN_CFG['default_appetite']}.") or PLAN_CFG["default_appetite"]

bundle = friendly(load_bundle, pair)
if bundle.get("_synthetic"):
    st.warning("SYNTHETIC DATA: demo bundle, not a real forecast.")

st.subheader("2. Snapshot")
snapshot(bundle, amount, ccy)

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
result_card(bundle, plan, ccy, deadline, amount)
with st.expander("See details"):
    details(bundle, plan, amount, ccy, deadline)
with st.expander("Why this forecast"):
    why(bundle, pair, deadline)
