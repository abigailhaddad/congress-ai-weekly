"""Draft the committee short-name table from Congress.gov's committee list.

  CONGRESS_API_KEY=... python checks/build_committees.py 119

Writes tests/fixtures/committees-<congress>.json (top-level committees: no parent) and prints draft rows for
src/congress_ai/committees.py. The short names in that file are hand-edited; this only drafts them.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from congress_ai import http  # noqa: E402

congress = sys.argv[1] if len(sys.argv) > 1 else "119"
rows = {}
for chamber in ("house", "senate", "joint"):
    offset = 0
    while True:
        d = http.get(f"https://api.congress.gov/v3/committee/{congress}/{chamber}",
                     {"format": "json", "limit": 100, "offset": offset}, key="congress")
        cs = d.get("committees") or []
        for c in cs:
            if "parent" not in c:
                rows[c["systemCode"]] = {"code": c["systemCode"], "chamber": c["chamber"], "name": c["name"],
                                         "type": c.get("committeeTypeCode")}
        if len(cs) < 100:
            break
        offset += 100
out = Path(__file__).resolve().parents[1] / f"tests/fixtures/committees-{congress}.json"
out.write_text(json.dumps(sorted(rows.values(), key=lambda r: r["code"]), indent=1) + "\n")
for r in sorted(rows.values(), key=lambda r: r["code"]):
    short = r["name"].removesuffix(" Committee").removeprefix("Committee on ")
    print(f'    ("{r["code"]}", "{r["chamber"]}", "{r["name"]}", "{short}"),')
