import datetime as dt

import pandas as pd

from connectors import _db, events_upcoming as eu


def _df(rows):
    cols = ["event_id", "pair", "date", "impact_prior", "affects_pairs", "label_confidence", "title", "source_url"]
    return pd.DataFrame(rows, columns=cols)


def test_real_csv_loads_into_warehouse(tmp_path):
    con = _db.connect(tmp_path / "w.duckdb")
    n = eu.fetch(con=con)
    assert n == len(pd.read_csv(eu.CSV)) and eu.last_data_date(con) is not None


def test_for_pair_filters_ranks_and_rolls_weekends():
    df = _df([["a", "USDGBP", "2026-12-05", "Medium", "USDGBP", "high", "Sat thing", "u"],   # Saturday
              ["b", "USDGBP", "2026-12-07", "High", "USDGBP", "medium", "Narrow high", "u"],
              ["c", "USDGBP", "2026-12-07", "High", "USDGBP;INRGBP;NGNGBP", "low", "Wide high", "u"],
              ["d", "USDGBP", "2026-12-07", "Low", "USDGBP", "high", "Low one", "u"],
              ["e", "INRGBP", "2026-12-07", "High", "INRGBP", "high", "Other pair", "u"]])
    df["date"] = pd.to_datetime(df["date"]).dt.date
    out = eu.for_pair(df, "USDGBP")
    assert list(out["title"]) == ["Wide high", "Narrow high", "Sat thing"]
    assert set(out["bday"]) == {dt.date(2026, 12, 7)}
