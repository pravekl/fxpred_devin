# gdelt_doc — GDELT DOC 2.0 daily article volume + tone (LIVE CONTEXT ONLY, not a model feature)

**Works: N from this VM (HTTP 429 on every request).** Code + offline tests are in place; no live rows were stored and none were invented.

- Package: `gdeltdoc` 1.12.0 (no key) → `https://api.gdeltproject.org/api/v2/doc/doc?query=...&mode=timelinevolraw|timelinetone&format=json`
- Queries (exact phrase; gdeltdoc wraps a string keyword in double quotes):
  | currency | query |
  |---|---|
  | USD | `"US dollar"` |
  | INR | `"Indian rupee"` |
  | NGN | `"Nigerian naira"` |
- Table `gdelt_daily(date, currency, query, volume, tone)`, keys (date, currency).
  `volume` = matching article count (timelinevolraw, summed per UTC day); `tone` = average tone (timelinetone), volume-weighted per UTC day. The current (incomplete) UTC day is dropped.
- Backfill (`since=None`): `timespan=3months`. Incremental: `startdatetime=since, enddatetime=today`.
- Frequency: daily (stored from first successful run onward). First/last date, rows: none (blocked). Snapshot `data/snapshots/gdelt_doc.csv` is header-only.
- Publication lag: GDELT ingests news in ~15-minute batches — assumed ≤1 day; not verified live.

## Rate limiting (observed 2026-11-29 13:24–13:35 UTC)
- Every request (curl, Chrome via CDP, and gdeltdoc) returned **HTTP 429**: "Please limit requests to one every 5 seconds or contact kalev.leetaru5@gmail.com for larger queries", even the first request after >60 s idle. Likely the VM's shared egress IP is already over the limit.
- The connector spaces requests ≥6 s apart and retries 429s (4 attempts with growing back-off), then raises so `run_all` records an error status.

## History depth
- Not verified live. GDELT DOC 2.0 docs state the API searches a rolling ~3-month window; `3months` is the backfill timespan used.

## Caveats
- 6 API calls per run (3 currencies × volume + tone) ≈ 40 s minimum because of the 5 s rule.
- The series names returned by the API are not relied on: the first value column of the gdeltdoc frame is used.

## Unverified
- Live response, history depth, sub-daily resolution of the timelines for ranges >7 days, and real lag: all unverified because of the 429 block. The test fixture `tests/fixtures/gdelt_doc_timeline.json` is SYNTHETIC (labelled as such) and only exercises parsing.
