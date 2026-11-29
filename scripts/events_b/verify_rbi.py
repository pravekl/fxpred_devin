"""Fetch each RBI press-release URL in rbi_rows.csv and print its title + press-release date for verification."""
import re, sys, time, html, requests
s = requests.Session(); s.headers["User-Agent"] = "Mozilla/5.0 (X11; Linux x86_64) Chrome/120"
for line in open(sys.argv[1]):
    d, kind, url, fy = line.strip().split(",")
    if "prid=" not in url:
        print(d, "SKIP", url); continue
    t = s.get(url, timeout=60).text
    title = re.search(r'<td align="center" class="tableheader"><b>(.*?)</b>', t, re.S)
    title = re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", " ", title.group(1)))).strip() if title else "?"
    date = re.search(r"Date\s*:\s*</b>\s*([A-Za-z]{3} \d\d, \d{4})|Date\s*:\s*([A-Za-z]{3} \d\d, \d{4})", re.sub("<[^>]+>", "", t))
    print(d, "|", (date.group(1) or date.group(2)) if date else "?", "|", title[:120], flush=True)
    time.sleep(0.7)
