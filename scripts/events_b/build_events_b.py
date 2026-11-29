"""Build data/events_parts/events_b.csv from parse_rbi.py and parse_cbn.py outputs.

Usage: python fetch_rbi_years.py raw_rbi && python parse_rbi.py raw_rbi > rbi_rows.csv
       curl -A Mozilla/5.0 https://www.cbn.gov.ng/api/GetAllMpc > cbnmpc.json && python parse_cbn.py cbnmpc.json > cbn_rows.csv
       python build_events_b.py rbi_rows.csv cbn_rows.csv data/events_parts/events_b.csv
"""
import csv, sys
rbi, cbn, out = sys.argv[1:4]
rows = []
for line in open(rbi):
    d, kind, url, _ = line.rstrip("\n").split(",")
    ev = "RBI bi-monthly monetary policy statement" if "pre-MPC" in kind else "RBI MPC rate decision"
    rows.append((d, ev, "policy_decision", "INR", url))
for r in csv.reader(open(cbn)):
    if r[0].startswith("UNPARSED"):
        raise SystemExit(f"unparsed CBN communique: {r}")
    rows.append((r[0], "CBN MPC rate decision", "policy_decision", "NGN", r[2]))
rows.sort(key=lambda r: (r[0], r[3]))
with open(out, "w", newline="") as f:
    w = csv.writer(f); w.writerow(["date", "event", "event_type", "currency", "source_url"]); w.writerows(rows)
print(len(rows), "rows")
