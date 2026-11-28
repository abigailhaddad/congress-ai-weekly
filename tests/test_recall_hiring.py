"""Known federal-hiring items from the 119th Congress must pass the hiring screen.

Built by checks/build_recall_set_hiring.py: Schedule F and Policy/Career bills, probationary-period and
removal bills, hiring freezes and RIFs, direct-hire and Pathways bills, USAJOBS bills, the FY2026 NDAA's
direct-hire section, and workforce hearings. Hearings are tested on their GovInfo title alone, which is
harder than production (a meeting listing also carries witnesses and documents). Three held-out hearing
titles missed on first try and stay listed as known misses rather than being tuned away.
"""
import gzip
import json
from pathlib import Path

from congress_ai import topics

FIX = Path(__file__).parent / "fixtures" / "recall" / "congress-workforce"
ROWS = json.loads((FIX / "recall_set.json").read_text())
T = topics.get("congress-workforce")
KNOWN_MISSES = {
    "CHRG-119shrg60000",   # "NOMINATION OF SCOTT KUPOR AND ERIC M. UELAND": the listing names OPM, the title doesn't
    "CHRG-119hhrg60814",   # "LOCKING IN THE DOGE CUTS: ENDING WASTE, FRAUD, AND ABUSE FOR GOOD"
    "CHRG-119hhrg60649",   # "PREPARING THE PIPELINE: EXAMINING THE STATE OF AMERICA'S CYBER WORKFORCE"
}


def source(r):
    text = gzip.decompress((FIX / r["text_file"]).read_bytes()).decode() if r.get("text_file") else ""
    return r["title"] + "\n\n" + text


POSITIVES = [r for r in ROWS if r.get("expect", "positive") == "positive"]


def test_every_known_positive_passes():
    assert [r["id"] for r in POSITIVES if r["id"] not in KNOWN_MISSES and not T.groups(source(r))] == []


def test_negatives_are_marked():
    # two bills first picked as positives turned out to be private-sector hiring and a renaming bill
    assert {r["id"] for r in ROWS if r.get("expect") == "negative"} == {"119-s-5155", "119-hr-9315"}


def test_known_misses_still_miss():
    for r in ROWS:
        if r["id"] in KNOWN_MISSES:
            assert not T.groups(source(r)), f"{r['id']} passes now: move it out of KNOWN_MISSES"


def test_ndaa_excerpt_is_the_direct_hire_section():
    r = next(r for r in ROWS if r.get("excerpt"))
    assert "direct hire" in r["excerpt"].lower()
    assert "authorities" in T.groups(source(r))
