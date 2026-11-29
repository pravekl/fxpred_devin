import io
from datetime import date

import pandas as pd

from connectors import _db, gdelt_doc, gdelt_gkg


def _row(themes, locations, tone):
    r = [""] * 27
    r[7], r[9], r[15] = themes, locations, f"{tone},1,1,0,10"
    return "\t".join(r)


def test_classify_rules():
    assert gdelt_gkg.classify("ECON_WORLDCURRENCIES_US_DOLLAR;TAX_X", "") == ["USD"]
    assert gdelt_gkg.classify("ECON_WORLDCURRENCIES_DOLLARS", "1#Canada#CA#CA#0#0#x") == []
    assert gdelt_gkg.classify("ECON_WORLDCURRENCIES_DOLLARS", "1#United States#US#US#0#0#x") == ["USD"]
    assert gdelt_gkg.classify("ECON_WORLDCURRENCIES_THE_RUPEE", "1#India#IN#IN#0#0#x") == ["INR"]
    assert gdelt_gkg.classify("ECON_WORLDCURRENCIES_THE_RUPEE", "1#Nepal#NP#NP#0#0#x") == []
    assert gdelt_gkg.classify("ECON_WORLDCURRENCIES_NIGERIAN_NAIRA", "") == ["NGN"]
    assert gdelt_gkg.classify("ECON_INFLATION", "1#Nigeria#NI#NI#0#0#x") == []
    assert gdelt_gkg.classify("ECON_CURRENCY_EXCHANGE_RATE", "1#Nigeria#NI#NI#0#0#x") == ["NGN"]
    assert gdelt_gkg.classify("ECON_WORLDCURRENCIES_DOLLAR", "1#Lagos#NI#NI05#0#0#x") == ["NGN"]


def test_parse_file_tone():
    text = "\n".join([_row("ECON_WORLDCURRENCIES_NIGERIAN_NAIRA", "", -3.0),
                      _row("ECON_WORLDCURRENCIES_INDIAN_RUPEE", "", 1.5),
                      _row("ECON_INFLATION", "", 9.0)])
    assert gdelt_gkg.parse_file(io.StringIO(text)) == [("NGN", -3.0), ("INR", 1.5)]


def test_doc_429_falls_back_to_gkg(tmp_path, monkeypatch):
    from gdeltdoc.errors import RateLimitError

    def boom(*a, **k):
        raise RateLimitError()

    seen = {}

    def fake_days(since, today, backfill):
        seen["args"] = (since, today, backfill)
        return pd.DataFrame({"date": [date(2026, 11, 28)] * 3, "currency": ["USD", "INR", "NGN"],
                             "query": ["q"] * 3, "volume": [160, 6, 1], "tone": [-1.0, 0.5, -2.0]})

    monkeypatch.setattr(gdelt_doc, "_fetch_doc", boom)
    monkeypatch.setattr(gdelt_gkg, "fetch_days", fake_days)
    con = _db.connect(tmp_path / "w.duckdb")
    assert gdelt_doc.fetch(con=con, today=date(2026, 11, 29)) == 3
    assert seen["args"] == (None, date(2026, 11, 29), gdelt_doc.GKG_BACKFILL_DAYS)
    assert "GKG" in gdelt_doc.STATUS



def test_run_all_redacts_keys_in_errors(tmp_path, monkeypatch):
    import sys
    import types

    from connectors import run_all as ra

    def bad(since=None, con=None):
        raise RuntimeError("400 for url: https://api.x/obs?series_id=V&api_key=SECRET123&file_type=json")

    monkeypatch.setitem(sys.modules, "connectors.fakebad", types.SimpleNamespace(fetch=bad))
    res = ra.run_all(con=_db.connect(tmp_path / "w.duckdb"), names=["fakebad"])
    assert "SECRET123" not in res["fakebad"] and "api_key=***" in res["fakebad"]
