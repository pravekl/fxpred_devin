# events_a: scheduled events (FOMC, BoE MPC, US CPI, UK CPI)

**Works: Y.** File: `data/events_parts/events_a.csv` (`date,event,event_type,currency,source_url`), 455 rows,
2016-01-14 .. 2027-03-24. Built by `scripts/events_a/build_events_a.py` from official pages fetched on 2026-11-29
(no connector; static CSV). No snapshot CSV was written: the events file is itself the full dataset.

## Sources
| series | event_type | currency | source(s) |
|---|---|---|---|
| FOMC rate decision | policy_decision | USD | 2016-2020: https://www.federalreserve.gov/monetarypolicy/fomchistorical{YYYY}.htm ; 2021-2027: https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm |
| BoE MPC rate decision | policy_decision | GBP | 2016-2025: BoE MPC voting history workbook https://www.bankofengland.co.uk/-/media/boe/files/monetary-policy-summary-and-minutes/mpcvoting.xlsx (sheet "Bank Rate Decisions") ; 2026-2027: https://www.bankofengland.co.uk/monetary-policy/upcoming-mpc-dates ("2026 confirmed dates", "2027 confirmed dates") |
| US CPI release | cpi_release | USD | Released: per-release archive URL listed on https://www.bls.gov/bls/news-release/cpi.htm (`/news.release/archives/cpi_MMDDYYYY.htm`) ; scheduled: https://www.bls.gov/schedule/news_release/cpi.htm |
| UK CPI release | cpi_release | GBP | Released: per-bulletin URL from https://www.ons.gov.uk/economy/inflationandpriceindices/bulletins/consumerpriceinflation/previousreleases (pages 1-14, "Released on" date) ; scheduled: https://www.ons.gov.uk/releases/consumerpriceinflationuk{month}{year} ("Release date: ...", "not yet published") |

Frequency: FOMC 8/yr, BoE 8/yr (12/yr until mid-2016), CPI monthly.

## Rows per series per year
| series | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 | 2027* | total |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| FOMC rate decision | 8 | 8 | 8 | 8 | 9 | 8 | 8 | 8 | 8 | 8 | 8 | 2 | 91 |
| BoE MPC rate decision | 11 | 8 | 8 | 8 | 10 | 8 | 8 | 8 | 8 | 8 | 8 | 2 | 95 |
| US CPI release | 12 | 12 | 12 | 12 | 12 | 12 | 12 | 12 | 12 | 11 | 12 | 3 | 134 |
| UK CPI release | 12 | 12 | 12 | 12 | 12 | 12 | 12 | 12 | 12 | 12 | 12 | 3 | 135 |

\* 2027 only through 2027-03-29. First/last: FOMC 2016-01-27..2027-03-17; BoE 2016-01-14..2027-03-18;
US CPI 2016-01-20..2027-03-10; UK CPI 2016-01-19..2027-03-24.

## Sample rows
```
2016-01-14,BoE MPC rate decision,policy_decision,GBP,https://www.bankofengland.co.uk/-/media/boe/files/monetary-policy-summary-and-minutes/mpcvoting.xlsx
2020-03-15,FOMC rate decision (unscheduled),policy_decision,USD,https://www.federalreserve.gov/monetarypolicy/fomchistorical2020.htm
2026-11-10,US CPI release (October 2026),cpi_release,USD,https://www.bls.gov/news.release/archives/cpi_11102026.htm
2026-12-16,UK CPI release (November 2026),cpi_release,GBP,https://www.ons.gov.uk/releases/consumerpriceinflationuknovember2026
2027-01-27,FOMC rate decision (provisional),policy_decision,USD,https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm
```

## Publication lag
0 days: each row's date is the day the decision/release is published (FOMC statement ~14:00 ET, BoE ~12:00 UK,
BLS CPI 08:30 ET, ONS CPI 07:00 UK, per the schedule pages). The dates are known in advance: the Fed calendar
already lists 2027, the BoE page lists confirmed 2027 dates, BLS lists through Dec 2027, ONS lists releases a few
months ahead (Feb 2027 CPI on 24 Mar 2027 was the last before the cut-off).

## Rules applied / caveats
- FOMC date = date in the meeting's statement link (`monetaryYYYYMMDDa.htm`), which is the last day of the meeting.
  If there is no statement yet (2026-12-09 and 2027), the last day of the listed range is used.
- FOMC included unscheduled: 2020-03-03 (meeting listed as "March 2 (unscheduled)", statement released 3 Mar) and
  2020-03-15. Excluded: "October 4 (unscheduled) - 2019" (reserve-management statement of 11 Oct 2019, no rate
  decision), "March 17-18 (cancelled) 2020", notation votes 2020-03-19/23/31, 2020-08-27, 2025-08-22 (not rate decisions).
- 2027 FOMC rows are marked "(provisional)" because the Fed page says "Each meeting date is tentative until confirmed
  at the meeting immediately preceding it". 2026-12-09 is not marked: the Oct 2026 meeting has already happened.
- BoE: dates as in the voting-history workbook. 2016 had 11 meetings (monthly until July, then 8/yr).
  2020 includes the special meetings of 2020-03-11 (a Wednesday) and 2020-03-19. The 2026 workbook dates match
  the upcoming-mpc-dates page. Spot-checked against BoE summary pages: 2020-03-19, 2020-03-26, 2023-09-21 match.
  2026-12-17, 2027-02-04 and 2027-03-18 are listed as "confirmed".
- US CPI 2025 has 11 releases: the archive has no October 2025 CPI release; September 2025 CPI came out
  2025-10-24 and November 2025 CPI on 2025-12-18 (as listed in the BLS archive).
- UK CPI future pages (Nov 2026-Feb 2027) say "not yet published" and do not use the word "provisional".
  ONS can still move a date.
- Not reproducible with plain curl: bls.gov returns 403, so it was fetched through a real Chrome session.
  ons.gov.uk rate-limits fast paging (Cloudflare "error code: 1015"); waiting 3 s between pages fixed it.

## Unverified / excluded
- None of the four series has an unverified year in 2016-01-01..2027-03-29.
- Not verified one by one: each BoE 2016-2025 date against its own summary page (only 3 spot-checks; the
  workbook is the BoE's official record).
- Left out (beyond the published schedule or after the cut-off): UK CPI after the Feb 2027 release, and any
  schedule changes published after 2026-11-29.
