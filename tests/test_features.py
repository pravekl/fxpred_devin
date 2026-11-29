import duckdb
import numpy as np
import pandas as pd
import pytest

import v3config
from features.build import build_features, event_features, targets
from features.synthetic import make_synthetic_warehouse

PAIRS = ["USDGBP", "INRGBP", "NGNGBP"]
VALUE_COLS = {"fx_rates": "rate", "fred_series": "value", "policy_rates": "rate",
              "gpr_daily": "value", "gpr_country_monthly": "value"}


@pytest.fixture(scope="module")
def warehouse():
    con = duckdb.connect()
    make_synthetic_warehouse(con, start="2019-01-01", end="2020-12-31", seed=1)
    return con


def test_columns_match_contract(warehouse):
    f = v3config.load()["features"]
    X = build_features("USDGBP", warehouse)
    expected = ["spot", "logret"] + [c for g in ("har", "stress", "gpr", "rate") for c in f["groups"][g]] \
        + f["direction_features"]
    assert list(X.columns) == expected
    assert X.index.is_monotonic_increasing and (X.index.day_of_week < 5).all()
    assert (X["dir__brent_chg20"] == 0.0).all()
    assert build_features("INRGBP", warehouse)["dir__brent_chg20"].abs().sum() > 0


@pytest.mark.parametrize("cut", ["2019-09-13", "2020-06-30"])
def test_no_lookahead(cut):
    con = duckdb.connect()
    make_synthetic_warehouse(con, start="2019-01-01", end="2020-12-31", seed=2)
    before = {p: build_features(p, con) for p in PAIRS}
    for table, col in VALUE_COLS.items():
        con.execute(f"UPDATE {table} SET {col} = {col} * 1.7 + 3 WHERE date > ?", [cut])
    con.execute("DELETE FROM fred_series WHERE date > ? AND series_id = 'VIXCLS'", [cut])
    for p in PAIRS:
        after = build_features(p, con)
        assert not after.equals(before[p])  # the perturbation did reach later dates
        pd.testing.assert_frame_equal(after.loc[:cut], before[p].loc[:cut])


def _fx_only(con, dates):
    df = pd.DataFrame({"date": dates.date, "pair": "USDGBP", "rate": 0.8, "provider": "x"})
    con.register("df", df)
    con.execute("CREATE TABLE fx_rates AS SELECT * FROM df")


def test_fred_lag_respected():
    con = duckdb.connect()
    dates = pd.bdate_range("2024-01-01", "2024-01-31")
    _fx_only(con, dates)
    t = pd.Timestamp("2024-01-12")  # Friday
    fred = pd.DataFrame({"date": [pd.Timestamp("2024-01-02").date(), t.date()],
                         "series_id": "VIXCLS", "value": [10.0, 99.0]})
    con.register("fred", fred)
    con.execute("CREATE TABLE fred_series AS SELECT * FROM fred")
    vix = build_features("USDGBP", con)["stress__vix"]
    assert v3config.load()["features"]["sources"]["fred_series"]["lag_bd"] == 1
    assert np.isnan(vix.loc["2024-01-02"])
    assert vix.loc["2024-01-03"] == 10.0
    assert vix.loc[t] == 10.0  # not visible on its own date
    assert vix.loc["2024-01-15"] == 99.0  # next business day (Monday)
    assert build_features("USDGBP", con)["rate__diff"].isna().all()  # missing table -> NaN, not invented


def test_gpr_monthly_lag_days():
    con = duckdb.connect()
    _fx_only(con, pd.bdate_range("2024-01-01", "2024-04-30"))
    g = pd.DataFrame({"date": [pd.Timestamp("2024-01-01").date()], "country": "USA", "value": [1.5]})
    con.register("g", g)
    con.execute("CREATE TABLE gpr_country_monthly AS SELECT * FROM g")
    s = build_features("USDGBP", con)["gpr__country"]
    lag = v3config.load()["features"]["sources"]["gpr_country_monthly"]["lag_days"]
    first = pd.Timestamp("2024-01-01") + pd.Timedelta(days=lag)
    assert s.loc[:first - pd.Timedelta(days=1)].isna().all()
    assert (s.loc[first:] == 1.5).all()


def test_event_features_window():
    idx = pd.bdate_range("2024-03-04", periods=5)  # Mon..Fri
    ev = pd.DataFrame({
        "date": pd.to_datetime(["2024-03-04", "2024-03-05", "2024-03-07", "2024-03-09", "2024-03-11", "2024-03-06"]),
        "event": ["a", "b", "c", "d", "e", "f"],
        "event_type": ["policy_decision", "cpi_release", "policy_decision", "cpi_release", "cpi_release",
                       "policy_decision"],
        "currency": ["USD", "GBP", "INR", "GBP", "USD", "NGN"],
    })
    out = event_features(idx, ev, "INRGBP", h=2)
    # Mon 4th: (4th, 6th] -> b(5th); f is NGN (ignored)
    assert out.loc["2024-03-04"].tolist() == [1, 0, 1]
    # Tue 5th: (5th, 7th] -> c
    assert out.loc["2024-03-05"].tolist() == [1, 1, 0]
    # Thu 7th: (7th, Mon 11th] -> d (Sat 9th), e
    assert out.loc["2024-03-07"].tolist() == [2, 0, 2]
    # Fri 8th: (8th, Tue 12th] -> d, e
    assert out.loc["2024-03-08", "event__count"] == 2
    assert event_features(idx, ev, "NGNGBP", h=2).loc["2024-03-04", "event__policy"] == 1


def test_targets_toy():
    idx = pd.bdate_range("2024-01-01", periods=5)
    spot = pd.Series([1.0, 2.0, 4.0, 4.0, 8.0], index=idx)
    y = targets(spot, 2)
    l2 = np.log(2)
    np.testing.assert_allclose(y["y_ret"].values[:3], [2 * l2, l2, l2])
    assert y["y_ret"].iloc[3:].isna().all()
    np.testing.assert_allclose(y["y_logvol"].values[:3],
                               np.log(np.sqrt([2 * l2 ** 2, l2 ** 2, l2 ** 2])))
    assert y["y_logvol"].iloc[3:].isna().all()
