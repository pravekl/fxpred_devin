"""Build data/events_parts/events_a.csv from official pages saved in RAW_DIR.

Expected raw files (fetched once; bls.gov via a real browser because curl gets 403):
  fed_cal.html        https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm
  fed<YYYY>.html      https://www.federalreserve.gov/monetarypolicy/fomchistorical<YYYY>.htm (2016-2020)
  boe_upcoming.html   https://www.bankofengland.co.uk/monetary-policy/upcoming-mpc-dates
  mpcvoting.xlsx      https://www.bankofengland.co.uk/-/media/boe/files/monetary-policy-summary-and-minutes/mpcvoting.xlsx
  bls_archive.html    https://www.bls.gov/bls/news-release/cpi.htm
  bls_sched.html      https://www.bls.gov/schedule/news_release/cpi.htm
  ons_prev_<N>.html   https://www.ons.gov.uk/economy/inflationandpriceindices/bulletins/consumerpriceinflation/previousreleases?page=N
  ons_rel_<mmmYYYY>.html https://www.ons.gov.uk/releases/consumerpriceinflationuk<monthYYYY>
Requires beautifulsoup4 + openpyxl (not in requirements.txt; build-time only).
"""
import csv
import datetime as dt
import glob
import os
import re
import sys

import openpyxl
from bs4 import BeautifulSoup

RAW = os.environ.get("RAW_DIR", "/tmp/ev")
START, END = dt.date(2016, 1, 1), dt.date(2027, 3, 29)
TODAY = dt.date.fromisoformat(os.environ.get("AS_OF", dt.date.today().isoformat()))
OUT = os.path.join(os.path.dirname(__file__), "..", "..", "data", "events_parts", "events_a.csv")
MONTHS = {m: i for i, m in enumerate(
    "january february march april may june july august september october november december".split(), 1)}
MON3 = {k[:3]: v for k, v in MONTHS.items()}

FED_CAL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
FED_HIST = "https://www.federalreserve.gov/monetarypolicy/fomchistorical{}.htm"
BOE_XLSX = "https://www.bankofengland.co.uk/-/media/boe/files/monetary-policy-summary-and-minutes/mpcvoting.xlsx"
BOE_UPCOMING = "https://www.bankofengland.co.uk/monetary-policy/upcoming-mpc-dates"
BLS_SCHED = "https://www.bls.gov/schedule/news_release/cpi.htm"
ONS = "https://www.ons.gov.uk"


def raw(name):
    return os.path.join(RAW, name)


def soup(name):
    with open(raw(name), encoding="utf-8") as f:
        return BeautifulSoup(f.read(), "html.parser")


def statement_dates(node):
    return sorted({dt.datetime.strptime(d, "%Y%m%d").date()
                   for d in re.findall(r"monetary(\d{8})[a-z]\d?\.htm", str(node))})


def fomc():
    rows = []
    for y in range(2016, 2021):
        for p in soup(f"fed{y}.html").select(".panel"):
            head = p.select_one(".panel-heading").get_text(" ", strip=True)
            if "notation vote" in head or "cancelled" in head:
                continue
            ds = statement_dates(p)
            if "unscheduled" in head:
                # Only the March 2020 unscheduled meetings changed the target range.
                if not (y == 2020 and head.startswith("March")):
                    continue
                rows.append((ds[0], "FOMC rate decision (unscheduled)", FED_HIST.format(y)))
            else:
                rows.append((ds[0], "FOMC rate decision", FED_HIST.format(y)))
    for p in soup("fed_cal.html").select(".panel"):
        m = re.match(r"(\d{4}) FOMC Meetings", p.select_one(".panel-heading").get_text(" ", strip=True))
        if not m:
            continue
        year = int(m.group(1))
        for r in p.select(".fomc-meeting"):
            dnode = r.select_one(".fomc-meeting__date")
            if not dnode:
                continue
            dtext = dnode.get_text(strip=True)
            if "notation vote" in dtext or "unscheduled" in dtext or "cancelled" in dtext:
                continue
            ds = statement_dates(r)
            if ds:
                d = ds[0]
            else:
                month = r.select_one(".fomc-meeting__month").get_text(strip=True).split("/")[-1].lower()
                mnum = MONTHS.get(month) or MON3[month[:3]]
                d = dt.date(year, mnum, int(re.findall(r"\d+", dtext)[-1]))
            ev = "FOMC rate decision"
            if d > TODAY and year >= 2027:
                ev += " (provisional)"  # page: "Each meeting date is tentative until confirmed at the meeting immediately preceding it"
            rows.append((d, ev, FED_CAL))
    return [(d, e, "policy_decision", "USD", u) for d, e, u in rows]


def boe():
    wb = openpyxl.load_workbook(raw("mpcvoting.xlsx"), read_only=True)
    hist = {r[1].date() for r in wb["Bank Rate Decisions"].iter_rows(values_only=True)
            if isinstance(r[1], dt.datetime)}
    text = re.sub(r"\s+", " ", soup("boe_upcoming.html").get_text(" "))
    upcoming = set()
    for year in (2026, 2027):
        seg = text.split(f"{year} confirmed dates", 1)[1]
        seg = re.split(r"\d{4} confirmed dates|Monetary Policy Committee Reports", seg)[0]
        for day, mon in re.findall(r"Thursday (\d{1,2}) (\w+)", seg):
            upcoming.add(dt.date(year, MONTHS[mon.lower()], int(day)))
    rows = [(d, "BoE MPC rate decision", "policy_decision", "GBP", BOE_XLSX) for d in hist if d.year < 2026]
    rows += [(d, "BoE MPC rate decision", "policy_decision", "GBP", BOE_UPCOMING) for d in upcoming]
    missing = {d for d in hist if d.year >= 2026} - upcoming
    if missing:
        sys.exit(f"BoE xlsx dates missing from upcoming page: {missing}")
    return rows


def us_cpi():
    rows = {}
    for a in soup("bls_archive.html").find_all("a", href=re.compile(r"cpi_\d{8}\.htm$")):
        d = dt.datetime.strptime(re.search(r"cpi_(\d{8})", a["href"]).group(1), "%m%d%Y").date()
        ref = re.match(r"(\w+ \d{4}) Consumer Price Index", a.find_parent("li").get_text(" ", strip=True)).group(1)
        rows[d] = (d, f"US CPI release ({ref})", "cpi_release", "USD", "https://www.bls.gov" + a["href"])
    text = re.sub(r"\s+", " ", soup("bls_sched.html").get_text(" "))
    for ref, mon, day, year in re.findall(r"(\w+ \d{4}) (\w{3})\.? (\d{1,2}), (\d{4}) 08:30 AM", text):
        d = dt.date(int(year), MON3[mon.lower()], int(day))
        rows.setdefault(d, (d, f"US CPI release ({ref})", "cpi_release", "USD", BLS_SCHED))
    return list(rows.values())


def uk_cpi():
    rows = {}
    for f in sorted(glob.glob(raw("ons_prev_*.html"))):
        for a in BeautifulSoup(open(f, encoding="utf-8").read(), "html.parser").select("a[data-gtm-search-result-release-date]"):
            d = dt.datetime.strptime(a["data-gtm-search-result-release-date"], "%Y%m%d").date()
            ref = a.get_text(" ", strip=True).split(":", 1)[-1].strip()
            rows[d] = (d, f"UK CPI release ({ref})", "cpi_release", "GBP", ONS + a["data-gtm-search-result-url"])
    for f in sorted(glob.glob(raw("ons_rel_*.html"))):
        slug = re.search(r"ons_rel_(\w+)\.html", f).group(1)
        text = re.sub(r"\s+", " ", BeautifulSoup(open(f, encoding="utf-8").read(), "html.parser").get_text(" "))
        m = re.search(r"Release date: (\d{1,2}) (\w+) (\d{4})", text)
        d = dt.date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
        ref = re.match(r"([a-z]+)(\d{4})", slug)
        ev = f"UK CPI release ({ref.group(1).capitalize()} {ref.group(2)})"
        if re.search(r"provisional", text, re.I):
            ev += " (provisional)"
        rows.setdefault(d, (d, ev, "cpi_release", "GBP", f"{ONS}/releases/consumerpriceinflationuk{slug}"))
    return list(rows.values())


def main():
    rows = [r for r in fomc() + boe() + us_cpi() + uk_cpi() if START <= r[0] <= END]
    rows.sort(key=lambda r: (r[0], r[3], r[2]))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "event", "event_type", "currency", "source_url"])
        for r in rows:
            w.writerow([r[0].isoformat(), *r[1:]])
    print(f"wrote {len(rows)} rows to {os.path.normpath(OUT)}")


if __name__ == "__main__":
    main()
