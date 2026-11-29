# G0 availability — events_b (RBI + CBN policy decisions)

**Works: Y** — `data/events_parts/events_b.csv`, 129 rows (INR 68, NGN 61), columns `date,event,event_type,currency,source_url`, `event_type=policy_decision`.
Built 2026-11-29 from official sources only. Rebuild with the scripts in `scripts/events_b/` (usage in `build_events_b.py` docstring).

## Sources
| Series | Source | How dates were taken |
|---|---|---|
| INR — RBI | https://www.rbi.org.in/Scripts/Annualpolicy.aspx ("Monetary Policy Statements", per fiscal-year archive via the page's year selector, FY2015-16..FY2026-27) | Date = page entry date of the block holding the *Resolution of the MPC* (Oct 2016+) or the Governor's *Bi-monthly Monetary Policy Statement* (pre-MPC). `source_url` = that press release (`BS_PressReleaseDisplay.aspx?prid=...`). All 66 historical press releases were fetched and their "Date :" header matched the row date (66/66), titles confirmed. |
| INR — RBI scheduled | Same page (FY2026-27 view): "Meeting Schedule of the Monetary Policy Committee for 2026-2027" (posted Mar 23, 2026): Dec 2-4, 2026; Feb 3-5, 2027 | Last meeting day → 2026-12-04, 2027-02-05. `source_url` = Annualpolicy.aspx. |
| NGN — CBN | https://www.cbn.gov.ng/api/GetAllMpc (JSON feed behind https://www.cbn.gov.ng/Documents/MonetaryPolicy.html, MPC communiqués 105–165) | One row per communiqué number (first release, not the "with Personal Statements" re-release). Date = last meeting day in the communiqué title (= day the communiqué is read). `source_url` = communiqué PDF on cbn.gov.ng (spot-checked: HTTP 200, application/pdf). Cross-checked against https://www.cbn.gov.ng/MonetaryPolicy/decisions.html. |

cbn.gov.ng and rbi.org.in were reachable with plain HTTP (browser User-Agent); no alternative sources used.

## Coverage
- Frequency: RBI 6 scheduled meetings/yr (+ off-cycle); CBN ~6/yr (irregular).
- INR first 2016-02-02, last 2027-02-05 (last *announced* 2026-10-07; 2 scheduled future rows).
- NGN first 2016-01-26, last 2026-11-24.
- Off-cycle RBI decisions included: 2020-03-27, 2020-05-22, 2022-05-04.
- Pre-MPC RBI rows (event `RBI bi-monthly monetary policy statement`): 2016-02-02, 2016-04-05, 2016-06-07, 2016-08-09. First MPC decision: 2016-10-04.

Rows per year:

| year | INR | NGN |
|---|---|---|
| 2016 | 6 | 6 |
| 2017 | 6 | 6 |
| 2018 | 6 | 5 |
| 2019 | 6 | 6 |
| 2020 | 6 | 6 |
| 2021 | 6 | 6 |
| 2022 | 7 | 6 |
| 2023 | 6 | 4 |
| 2024 | 6 | 6 |
| 2025 | 6 | 5 |
| 2026 | 6 | 5 |
| 2027 (to 03-29) | 1 | 0 |

## Sample rows
```
date,event,event_type,currency,source_url
2016-02-02,RBI bi-monthly monetary policy statement,policy_decision,INR,https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=36124
2020-03-27,RBI MPC rate decision,policy_decision,INR,https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=49581
2020-10-09,RBI MPC rate decision,policy_decision,INR,https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=50479
2020-09-22,CBN MPC rate decision,policy_decision,NGN,https://www.cbn.gov.ng/Out/2020/MPD/Central%20Bank%20of%20Nigeria%20Communique%20No.%20132%20of%20the%20Monetary%20Policy%20Committee%20Meeting%20Held%20September%2021%20and%2022%202020.pdf
2024-11-26,CBN MPC rate decision,policy_decision,NGN,https://www.cbn.gov.ng/Out/2024/CCD/FINAL%20MPC%20Communique%20No.%20155%20November%2026%202024%2015.08pm.pdf
```

## Publication lag
0 days: the decision is public on the announcement date (RBI press release dated the last meeting day; CBN communiqué read at the end of the last meeting day). Evidence: RBI press-release "Date :" header equals the row date for all 66 rows; CBN feed `documentDate` equals the row date for 58/61 communiqués (exceptions below). Intraday timing (RBI ~10:00 IST, CBN afternoon WAT) is **assumed**, not captured.

## Caveats / flags
- CBN feed upload date differs from the meeting last day for 3 communiqués; row uses the meeting last day from the title:
  - No.113: title "22nd and 23rd May 2017", feed date 2017-05-22 → row 2017-05-23.
  - No.115: title "September 25 and 26, 2017", feed date 2017-09-27 → row 2017-09-26.
  - No.121: title "Wednesday 21st and Thursday 22nd November, 2018", feed date 2018-11-21 → row 2018-11-22.
- No.135 (Mar 2021): feed title has no date; date 2021-03-23 taken from the PDF filename ("March 22 - 23 2021"), which matches the feed date and the "with Personal Statements" title.
- CBN decisions.html has errors vs. the communiqués (communiqué used): Jan 2022 page says "21 and 22", communiqué No.140 says 24–25 Jan 2022; Jan 2023 body text says "21st and 22nd", communiqué No.146 says 23–24 Jan 2023; Mar 2022 page says "21 and 22", communiqué No.141 says Monday 21 Mar 2022; Feb 2025 page says "19–20", communiqué No.156 says Thursday 20 Feb 2025; July 2020 page has no day, communiqué No.131 says Monday 20 Jul 2020. decisions.html also omits Feb 2024 (No.150) and Nov 2024 (No.155) — both included from communiqués.
- Gaps are real (communiqué numbering is consecutive): no CBN meeting Jan 2018 (No.116 Nov 2017 → No.117 Apr 2018), none Sep 2023–Jan 2024 (No.149 Jul 2023 → No.150 Feb 2024), none in Mar/Apr 2025 or Mar/Apr 2026 beyond those listed.
- RBI Nov 3, 2022 "additional meeting" (report to Government on missing the inflation target) made no rate decision → excluded.
- RBI dates for meetings rescheduled (e.g. Feb 2022, Jun 2025 notices on the page) are taken from the actual Resolution press releases, so reschedules are reflected.
- Scheduled rows (2026-12-04, 2027-02-05) can change if RBI reschedules; refresh after each meeting.

## Unverified / missing
- **CBN 2027 meeting dates: missing.** No 2027 MPC calendar found on cbn.gov.ng (feed and Monetary Policy pages checked 2026-11-29) → no NGN rows after 2026-11-24.
- **RBI after 2027-02-05:** the FY2027-28 schedule is not yet published; nothing in 2027-02-06..2027-03-29 is known.
- Nothing else excluded; no dates were taken from non-official sources.
