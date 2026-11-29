import types

import pandas as pd

from connectors import _db, run_all


def test_upsert_replaces_keys(tmp_path):
    con = _db.connect(tmp_path / "w.duckdb")
    df = pd.DataFrame({"date": pd.to_datetime(["2024-01-01", "2024-01-02"]), "v": [1.0, 2.0]})
    _db.upsert(con, "t", df, ["date"])
    _db.upsert(con, "t", df.assign(v=[5.0, 6.0]).iloc[1:], ["date"])
    assert con.execute("SELECT v FROM t ORDER BY date").fetchall() == [(1.0,), (6.0,)]


def test_run_all_survives_failing_connector(tmp_path, monkeypatch):
    def boom(since=None, con=None):
        raise RuntimeError("down")

    mods = {
        "connectors.bad": types.SimpleNamespace(fetch=boom),
        "connectors.good": types.SimpleNamespace(fetch=lambda since=None, con=None: 3),
    }
    monkeypatch.setattr(run_all.importlib, "import_module", lambda n: mods[n])
    con = _db.connect(tmp_path / "w.duckdb")
    res = run_all.run_all(con=con, names=["bad", "good"])
    assert res["bad"].startswith("error") and res["good"] == "ok"
    rows = con.execute("SELECT source, rows_added FROM source_health ORDER BY source").fetchall()
    assert rows == [("bad", 0), ("good", 3)]
