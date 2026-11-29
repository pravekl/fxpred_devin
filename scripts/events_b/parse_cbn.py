"""Parse CBN MPC communiques from https://www.cbn.gov.ng/api/GetAllMpc (JSON behind
https://www.cbn.gov.ng/Documents/MonetaryPolicy.html) into policy-decision rows.

One row per communique number: the first release (title without 'Personal Statement').
date = last meeting day stated in the communique title (= day the communique was read);
documentDate (upload date) is printed alongside for cross-checking.
"""
import json, re, sys, datetime as dt
from urllib.parse import quote
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
d = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "cbnmpc.json"))
first = {}
for x in d:
    t = re.sub(r"\s+", " ", x["title"])
    m = re.search(r"Communiq[uée]+\s*No\.?\s*(\d+)", t, re.I)
    if not m or re.search(r"personal statement", t, re.I):
        continue
    n = int(m.group(1)); doc = dt.datetime.strptime(x["documentDate"], "%d/%m/%Y").date()
    if n not in first or doc < first[n][0]:
        first[n] = (doc, t, x["link"])

def last_day(t):
    t = re.sub(r"(\d+)(st|nd|rd|th)", r"\1", t)
    t = re.sub(r"Monetary Policy Committee.*?(held on|Meeting of|Meeting Held|of)\s", "", t, count=1, flags=re.I) or t
    mon = re.findall(MONTHS, t, re.I)
    yr = re.findall(r"(20\d\d)", t)
    days = [int(x) for x in re.findall(r"\b(\d{1,2})\b", t) if 1 <= int(x) <= 31]
    if not (mon and yr and days):
        return None
    return dt.datetime.strptime(f"{mon[-1].title()} {days[-1]} {yr[-1]}", "%B %d %Y").date()

for n in sorted(first):
    doc, t, link = first[n]
    ld = last_day(t) or last_day("of " + link.rsplit("/", 1)[-1])
    if ld is None or not (dt.date(2016, 1, 1) <= (ld or doc) <= dt.date(2027, 3, 29)):
        if doc.year >= 2016: print("UNPARSED", n, doc, t)
        continue
    url = "https://www.cbn.gov.ng" + quote(link)
    flag = "" if ld == doc else f"DOCDATE_DIFFERS({doc})"
    print(f"{ld},{n},{url},{flag},{t}")
