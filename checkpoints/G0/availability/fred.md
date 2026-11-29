# fred — availability (G0)

**Works: Y** (verified live 2026-11-29 via keyless CSV; `STATUS="ok (keyless csv)"`. The FRED API path is implemented and unit-tested only, because no FRED_API_KEY was available.)

## Source
- Keyless CSV (what the live run used): `https://fred.stlouisfed.org/graph/fredgraph.csv?id=<ID>&cosd=2015-01-01`
- API (used when `FRED_API_KEY` is set): `https://api.stlouisfed.org/fred/series/observations?series_id=<ID>&file_type=json&observation_start=...`
- Table `fred_series(date DATE, series_id VARCHAR, value DOUBLE)`, keys (date, series_id). Backfill from 2015-01-01; `since` sets `cosd`/`observation_start`.

## Series (each checked on its fred.stlouisfed.org/series/<ID> page)
| series_id | Title (FRED page) | Units | Frequency | Source | first | last | rows |
|---|---|---|---|---|---|---|---|
| VIXCLS | CBOE Volatility Index: VIX | Index, NSA | Daily, Close | Chicago Board Options Exchange | 2015-01-02 | 2026-11-26 | 3027 |
| DTWEXBGS | Nominal Broad U.S. Dollar Index | Index Jan 2006=100, NSA | Daily | Federal Reserve Board (H.10) | 2015-01-02 | 2026-11-20 | 2964 |
| DCOILBRENTEU | Crude Oil Prices: Brent - Europe | Dollars per Barrel, NSA | Daily | U.S. EIA | 2015-01-02 | 2026-11-24 | 3021 |

Total rows: 9012 (business days only; missing values dropped).

## Sample rows (live run)
```
date,series_id,value
2026-11-24,VIXCLS,26.36
2026-11-25,VIXCLS,28.29
2026-11-26,VIXCLS,26.80
2026-11-20,DTWEXBGS,123.5978
2026-11-24,DCOILBRENTEU,91.80
```
Snapshot: `data/snapshots/fred.csv` (last 30 rows per series).

## Publication lag (evidence: "Updated" timestamp on each FRED series page, read 2026-11-29)
- VIXCLS: last obs 2026-11-26, page updated Nov 27, 2026 8:38 AM CST → **~1 day**.
- DTWEXBGS: last obs 2026-11-20 (Fri), page updated Nov 23, 2026 3:16 PM CST (Mon) → weekly release; **3 days for the Friday value, up to ~10 days for the earliest day of the week**. 9 days stale on 2026-11-29.
- DCOILBRENTEU: last obs 2026-11-24, page updated Nov 25, 2026 12:17 PM CST → **~1 day** at that update; 5 days stale on 2026-11-29. The schedule (daily vs. weekly EIA posting) is assumed, not checked.
- To avoid lookahead, models should use these lags (DTWEXBGS especially), not the observation date.

## Caveats
- Missing values arrive as empty cells in the keyless CSV (e.g. 2015-01-19, a US holiday) and as "." in the API. Both are dropped.
- fred.stlouisfed.org timed out (no response in 60 s) on requests with a custom User-Agent (`fx-timing-monitor/1.0`), but the default `requests` UA works, so the connector sends no custom UA.
- Values can be revised: an incremental fetch re-upserts every row from `since` onward.

## Unverified
- FRED API JSON path (no key): only unit-tested against a fixture shaped like the documented response.
- Exact release schedule for DCOILBRENTEU.
