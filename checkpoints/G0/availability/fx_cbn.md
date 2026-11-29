# fx_cbn — availability (G0)

**Works: Y** (live run 2026-11-29, temp warehouse). Implemented as an independent cross-check / gap-filler for NGN; writes its own
table and never touches `fx_rates`.

- Page: https://www.cbn.gov.ng/rates/ExchRateByCurrency.html ; underlying data endpoint (found in the page source):
  `https://www.cbn.gov.ng/api/GetAllExchangeRates` (full history in one ~8 MB JSON; fields id, currency, ratedate, buyingrate, centralrate, sellingrate; NGN per 1 unit).
  The same page also calls `/api/GetAllNFEM_RatesGRAPH` (NFEM market closing/weighted-average USD rates, recent window only) — not ingested.
- Table `fx_cbn(date DATE, pair VARCHAR, rate DOUBLE, central_ngn DOUBLE, provider VARCHAR)`, keys (date, pair).
  NGNGBP rate = GBP per 1 NGN = 1 / central "POUNDS STERLING"; NGNUSD = 1 / central "US DOLLAR". provider = `CBN`.
- `fetch(since)`: downloads the full file (no server-side date filter found) and upserts rows with date >= since; all rows when None.

| pair | frequency | first date | last date | rows | rows since 2023-06-14 |
|---|---|---|---|---|---|
| NGNGBP | daily, Nigerian business days | 2001-12-10 | 2026-11-27 | 6097 | 848 |
| NGNUSD | daily, Nigerian business days | 2001-12-10 | 2026-11-27 | 6106 | — |

## 5 sample rows
```
date,pair,rate,central_ngn,provider
2026-11-25,NGNGBP,0.000549370,1820.2673,CBN
2026-11-26,NGNGBP,0.000549290,1820.5309,CBN
2026-11-27,NGNGBP,0.000557800,1792.7587,CBN
2026-11-27,NGNUSD,0.000731554,1366.9529,CBN
2023-06-14,NGNGBP,0.001250378,799.7583,CBN
```
Snapshot: `data/snapshots/fx_cbn.csv` (last 30 rows per pair).

## Publication lag
Assumed 0–1 days; latest row on Sun 2026-11-29 was Fri 2026-11-27. Not verified intraday.

## Caveats
- 15 (date, currency) pairs for GBP/USD have two conflicting values in CBN's feed (e.g. GBP 2025-11-24: 1677.5953 vs 1906.9331).
  These dates are dropped (not guessed); identical duplicates are collapsed.
- 2 weekend rows exist (2002-04-07, Sunday) — left as published.
- Matches Frankfurter `providers=cbn` to rounding (max rel diff 4.9e-5 over 2430 dates) and has 8 extra recent dates Frankfurter omits.
- Requires a browser-like User-Agent header (plain requests UA also returned 200 on 2026-11-29).

## Unverified
- Whether the endpoint is a stable/public API (undocumented; discovered from the page's JavaScript).
