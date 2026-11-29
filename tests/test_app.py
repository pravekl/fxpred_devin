import datetime as dt
import re
from pathlib import Path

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
    return "\n".join(m.value for m in at.markdown)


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
    assert "Today you'd receive" not in text(at)
    assert any("Unlock" in b.label for b in at.button)
    next(b for b in at.button if b.label == "I've completed payment").click().run()
    assert "Today you'd receive" in text(at)


def test_query_param_paid_unlocks():
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["email"] = "a@b.com"
    at.query_params["paid"] = "1"
    at.run()
    assert "Today you'd receive" in text(at)


@pytest.mark.parametrize("pair", ["USDGBP", "INRGBP", "NGNGBP"])
def test_result_card_sentences(pair):
    at = run(pair=pair)
    assert not at.exception
    t = text(at)
    ccy = pair[:3]
    assert re.search(r"Today you'd receive \*\*£[\d,]+\.\d\d\*\* \(mid-market, est\. fee £[\d,]+\.\d\d\)\.", t)
    assert re.search(r"By \d\d \w{3} \d{4}: most likely \*\*£[\d,.]+\*\*\. "
                     r"In 19 out of 20 cases between £[\d,.]+ and £[\d,.]+\.", t)
    assert re.search(rf"Worst realistic case: \*\*£[\d,.]+\*\* \([\d.]+% less than today\)\. "
                     rf"Your tolerance for {ccy}: [\d.]+%\.", t)
    assert re.search(r"Plan: Convert \d+% now(, then: .+)?\.", t)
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
    assert any("Protect" in w.value for w in usd.warning) == plan["protect"]


def test_details_and_why_tables():
    at = run()
    labels = [e.label for e in at.expander]
    assert "See details" in labels and "Why this forecast" in labels
    cols = [list(df.value.columns) for df in at.dataframe]
    assert ["Date", "Low 95%", "Most likely", "High 95%", "Low 80%", "High 80%", "Chance of improving"] in cols
    assert any("Week starting" in c for c in cols)
    assert any("Feature group" in c for c in cols)
    assert "context, not used in the model" in text(at)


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
