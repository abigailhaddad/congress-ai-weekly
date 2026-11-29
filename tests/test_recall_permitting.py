"""Known items for congress-permitting must pass its keyword screen, and known out-of-scope items must not.

Built by checks/build_recall_set_energy.py from the bills the editor's brief named and bills seen while tuning the
screen on the four weeks starting 2026-10-26 (none is held out). Negatives are bills the screen must leave out.
"""
import gzip
import json
from pathlib import Path

from congress_ai import topics

FIX = Path(__file__).parent / "fixtures" / "recall" / "congress-permitting"
ROWS = json.loads((FIX / "recall_set.json").read_text())
T = topics.get("congress-permitting")


def source(r):
    return r["title"] + "\n\n" + gzip.decompress((FIX / r["text_file"]).read_bytes()).decode()


def test_every_known_positive_passes():
    assert [r["id"] for r in ROWS if r["expect"] == "positive" and not T.groups(source(r))] == []


def test_every_known_negative_is_left_out():
    assert [r["id"] for r in ROWS if r["expect"] == "negative" and T.groups(source(r))] == []
