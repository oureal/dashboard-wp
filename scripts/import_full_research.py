#!/usr/bin/env python3
"""Import externally researched ranking data without an API credential."""
import datetime as dt
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("businessDrivers", "monitoring", "portfolioOverlap", "bear", "base", "bull", "filing", "filingSource", "fundamentalConclusion", "valuationModel", "analystDisagreement", "analystContext")
def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: import_full_research.py verified-research.json")
    payload = json.loads(Path(sys.argv[1]).read_text())
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    if payload["asOf"] != today or payload["horizon"] != "2033-12-31":
        sys.exit("Research date or horizon invalid")
    path = ROOT / "index.html"
    html = path.read_text()
    anchor = html.index("<!-- investment-ranking-v2:start -->")
    match = re.search(r"const entries=(\[.*?\]);", html[anchor:], re.S)
    entries = json.loads(match.group(1))
    rows = payload["entries"]
    by_name = {r["name"]: r for r in rows}
    if len(rows) != len(by_name) or set(by_name) != {e["name"] for e in entries}:
        sys.exit("Research universe incomplete or duplicated")
    for e in entries:
        r = by_name[e["name"]]
        d = r["deepAnalysis"]
        if any(not isinstance(d.get(k), str) or not d[k].strip() for k in FIELDS):
            sys.exit("Incomplete fundamental research: " + e["name"])
        if not d["filingSource"].startswith("https://"):
            sys.exit("Missing issuer source")
        if "ETF" not in e["name"]:
            for k in ("analystTarget", "currentPrice", "analystCount"):
                if not isinstance(r[k], (int, float)) or not math.isfinite(r[k]) or r[k] <= 0:
                    sys.exit("Invalid consensus: " + e["name"])
            if not r["analystSource"].startswith("https://") or not r["analystCurrency"] or not r["analystEvidence"]:
                sys.exit("Missing consensus evidence")
            for k in ("analystTarget", "analystCount", "analystSource", "analystCurrency", "analystEvidence"):
                e[k] = r[k]
            e["analystUpside"] = round(100 * (r["analystTarget"] / r["currentPrice"] - 1), 2)
            e["analystAsOf"] = today
        for k in ("fit", "priority", "thesis", "risk", "estimate", "rankingScore", "rankingMethod"):
            e[k] = r[k]
        if not isinstance(e["rankingScore"], (int, float)) or not math.isfinite(e["rankingScore"]):
            sys.exit("Invalid score")
        e["reviewAsOf"] = today
        e["deepAnalysis"] = dict(d, asOf=today, horizon=payload["horizon"])
    entries.sort(key=lambda e: e["rankingScore"], reverse=True)
    for i, e in enumerate(entries, 1):
        e["rank"] = i
    replacement = "const entries=" + json.dumps(entries, ensure_ascii=False, separators=(",", ":")) + ";"
    path.write_text(html[:anchor+match.start()] + replacement + html[anchor+match.end():], encoding="utf-8")
    print(f"Imported {len(entries)} researched entries. Source accuracy requires independent verification.")
if __name__ == "__main__":
    main()
