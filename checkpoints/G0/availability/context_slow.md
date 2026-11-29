# context_slow — OECD CRC, OECD CLI, World Bank (context panel only, not model features)

**Works: Y** (live run 2026-11-29). Table `context_slow(date, country, indicator, value, source)`, keys (date, country, indicator). 2,559 rows.

| indicator | source / endpoint | freq | countries | first | last | rows |
|---|---|---|---|---|---|---|
| oecd_crc | `data/manual/oecd_crc.csv` ← https://www.oecd.org/content/dam/oecd/en/topics/policy-sub-issues/country-risk-classification/cre-crc-current-english.pdf (linked as "Prevailing Country Risk Classification" from https://www.oecd.org/en/topics/sub-issues/country-risk-classification.html) | irregular (per review) | IND, NGA, GBR, USA | 2026-10-16 | 2026-10-16 | 4 |
| oecd_cli | `https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_CLI,/USA+GBR+IND.M.LI...AA...H` (CSV, `Accept: application/vnd.sdmx.data+csv`); dataflow DF_CLI v4.1, MEASURE=LI, ADJUSTMENT=AA (amplitude adjusted), METHODOLOGY=H, unit IX | monthly | USA, GBR, IND | 1955-01-01 (USA), 1957-12-01 (GBR), 1994-04-01 (IND) | 2026-10-01 | 862 / 827 / 391 |
| wb_reserves_months_imports | `https://api.worldbank.org/v2/country/US;GB;IN;NG/indicator/FI.RES.TOTL.MO?format=json` ("Total reserves in months of imports") | annual | USA, GBR, IND, NGA | 1970 (USA/GBR), 1975 (IND), 1977 (NGA) | 2025 | 212 |
| wb_cpi_inflation_pct | `https://api.worldbank.org/v2/country/US;GB;IN;NG/indicator/FP.CPI.TOTL.ZG?format=json` ("Inflation, consumer prices (annual %)") | annual | USA, GBR, IND, NGA | 1960 | 2025 (USA: 2024) | 263 |

Dates: monthly/annual obs stored at the period start (YYYY-MM-01 / YYYY-01-01). CRC stored at "Valid as of" date of the PDF.

## OECD CRC (verified from the PDF, "Valid as of: 16 October 2026")
- India (IND): 3 (previous 3)
- Nigeria (NGA): 6 (previous 6)
- United Kingdom, United States: "-" with note (6) "High Income OECD Country not reviewed or classified" → CSV `not classified`, value NULL in the table.
- oecd.org returns HTTP 403 to curl; the PDF was downloaded through the Chrome browser (CDP). The CSV is maintained manually.

## Sample rows
```
2026-10-16  IND  oecd_crc                    3.0
2026-10-16  NGA  oecd_crc                    6.0
2026-10-01  IND  oecd_cli                  101.4458
2026-10-01  USA  oecd_cli                  100.9566
2025-01-01  NGA  wb_cpi_inflation_pct       23.010124
```

## Publication lag
- OECD CLI: Oct-2026 value was available on 2026-11-29 (observed); exact release date not verified — lag ≤ ~59 days from period start, assumed ~5–6 weeks.
- World Bank WDI: API `lastupdated` = 2026-11-11; latest year 2025 (US CPI 2024) → annual values arrive ~6–11+ months after year end (observed).
- OECD CRC: PDF valid as of 2026-10-16; update cadence not verified.

## Caveats
- If OECD or World Bank fails, the connector still loads the other sources + CRC and sets STATUS `partial (...)`.
- Incremental `since`: OECD `startPeriod=YYYY-MM`, World Bank `date=YYYY:current-year`.
- `last_data_date` = latest oecd_cli date.
- OECD SDMX API has rate limits (not hit here).

## Unverified
- OECD CRC review cadence / exact effective date of the Oct-2026 classification (we use the "Valid as of" date).
- OECD CLI release calendar.
