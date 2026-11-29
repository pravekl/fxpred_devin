# wise_quotes — Wise Platform API quotes

**Works: N (disabled — no WISE_TOKEN in this environment).** `fetch` returns None, STATUS = `disabled (no WISE_TOKEN)`. Enabled path is unit-tested with a mocked response only.

- Endpoint (docs.wise.com → API reference → Quotes → "Create an authenticated quote", version picker "Latest - 2026Q4"):
  `POST https://api.wise.com/2026Q4/profiles/{profileId}/quotes`, header `Authorization: Bearer <token>`;
  sandbox `https://api.wise-sandbox.com/2026Q4/profiles/{profileId}/quotes`.
  Body used: `{"sourceCurrency", "targetCurrency", "sourceAmount": 1000, "targetAmount": null}`.
- Env: `WISE_TOKEN` (required), `WISE_PROFILE_ID` (required; otherwise `disabled (no WISE_PROFILE_ID)`), `WISE_API_BASE` (optional override, e.g. sandbox or legacy `/v3`).
- Pairs: GBPINR, USDINR, GBPNGN, USDNGN, source amount 1000.
- Table `wise_quotes(date, pair, source_amount, fee, rate)`, keys (date, pair); one snapshot per run day (UTC).
- Frequency: whenever run (point-in-time quote, no history). First/last date, rows: none (disabled). Snapshot `data/snapshots/wise_quotes.csv` is header-only.
- Publication lag: 0 (live quote) — assumed.

## Sample rows
None (disabled; no credentials). No data was invented.

## Caveats
- `rate` = top-level `rate` from the response (documented example: 1.30445).
- `fee`: uses `paymentOptions[].fee.total` for the BANK_TRANSFER→BANK_TRANSFER option if present; otherwise derived from documented fields as `sourceAmount − targetAmount / rate` (fee in source currency).
- Wise requires a personal/partner API token; quotes for NGN may be unavailable for some profiles.

## Unverified
- The field name `fee.total` inside `paymentOptions[].fee` (the 2026Q4 docs page collapses the `fee` object as `{ … }`); hence the derived fallback.
- Whether the public, unauthenticated comparison/rate endpoints are usable — not implemented.
- No live call was made (no token).
