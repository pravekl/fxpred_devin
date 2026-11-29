"""Download RBI 'Monetary Policy Statements' archive pages (Annualpolicy.aspx) per fiscal year to a raw dir."""
import re, sys, pathlib, time, requests
URL = "https://www.rbi.org.in/Scripts/Annualpolicy.aspx"
out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "raw_rbi"); out.mkdir(exist_ok=True)
s = requests.Session(); s.headers["User-Agent"] = "Mozilla/5.0 (X11; Linux x86_64) Chrome/120"
r = s.get(URL, timeout=60); r.raise_for_status()
def hidden(html):
    return {m.group(1): m.group(2) for m in re.finditer(r'<input type="hidden" name="([^"]+)" id="[^"]*" value="([^"]*)"', html)}
for year in range(2016, 2028):
    data = hidden(r.text); data.update({"hdnYear": str(year), "UsrFontCntr$btn": ""})
    rr = s.post(URL, data=data, timeout=60); rr.raise_for_status()
    (out / f"{year}.html").write_text(rr.text); print(year, len(rr.text)); time.sleep(1)
