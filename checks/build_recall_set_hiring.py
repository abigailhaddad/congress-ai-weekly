"""Builds tests/fixtures/recall/congress-workforce/: known in-scope federal-hiring items from the 119th Congress.

Bills: the newest text version GovInfo has, gzipped (public domain), with the Congress.gov title. For the
NDAA, whose full text is too large for a fixture, an excerpt: the section that grants direct-hire authority,
cut from the enrolled text. Hearings: the title in GovInfo's hearing record (CHRG), since a meeting listing's
title is what the screen sees first.

Items marked heldout were chosen before the screen was run on them (2026-11-28) and were not used to tune it.
Run by hand: python checks/build_recall_set_hiring.py. Needs CONGRESS_API_KEY.
"""
import gzip
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from congress_common import http  # noqa: E402
from congress_ai import sources, topics  # noqa: E402

T = topics.use("congress-workforce")
OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "recall" / "congress-workforce"

BILLS = {
    "119-hr-492": "Schedule Policy/Career and Schedule F: Saving the Civil Service Act",
    "119-hr-697": "Schedule Policy/Career and Schedule F: bill naming Schedule Policy/Career",
    "119-s-918": "Probation, removals and appeals: Protect Our Probationary Employees Act",
    "119-s-662": "Probation, removals and appeals: MERIT Act of 2025",
    "119-s-357": "Layoffs, RIFs and hiring freezes: Federal Freeze Act",
    "119-s-1768": "Hiring authorities: TALENTS Act",
    "119-s-2786": "Hiring authorities: Pipeline to Service Act",
    "119-s-3141": "Layoffs, RIFs and hiring freezes: SAFE Act (federal employees)",
    "119-hr-7392": "Layoffs, RIFs and hiring freezes: hiring freeze on ICE",
}
HEARINGS = {
    "CHRG-119hhrg58538": "Telework and return to office: The Stay-at-Home Federal Workforce",
    "CHRG-119hhrg58803": "Layoffs, RIFs and hiring freezes: Rightsizing Government",
    "CHRG-119hhrg61506": "Pay and locality pay: VA bonus payment practices for VA employees",
}
HELDOUT_BILLS = {
    "119-hr-9596": "Hiring process and assessments: Federal Jobs for STARs Act of 2026",
    "119-s-5376": "Hiring process and assessments: FITNESS Act",
    "119-s-3844": "Layoffs, RIFs and hiring freezes: Fiscal Harms of Federal Firing Act",
    "119-hr-2722": "Layoffs, RIFs and hiring freezes: VA Funding and Workforce Protection Act",
    "119-s-5664": "Hiring authorities: FUTURE of Work Act",
}
HELDOUT_HEARINGS = {
    "CHRG-119shrg60000": "Merit system, OPM and MSPB authority: nomination of Scott Kupor (OPM Director)",
    "CHRG-119hhrg60814": "Layoffs, RIFs and hiring freezes: Locking in the DOGE cuts",
    "CHRG-119hhrg60649": "Hiring authorities: the federal cyber workforce pipeline",
}
# Known negatives: first picked as positives from their short titles, but neither is about federal hiring
# (Claude dropped both in the 2026-11-28 example run, which is how the mistake was found). Kept as precision tests.
NEGATIVES = {
    "119-s-5155": "NOT in scope: a fee on employers seeking permanent labor certification for foreign workers (private-sector hiring).",
    "119-hr-9315": "NOT in scope: renames 'sheltered workshop' in several laws, including a title 40 procurement veterans-preference provision.",
}
# NDAA for FY2026, enrolled: the section granting direct-hire authority (excerpt, not the whole act)
NDAA = {"key": "119-s-1071", "package": "BILLS-119s1071enr",
        "why": "Hiring authorities: a direct-hire section in the FY2026 NDAA"}


def ndaa_excerpt() -> tuple[str, str]:
    text = sources.bill_text(NDAA["package"])
    m = re.search(r"SEC\. \d+\. [^\n]*DIRECT HIRE[^\n]*", text, re.I)
    if not m:
        raise SystemExit("no direct-hire section heading found in the NDAA text")
    nxt = re.search(r"\n\s*SEC\. \d+\. ", text[m.end():])
    body = text[m.start(): m.end() + (nxt.start() if nxt else 4000)]
    return m.group(0).strip(), body


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for k, why in [*BILLS.items(), *HELDOUT_BILLS.items(), *NEGATIVES.items()]:
        pkg = sources.latest_text_package(k)
        text = sources.bill_text(pkg)
        title = sources.bill_detail(k)["title"]
        (OUT / f"{pkg}.txt.gz").write_bytes(gzip.compress(text.encode()))
        rows.append({"id": k, "kind": "bill", "title": title, "text_file": f"{pkg}.txt.gz", "why": why,
                     "url": sources.bill_url(k), "heldout": k in HELDOUT_BILLS,
                     "expect": "negative" if k in NEGATIVES else "positive"})
    heading, body = ndaa_excerpt()
    (OUT / f"{NDAA['package']}.excerpt.txt.gz").write_bytes(gzip.compress(body.encode()))
    rows.append({"id": NDAA["key"], "kind": "bill", "title": sources.bill_detail(NDAA["key"])["title"],
                 "text_file": f"{NDAA['package']}.excerpt.txt.gz", "excerpt": heading, "why": NDAA["why"],
                 "url": sources.bill_url(NDAA["key"]), "heldout": False, "expect": "positive"})
    for p, why in [*HEARINGS.items(), *HELDOUT_HEARINGS.items()]:
        s = http.get(f"https://api.govinfo.gov/packages/{p}/summary", key="govinfo")
        rows.append({"id": p, "kind": "meeting", "title": s["title"], "held": (s.get("heldDates") or [None])[0],
                     "why": why, "url": f"https://www.govinfo.gov/app/details/{p}", "heldout": p in HELDOUT_HEARINGS,
                     "expect": "positive"})
    (OUT / "recall_set.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    for r in rows:
        src = r["title"] + "\n" + (gzip.decompress((OUT / r["text_file"]).read_bytes()).decode() if r.get("text_file") else "")
        print("HELDOUT" if r["heldout"] else "tuning ", r["id"], r["title"][:70], "|", sorted(T.groups(src)))


if __name__ == "__main__":
    main()
