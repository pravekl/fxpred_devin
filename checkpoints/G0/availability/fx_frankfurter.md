# fx_frankfurter — availability (G0)

**Works: Y** (live run 2026-11-29 against a temp warehouse; full 10y backfill = 30 requests in ~19 s, no 429s hit; re-run incremental = 17 rows).

- Endpoint: `https://api.frankfurter.dev/v2/rates?base={USD|INR|NGN}&quotes=GBP&from=..&to=..&providers={ecb|cbn}` (one request per year per pair).
- Provider metadata: `https://api.frankfurter.dev/v2/providers`; docs: https://frankfurter.dev (`providers` param; default is a blend across providers, which we do NOT use).
- Table `fx_rates(date DATE, pair VARCHAR, rate DOUBLE, provider VARCHAR)`, keys (date, pair). `rate` = GBP per 1 unit of foreign currency.
- `fetch(since=None)`: per pair, resumes from the last stored date minus 7 days (revision overlap); full 10-year backfill when the pair is empty; explicit `since` fetches from that date.

| pair | provider | frequency | first date | last date | rows | weekend rows | missing Mon–Fri | max stale run |
|---|---|---|---|---|---|---|---|---|
| USDGBP | ECB (reference rate) | daily, TARGET business days | 2016-11-30 | 2026-11-27 | 2558 | 0 | 50 (TARGET holidays) | 1 repeat |
| INRGBP | ECB (reference rate) | daily, TARGET business days | 2016-11-30 | 2026-11-27 | 2558 | 0 | 50 (TARGET holidays) | 2 repeats |
| NGNGBP | CBN (official exchange rate) | daily, Nigerian business days | 2016-11-30 | 2026-11-27 | 2434 | 0 | 174 | 1 repeat |

(History is deeper than the 10y window: ECB from 1999-01-04, CBN from 2001-12-11 per the providers endpoint.)

## NGN daily verdict
**Genuinely daily (business days) from a named provider: CBN** (Frankfurter provider key `CBN`, rate_type "official exchange rate",
publish_cadence "daily", data_url https://www.cbn.gov.ng/rates/exchratebycurrency.asp). ECB does not quote NGN. No weekend rows,
no stale runs longer than one repeated day. Cross-check: Frankfurter CBN NGNGBP equals 1 / CBN central GBP rate from CBN's own
endpoint (2430 overlapping dates, max relative diff 4.9e-5 = rounding); e.g. 2026-11-27: 0.0005578 vs 1/1792.7587.
Banca d'Italia (`BDI`) also quotes NGN daily, but is a EUR-pivot derived rate; not used.

**NGN business days since unification (2023-06-14 .. 2026-11-27): 844 rows** in fx_rates (>= 250: yes). CBN direct (fx_cbn): 848.

## 5 sample rows
```
date,pair,rate,provider
2026-11-27,USDGBP,0.76211,ECB
2026-11-27,INRGBP,0.0081944,ECB
2026-11-26,NGNGBP,0.00054929,CBN
2026-11-27,NGNGBP,0.0005578,CBN
2023-06-14,NGNGBP,0.0012504,CBN
```
Snapshot: `data/snapshots/fx_frankfurter.csv` (last 30 rows per pair).

## Publication lag
- ECB: 0 days. ECB: "The reference rates are usually updated at around 16:00 CET every working day, except on TARGET closing days"
  (https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html). Observed: queried Sun 2026-11-29, latest row Fri 2026-11-27.
- CBN: **assumed 0–1 days** (same-day publication). Observed only that the latest CBN row on Sun 2026-11-29 was Fri 2026-11-27; intraday publication time not verified.
  Use t-1 values for anything decided before ~16:00 UK time to be safe.

## Caveats
- NGN missing weekdays (174 over 10y) include Nigerian public holidays, but Frankfurter also omits 8 dates that CBN itself publishes
  (e.g. 2026-10-16, 2026-10-19..21, 2026-10-23, 2026-10-26, 2026-11-23); likely Frankfurter's spike/outlier screening (https://frankfurter.dev/methodology/) — not confirmed.
  Longest NGN gap: 11 calendar days ending 2021-05-21 (also absent at CBN source).
- On 4 dates CBN lists two conflicting GBP values (2023-12-12, 2024-02-22, 2024-07-02, 2025-11-24); Frankfurter keeps one of them
  (e.g. 2025-11-24 = 1/1677.60, the other CBN value is 1906.93). Treat these dates as low-confidence.
- CBN "official rate" after 2023-06-14 tracks the unified NFEM market; before that it was a managed rate (big level shift on unification).
- Rates are rounded by Frankfurter (5 significant digits for NGNGBP).

## Unverified
- Exact CBN intraday publication time (lag assumed).
- Reason Frankfurter drops some CBN-published dates.
