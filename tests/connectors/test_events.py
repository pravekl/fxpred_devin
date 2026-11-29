import pandas as pd
import pytest

from connectors import _db, events


def _write(path, rows):
    pd.DataFrame(rows, columns=events.COLUMNS).to_csv(path, index=False)


def test_build_and_load(tmp_path, monkeypatch):
    parts = tmp_path / "parts"
    parts.mkdir()
    _write(parts / "a.csv", [["2026-12-10", "FOMC", "policy_decision", "USD", "https://fed"],
                             ["2026-12-10", "FOMC", "policy_decision", "USD", "https://fed"]])
    _write(parts / "b.csv", [["2026-12-05", "RBI MPC", "policy_decision", "INR", "https://rbi"]])
    out = tmp_path / "events.csv"
    df = events.build_csv(parts, out)
    assert list(df["currency"]) == ["INR", "USD"]
    monkeypatch.setattr(events, "CSV", out)
    con = _db.connect(tmp_path / "w.duckdb")
    assert events.fetch(con=con) == 2
    assert str(events.last_data_date(con)) == "2026-12-10"


def test_missing_source_url_rejected(tmp_path):
    parts = tmp_path / "parts"
    parts.mkdir()
    _write(parts / "a.csv", [["2026-12-10", "FOMC", "policy_decision", "USD", None]])
    with pytest.raises(ValueError):
        events.build_csv(parts, tmp_path / "e.csv")
