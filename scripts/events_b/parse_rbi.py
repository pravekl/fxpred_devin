"""Parse RBI Annualpolicy.aspx yearly pages (from fetch_rbi_years.py) into policy-decision rows.

A decision row = a dated block on the page containing the decision document:
'Resolution of the Monetary Policy Committee' (MPC era, Oct 2016+) or the Governor's
'Statement by ... on the ... Bi-monthly Monetary Policy' (pre-MPC). Future meetings come from
the 'Meeting Schedule of the Monetary Policy Committee for 2026-2027' entry on the same page.
"""
import re, html, sys, pathlib, datetime as dt
raw = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "raw_rbi")
BASE = "https://www.rbi.org.in/Scripts/"
DATE = re.compile(r"([A-Z][a-z]{2} \d\d, \d{4}) ")
rows = {}
for f in sorted(raw.glob("*.html")):
    t = f.read_text(errors="ignore")
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", t, flags=re.S)
    seg = t[t.find("Monetary Policy Statements"):t.find('id="treeYear"')]
    seg = re.sub(r'<a[^>]*href="([^"]*)"[^>]*>', r" [\1] ", seg)
    txt = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", seg)))
    hits = list(DATE.finditer(txt))
    for i, m in enumerate(hits):
        block = txt[m.end(): hits[i + 1].start() if i + 1 < len(hits) else len(txt)]
        d = dt.datetime.strptime(m.group(1), "%b %d, %Y").date()
        r = (re.search(r"Resolution of the Monetary Policy Committee[^\[]*\[([^\]]+)\] Full Document", block)
             or re.search(r"\[([^\]]+prid=[^\]]+)\][^\[]*Resolution of the Monetary Policy Committee", block))
        kind = "RBI MPC policy decision (Resolution of the MPC)"
        if not r:
            r = re.search(r"Statement by [^\[]*Bi-monthly Monetary Policy[^\[]*\[([^\]]+prid=[^\]]+)\]", block)
            kind = "RBI bi-monthly monetary policy statement (pre-MPC)"
        if r:
            url = r.group(1)
            if not url.startswith("http"):
                url = BASE + url
            url = re.sub(r"^https?://(www\.)?rbi\.org\.in/scripts/", BASE, url, flags=re.I)
            rows[d] = (kind, url, f.stem)
    sch = re.search(r"Meeting Schedule of the Monetary Policy Committee for (\d{4})-(\d{4}) (.*?)(?: [A-Z][a-z]{2} \d\d, \d{4} |$)", txt)
    if f.stem == max(p.stem for p in raw.glob("*.html")) and sch:
        for mm in re.finditer(r"([A-Z][a-z]+) [\d ,and]*?(\d+), (\d{4})", sch.group(3)):
            d = dt.datetime.strptime(f"{mm.group(1)} {mm.group(2)} {mm.group(3)}", "%B %d %Y").date()
            if d not in rows:
                rows[d] = ("RBI MPC policy decision (scheduled; per RBI MPC meeting schedule 2026-27)",
                           BASE + "Annualpolicy.aspx", f.stem)
for d in sorted(rows):
    if dt.date(2016, 1, 1) <= d <= dt.date(2027, 3, 29):
        k, u, fy = rows[d]
        print(f"{d},{k},{u},{fy}")
