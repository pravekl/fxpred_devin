# G0 — Data availability (summary)

Built by 5 parallel agents; per-connector detail (endpoints, 5 samples, lags, caveats) in `checkpoints/G0/availability/<name>.md`,
samples in `data/snapshots/`. Live `connectors.run_all` on 2026-11-29 into `data/warehouse.duckdb`:

| source | last_data_date | rows_added | status |
|---|---|---|---|
| bis_policy_rates | 2026-11-24 | 10568 | ok (NG from manual_cbn) |
| context_slow | 2026-10-01 | 2559 | ok |
| events | 2027-03-24 | 584 | ok |
| fred | 2026-11-26 | 9012 | ok (keyless csv) |
| fx_cbn | 2026-11-27 | 12203 | ok |
| fx_frankfurter | 2026-11-27 | 17 | ok |
| gdelt_doc | 2026-11-28 | 9 | ok (GKG raw-file fallback: DOC API returned 429) |
| gpr | 2026-11-23 | 47412 | ok (no country index for NGA) |
| wise_quotes | NaT | 0 | disabled |

| Connector / series | Works | Frequency | First..last | Rows | Lag |
|---|---|---|---|---|---|
| fx_frankfurter USDGBP (ECB) | Y | TARGET business days | 2016-11-30..2026-11-27 | 2558 | 0 (ECB ~16:00 CET) |
| fx_frankfurter INRGBP (ECB) | Y | TARGET business days | 2016-11-30..2026-11-27 | 2558 | 0 |
| fx_frankfurter NGNGBP (provider CBN) | Y | Nigerian business days | 2016-11-30..2026-11-27 | 2434 (844 post-unification) | 0–1 assumed |
| fx_cbn NGNGBP / NGNUSD (CBN direct, cross-check) | Y | Nigerian business days | 2001-12-10..2026-11-27 | 6097 / 6106 | 0–1 assumed |
| fred VIXCLS | Y | daily | 2015-01-02..2026-11-26 | 3027 | ~1 bd |
| fred DTWEXBGS (broad nominal USD) | Y | daily, published weekly (H.10) | 2015-01-02..2026-11-20 | 2964 | 3–10 days |
| fred DCOILBRENTEU | Y | daily | 2015-01-02..2026-11-24 | 3021 | ~1–5 days |
| bis_policy_rates US / GB / IN | Y | daily | 2015..2026-11-24 / 11-23 / 10-19 | 4345 / 3003 / 3160 | 5 / 6 / 41 days stale |
| policy rate NG (manual CBN MPR, not in BIS) | Y | per MPC | 2015-11-24..2026-11-24 | 60 | ~0 |
| gpr daily GPRD (+ACT, THREAT) | Y | daily, file updated Mondays | 1985-01-01..2026-11-23 | 15302/series | 0–7 days |
| gpr country monthly IND, GBR, USA | Y (**no Nigeria**) | monthly | 1985-01..2026-10 | 502/country | ~2 days after month end |
| events (FOMC, BoE, RBI, CBN, US CPI, UK CPI) | Y | scheduled | 2016-01-14..2027-03-24 | 584 | 0 (known in advance) |
| gdelt_doc | **Y via raw GKG 2.1 files** (DOC API: HTTP 429 from VM and GitHub runners) | daily (15-min files) | 2026-11-26 → 2026-11-28 (3-day fallback backfill) | 9 | — |
| context_slow: OECD CRC (IND 3, NGA 6), OECD CLI (USA/GBR/IND), WB reserves months + CPI (US/GB/IN/NG) | Y | irregular / monthly / annual | to 2026-10 (CLI), 2025 (WB) | 2559 | months |
| wise_quotes | disabled (no WISE_TOKEN) | — | — | 0 | — |

## Verdicts
- **NGN daily:** yes — Frankfurter `providers=cbn` (CBN official rate), daily on Nigerian business days; matches CBN's own feed to rounding (max rel. diff 4.9e-5). No fallback; provider stored per row.
- **NGN unification:** 2023-06-14, CBN press release "Operational Changes to the Foreign Exchange Market" (ref CCD\PR\GEN\01\14-06-2023) — see `data/manual/ngn_unification.md`. 844 NGN business days since (≥ 250 ✔).
- **GDELT:** DOC API returns 429 from cloud IPs, so `gdelt_gkg` parses raw GKG 2.1 files (`ECON_WORLDCURRENCIES_*` themes + location filter, V1.5 tone). Sample daily volume: USD ~1,150–1,474, INR 72–146, NGN 33–63. Backfill capped at 3 days (~240 MB/day). Context only.
- **FRED:** keyless official CSV used (no FRED_API_KEY); API path unit-tested only.

## Unverified / excluded
- CBN 298th MPC (Nov 2024, MPR 27.5%) missing from CBN decisions page → excluded from `cbn_mpr.csv`; July 2020 CBN meeting (no day given) excluded.
- No CBN 2027 MPC calendar published → no NGN events after 2026-11-24. RBI FY2027-28 schedule not published → no INR events 2027-02-06..03-29.
- 2027 FOMC dates marked provisional; future BoE/BLS/ONS dates can still move. US CPI Oct-2025 release did not occur (2025 has 11).
- No Nigeria GPR country index exists. OECD CRC/CLI release cadence unverified. Wise fee field name unverified (no live call).
- Publication lags marked "assumed" above are not documented by the source.
