"""Independent recall check for one finished week.

Runs GovInfo full-text searches (GovInfo's own search engine, not this repo's patterns or fetch code) for
bill text and Congressional Record sections published in the week, then compares the hits with
out/<week>.items.json from a pipeline run:

  - found by search, never screened by the pipeline   -> a screen or fetch miss
  - screened, dropped by Claude                         -> listed for a person to judge
  - screened and kept                                   -> fine

    python checks/recall_week.py 2026-11-16 out/
"""
import datetime as dt
import json
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from congress_ai import http, sources  # noqa: E402

PHRASES = ['"artificial intelligence"', '"machine learning"', "deepfake", '"digital replica"', '"synthetic media"',
           "cybersecurity", '"critical infrastructure"', '"cyber incident"', "ransomware",
           '"export control"', "semiconductor", '"integrated circuit"', '"data center"', "biosecurity",
           '"gene synthesis"', '"synthetic DNA"', '"National Institute of Standards and Technology"',
           '"information technology"', "preemption"]


def search(q: str) -> list[dict]:
    out, mark = [], "*"
    while mark:
        d = _post(q, mark)
        out += d.get("results") or []
        nm = d.get("offsetMark")
        mark = unquote(nm) if nm and d.get("results") else None
    return out


def _post(q: str, mark: str) -> dict:
    import requests
    r = requests.post("https://api.govinfo.gov/search", params={"api_key": http.govinfo_key()},
                      json={"query": q, "pageSize": 1000, "offsetMark": mark}, timeout=120)
    r.raise_for_status()
    return r.json()


def main(week: str, out_dir: str) -> None:
    start = dt.date.fromisoformat(week)
    end = start + dt.timedelta(days=6)
    items = {x["id"]: x for x in json.loads((Path(out_dir) / f"{week}.items.json").read_text())}
    meta = json.loads((Path(out_dir) / f"{week}.json").read_text())
    found = defaultdict(set)   # pipeline id -> phrases
    titles = {}
    for coll in ("BILLS", "CREC"):
        for ph in PHRASES:
            q = f"{ph} collection:({coll}) publishdate:range({start},{end})"
            for r in search(q):
                if coll == "BILLS":
                    m = sources.PKG.match(r["packageId"])
                    if not m:
                        continue
                    k = sources.bill_key(m.group(1), m.group(2), m.group(3))
                else:
                    k = r.get("granuleId")
                    if not k:
                        continue
                found[k].add(ph)
                titles[k] = r.get("title")
    rows = {"kept": [], "dropped": [], "unreviewed": [], "not_screened": []}
    for k, phs in sorted(found.items()):
        x = items.get(k)
        status = x["verdict"]["status"] if x else "not_screened"
        rows[status].append({"id": k, "title": titles[k], "phrases": sorted(phs)})
    print(json.dumps({"week": week, "search_hits": len(found), **{s: len(v) for s, v in rows.items()},
                      "pipeline_excluded": meta.get("excluded")}, indent=1))
    for s in ("not_screened", "dropped"):
        print(f"\n== {s}")
        for r in rows[s]:
            print(f"  {r['id']}  {str(r['title'])[:90]}  {r['phrases']}")
    (Path(out_dir) / f"{week}.recall.json").write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "out")
