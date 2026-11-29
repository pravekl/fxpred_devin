# gpr — Caldara–Iacoviello Geopolitical Risk index

**Works: Y** (live run 2026-11-29 against a temp warehouse)

| | Daily global (`gpr_daily`) | Monthly country (`gpr_country_monthly`) |
|---|---|---|
| Source | https://www.matteoiacoviello.com/gpr_files/data_gpr_daily_recent.xls | https://www.matteoiacoviello.com/gpr_files/data_gpr_export.xls |
| Page | https://www.matteoiacoviello.com/gpr.htm | same |
| Series | GPRD, GPRD_ACT, GPRD_THREAT | GPRC_IND, GPRC_GBR, GPRC_USA (stored as IND/GBR/USA) |
| Frequency | daily (incl. weekends) | monthly (stored on 1st of month) |
| First date | 1985-01-01 | 1985-01-01 |
| Last date | 2026-11-23 | 2026-10-01 (= Oct 2026) |
| Rows | 15,302 per series (45,906 total) | 502 per country (1,506 total) |

**Nigeria: NOT in the file.** The monthly file has 44 country indexes (GPRC_*/GPRHC_*); there is no GPRC_NGA. Status reports `ok (no country index for NGA)`.
Country values are the *share of articles* mentioning GPR terms and the country (per the file's `var_label`), not the 1985–2019=100 index.

## Sample rows
```
gpr_daily
2026-11-23  GPRD  150.144714
2026-11-22  GPRD  110.988091
2026-11-21  GPRD  140.066284
2026-11-20  GPRD  174.345673
2026-11-19  GPRD  202.515045
gpr_country_monthly
2026-10-01  GBR  1.545933
2026-10-01  IND  0.300978
2026-10-01  USA  3.762227
2026-09-01  GBR  1.649272
2026-09-01  IND  0.380106
```

## Update cadence / publication lag (evidence: gpr.htm text on 2026-11-29)
- Daily: "The daily data are updated every Monday. (Last update: November 23, 2026)". File's last obs = 2026-11-23 (the update day itself). So lag is 0–7 days: a given day becomes available on the following Monday (up to ~7 days; ~1 day for Sunday's value).
- Monthly: "The monthly data are updated at the beginning of each month. (Last update: November 2, 2026)". Oct-2026 value published 2026-11-02, i.e. ~2 days after month end (~32 days after the period start date stored).
- Page note: if the first day of the month/week is a US federal holiday, the update shifts.

## Caveats
- Full file download every run (~3 MB + ~2.7 MB); incremental `since` only filters what is upserted. Revisions to past values are picked up on full backfill.
- Needs new dependency **xlrd** (pandas .xls engine). Pandas warns the xlrd engine is deprecated in favour of calamine.
- GPRD_MA7/GPRD_MA30 and N10D (article counts) are not stored.

## Unverified
- Nigeria country index: does not exist (verified absent) — excluded.
