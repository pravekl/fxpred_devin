import datetime as dt
import re
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from tests import app_fakes

APP = str(Path(__file__).resolve().parent.parent / "app.py")
PAIR_LABELS = {"USDGBP": "USD → GBP", "INRGBP": "INR → GBP", "NGNGBP": "NGN → GBP"}


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("FX_BUNDLE_FIXTURE", raising=False)
    app_fakes.install(monkeypatch)
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def run(paid=True, admin=False, pair="USDGBP", login=True):
    at = AppTest.from_file(APP, default_timeout=30)
    if login:
        at.session_state["email"] = "a@b.com"
    if paid:
        at.session_state["paid"] = True
    if admin:
        at.query_params["admin"] = "1"
    at.run()
    if login and pair != "USDGBP":
        at.selectbox[0].select(PAIR_LABELS[pair]).run()
    return at


def text(at) -> str:
    return "\n".join([m.value for m in at.markdown] + [c.value for c in at.caption])


def test_login_rejects_bad_email_then_accepts():
    at = run(login=False)
    at.text_input[0].input("nope")
    at.button[0].click().run()
    assert at.error and "valid email" in at.error[0].value
    at.text_input[0].input("me@example.com")
    at.button[0].click().run()
    assert at.session_state["email"] == "me@example.com"
    assert at.selectbox[0].label == "Currency pair"


def test_paywall_blocks_until_paid():
    at = run(paid=False)
    assert "Your plan" not in text(at)
    assert any("Unlock" in b.label for b in at.button)
    next(b for b in at.button if b.label == "I've completed payment").click().run()
    assert 'class="fx-step' in text(at)


def test_query_param_paid_unlocks():
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["email"] = "a@b.com"
    at.query_params["paid"] = "1"
    at.run()
    assert 'class="fx-step' in text(at)


@pytest.mark.parametrize("pair", ["USDGBP", "INRGBP", "NGNGBP"])
def test_result_card_sentences(pair):
    at = run(pair=pair)
    assert not at.exception
    t = text(at)
    ccy = pair[:3]
    assert re.search(r"Rate today</div><div class=\"v\">£1 = \S+[\d,.]+</div>", t)
    assert re.search(r"You get today for \S+[\d,]+\.\d\d</div><div class=\"v\">£[\d,]+\.\d\d<", t)
    assert "mid-market" not in t.lower() and "dearer" not in t.lower()
    assert "most likely" not in t.lower() and "worst realistic" not in t.lower()
    assert t.count('class="fx-cell"') == 10 and "Low (95%)" in t and "High (95%)" in t
    assert "<th>£1 =</th>" not in t and 'class="fx-step' in t and "What to do" in t
    assert "Following weeks" in t and t.count("<tr><td>") >= 8 and "<b>High</b>" not in t
    assert "Protect" not in t and "wider than 95%" not in t and "Right: chance" not in t
    assert re.search(r"\d\d \w{3} \d{4}", t)
    hit_line = "This signal was right 56% of the time over the last 2 years."
    assert (hit_line in t) == (pair == "INRGBP")  # gate ON only in the INR fixture
    infos = " ".join(i.value for i in at.info)
    assert ("after the naira's unification" in infos) == (pair == "NGNGBP")
    assert any("SYNTHETIC" in w.value for w in at.warning)


def test_banners():
    ngn = run(pair="NGNGBP")  # fixture: spot above yesterday's 1-day P90
    assert any("Opportunity" in s.value for s in ngn.success)
    usd = run()
    plan = app_fakes.make_plan(app_fakes.fixture_bundle("USDGBP"), 10_000,
                               dt.date.today() + dt.timedelta(days=30), 4, "balanced")
    now = plan["convert_now_amount"]
    assert (f"${now:,.2f} today" in text(usd)) == (now > 0)
    assert not any("Protect" in w.value for w in usd.warning)


def test_details_and_why_tables():
    at = run()
    labels = [e.label for e in at.expander]
    assert "See details" in labels and "Why this forecast" not in labels
    assert text(at).count('class="fx-row"') >= 2 and "2%+ more expensive" in text(at)
    assert "Feature group" not in text(at)


def test_no_charts_and_no_plotly():
    at = run()
    assert not at.get("plotly_chart") and not at.get("vega_lite_chart") and not at.get("arrow_line_chart")
    src = Path(APP).read_text()
    assert "plotly" not in src and "fx." not in src and "CNY" not in src and "EUR" not in src


def test_admin_page_loads():
    at = run(admin=True, paid=False)
    assert not at.exception
    assert any(s.value == "Admin" for s in at.subheader)
    assert at.get("download_button")
    assert at.multiselect[0].label.startswith("Feature groups")
    at.multiselect[0].unselect("gpr")
    next(b for b in at.button if b.label == "Re-run").click().run()
    assert not at.exception


def test_friendly_error_when_forecast_fails(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("secret internal detail")

    app_fakes.install(monkeypatch, get_forecast=boom)
    at = run()
    assert not at.exception
    assert at.error and "couldn't build your forecast" in at.error[0].value
    assert "secret internal detail" not in str([e.value for e in at.error])


def test_friendly_error_when_plan_fails(monkeypatch):
    def boom(*a, **k):
        raise ValueError("bad")

    app_fakes.install(monkeypatch, make_plan=boom)
    at = run()
    assert not at.exception and at.error and "couldn't build your forecast" in at.error[0].value


def test_amount_with_commas_and_optional_appetite():
    at = run()
    assert at.radio[0].value is None  # appetite is optional; planner falls back to the default
    at.text_input[0].input("1,234,567").run()
    assert not at.exception and "1,234,567.00" in text(at)
    at.text_input[0].input("1,00,000").run()
    assert not at.error and "100,000.00" in text(at)
    at.text_input[0].input("abc").run()
    assert at.error and "positive amount" in at.error[0].value


def test_deadline_options_formatted():
    at = run()
    dl = at.selectbox[1]
    assert dl.label == "Deadline" and re.fullmatch(r"\d\d \w{3} \d{4}", dl.format_func(dl.options[0]) if callable(getattr(dl, "format_func", None)) else dl.options[0])


def test_upcoming_events_shown_with_see_more(monkeypatch, tmp_path):
    import streamlit as st
    from connectors import events_upcoming as eu
    b = app_fakes.fixture_bundle("USDGBP")
    day = next(d["date"] for d in b["days"] if pd.Timestamp(d["date"]).date() > dt.date.today())
    rows = [[f"e{i}", "USDGBP", day, imp, aff, "high", title, "https://x", "Could mean more or fewer GBP", ""]
            for i, (imp, aff, title) in enumerate([("Medium", "USDGBP", "Narrow medium"),
                                                     ("High", "USDGBP;INRGBP;NGNGBP", "Wide high"),
                                                     ("High", "USDGBP", "Narrow high"),
                                                     ("Low", "USDGBP", "Hidden low")])]
    csv = tmp_path / "ev.csv"
    pd.DataFrame(rows, columns=["event_id", "pair", "date", "impact_prior", "affects_pairs", "label_confidence",
                                "title", "source_url", "ui_label", "ui_detail"]).to_csv(csv, index=False)
    monkeypatch.setattr(eu, "CSV", csv)
    monkeypatch.setenv("WAREHOUSE_PATH", str(tmp_path / "none.duckdb"))
    st.cache_data.clear()
    t = text(run())
    st.cache_data.clear()
    cell = t.split('class="fx-cell"')[1]
    assert cell.index("Wide high") < cell.index("See more (2)") < cell.index("Narrow high")
    assert "Hidden low" not in t
