"""Known items for congress-transparency must pass its keyword screen, and known out-of-scope items must not.

Built by checks/build_recall_set_governance.py from 119th Congress bills found by GovInfo title searches and bills
read by hand from the week of 2026-11-16, the week the screen was tuned on (none is held out). Negatives are bills
the screen must leave out.
"""
import gzip
import json
from pathlib import Path

from congress_ai import topics

FIX = Path(__file__).parent / "fixtures" / "recall" / "congress-transparency"
ROWS = json.loads((FIX / "recall_set.json").read_text())
T = topics.get("congress-transparency")


def source(r):
    return r["title"] + "\n\n" + gzip.decompress((FIX / r["text_file"]).read_bytes()).decode()


def test_every_known_positive_passes():
    assert [r["id"] for r in ROWS if r["expect"] == "positive" and not T.groups(source(r))] == []


def test_every_known_negative_is_left_out():
    assert [r["id"] for r in ROWS if r["expect"] == "negative" and T.groups(source(r))] == []
