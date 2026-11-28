"""Known in-scope items from the 119th Congress must pass the keyword screen without the AI-words group.

The set (fixtures/recall/recall_set.json, built by checks/build_recall_set.py) is cyber incident and
critical-infrastructure bills and hearings, chip export-control bills, biosecurity and data-center bills.
Items marked heldout were chosen after the patterns were tuned, to measure recall on unseen items; two of
those failed on first try (an agroterrorism hearing, a science-and-standards hearing) and are listed in
KNOWN_MISSES rather than forced to pass.
"""
import gzip
import json
from pathlib import Path

from congress_ai import topics

FIX = Path(__file__).parent / "fixtures" / "recall" / "congress-ai"
ROWS = json.loads((FIX / "recall_set.json").read_text())
AI = topics.get("congress-ai")
KNOWN_MISSES = {"CHRG-119shrg64653"}   # "MEASURING WHAT MATTERS: SCIENCE, STANDARDS, AND STRATEGIC COMPETITION": title only


def source(r):
    text = gzip.decompress((FIX / r["text_file"]).read_bytes()).decode() if r.get("text_file") else ""
    return r["title"] + "\n\n" + text


def test_every_known_positive_passes_without_ai_words():
    missed = [r["id"] for r in ROWS
              if r["id"] not in KNOWN_MISSES and not (AI.groups(source(r)) - {"ai"})]
    assert missed == []


def test_known_misses_still_miss():
    # if one starts passing, move it out of KNOWN_MISSES
    for r in ROWS:
        if r["id"] in KNOWN_MISSES:
            assert not (AI.groups(source(r)) - {"ai"})


def test_set_is_mostly_free_of_ai_words():
    assert sum(not r["ai_words_in_text"] for r in ROWS) >= 20
