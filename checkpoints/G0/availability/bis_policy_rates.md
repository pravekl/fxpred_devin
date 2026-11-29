# bis_policy_rates — availability (G0)

**Works: Y** for US, GB and IN (BIS, verified live 2026-11-29). **NG is not in BIS WS_CBPOL**, so it comes from the manual CBN file `data/manual/cbn_mpr.csv` (country NG, source `manual_cbn`). `STATUS="ok (NG from manual_cbn)"`.

## Source
- BIS SDMX REST v1 (works): `https://stats.bis.org/api/v1/data/WS_CBPOL/D.US+GB+IN/all?startPeriod=2015-01-01&format=csv`
  - The v2 endpoint `https://stats.bis.org/api/v2/data/dataflow/BIS/WS_CBPOL/1.0/D.US+GB+IN+NG?...&format=csvfile` returns the same data.
  - `.../WS_CBPOL/D+M.NG/all` returns an SDMX error (`code="100"`, no results). NG exists in the BIS reference-area codelist but has no WS_CBPOL series.
- NG: CBN "Key Decisions of the Monetary Policy Committee" page, https://www.cbn.gov.ng/MonetaryPolicy/decisions.html (official CBN page; fetched with curl 2026-11-29).
- Table `policy_rates(date DATE, country VARCHAR, rate DOUBLE, source VARCHAR)`, keys (date, country). Backfill from 2015-01-01; `since` → `startPeriod`.

## Coverage (live run)
| country | source | frequency | first | last | rows | definition (BIS COMPILATION / source) |
|---|---|---|---|---|---|---|
| US | bis | daily, calendar days (incl. weekends) | 2015-01-01 | 2026-11-24 | 4345 | mid-point of the Fed target range (from 19 Dec 1985) |
| GB | bis | daily, business days | 2015-01-02 | 2026-11-23 | 3003 | Bank Rate (from 3 Aug 2006) |
| IN | bis | daily | 2015-01-01 | 2026-10-19 | 3160 | RBI repo rate (from 3 Apr 2001) |
| NG | manual_cbn | per MPC meeting (step series) | 2015-11-24 | 2026-11-24 | 60 | CBN Monetary Policy Rate |

Total rows: 10568. BIS rows with OBS_STATUS=M (NaN value, 1237 since 2015) are dropped.

## Sample rows
```
date,country,rate,source
2026-11-24,US,3.875,bis
2026-11-23,GB,4.0,bis
2026-10-19,IN,5.5,bis
2026-09-22,NG,23.0,manual_cbn
2026-11-24,NG,23.0,manual_cbn
```
Snapshot: `data/snapshots/bis_policy_rates.csv` (last 30 rows per country).

## Publication lag (BIS staleness on 2026-11-29)
- US: last obs 2026-11-24 → **5 days stale**.
- GB: last obs 2026-11-23 → **6 days stale**.
- IN: last obs 2026-10-19 → **41 days stale**. Treat BIS IN as lagging by over a month.
- BIS update cadence is **assumed** (roughly weekly, from the staleness above). No release calendar was checked.
- NG: the decision takes effect when announced on the last meeting day (**assumed ~0 days**). The CSV is manual, so it is only as fresh as its last edit.
- Policy rates only change on announced decision dates, which are known in advance (see the events connector). Forward-filling the last value is the right use, so the lag mainly matters right after a decision.

## data/manual/cbn_mpr.csv
- One row per MPC decision from the 23–24 Nov 2015 meeting (the cut to 11%, which sets the level in force on 2016-01-01) to the 23–24 Nov 2026 meeting. Columns: date (last meeting day, as written on the CBN page), rate after the decision, source_url (the CBN decisions page).
- Rows include holds as well as changes, so every meeting re-confirms the level.

## Caveats
- The NG series is a step series of decision dates, not daily. Forward-fill it before joining.
- The CBN page has inconsistencies: the Jan 2023 heading says "January 23 and 24" but the body says "21st and 22nd January 2023" (the heading's 2023-01-24 is used), and the Feb 2026 (304th) block appears twice (used once). The Feb 2024 (293rd) date comes from the body text (26–27 Feb 2024).
- The US value is the target-range mid-point (e.g. 3.875 = 3.75–4.00%), not the effective fed funds rate.

## Unverified / excluded
- **CBN 298th MPC (Nov 2024)** is missing from the CBN decisions page and no communiqué URL was found (`/MonetaryPolicy/Communiques.html` returned 404), so it is excluded. The series goes 27.25 (2024-09-24) → 27.5 (2025-02-20, "retain at 27.50"), so the date of that rise is unverified.
- **CBN July 2020 meeting**: the page gives no day ("July, 2020"), so it is excluded (rate held at 12.5).
- CBN dates are copied from the official page as written and were not cross-checked against individual communiqué PDFs. Example: May 2020 is listed as "May 28, 2020".
- BIS release cadence (see lag above).
