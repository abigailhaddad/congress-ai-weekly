"""Turns source records into screened items: the passages around each keyword hit, for Claude to read.

An item's `source` is all the text the item came from (title, bill text, witnesses, Record text); every
quote in the email must be found in it. `passages` are excerpts of `source`, at most MAX_PASSAGES, chosen
so each matched group is represented before a group repeats.
"""
from __future__ import annotations

import re

from . import patterns

WINDOW = 260          # characters either side of a hit
MAX_PASSAGES = 6
HEAD = 1500           # characters of an item's opening shown when no passage hits (and with a description retry)


def _snap(text: str, i: int, j: int) -> tuple[int, int]:
    """Widen [i, j) to sentence-ish boundaries within the window."""
    lo = max(0, i - WINDOW)
    hi = min(len(text), j + WINDOW)
    left = max(text.rfind(". ", lo, i), text.rfind("\n\n", lo, i))
    lo = left + 2 if left >= 0 else lo
    right = text.find(". ", j, hi)
    hi = right + 1 if right >= 0 else hi
    while lo > 0 and not text[lo - 1].isspace() and lo > i - WINDOW - 40:
        lo -= 1
    while hi < len(text) and not text[hi].isspace() and hi < j + WINDOW + 40:
        hi += 1
    return lo, hi


def passages(text: str, hit_fn=patterns.hits) -> tuple[list[dict], set[str]]:
    hs = hit_fn(text)
    if not hs:
        return [], set()
    spans = []   # merged [lo, hi, groups, first_hit_pos]
    for i, j, g in hs:
        lo, hi = _snap(text, i, j)
        if spans and lo <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], hi)
            spans[-1][2].add(g)
        else:
            spans.append([lo, hi, {g}, i])
    chosen, covered = [], set()
    for s in spans:                       # one passage per new group first
        if s[2] - covered:
            chosen.append(s)
            covered |= s[2]
        if len(chosen) >= MAX_PASSAGES:
            break
    for s in spans:                       # then fill in order
        if len(chosen) >= MAX_PASSAGES:
            break
        if s not in chosen:
            chosen.append(s)
    chosen.sort(key=lambda s: s[0])
    out = [{"start": s[0], "end": s[1], "text": re.sub(r"\s+", " ", text[s[0]:s[1]]).strip(), "groups": sorted(s[2]),
            "hit": s[3]} for s in chosen]
    return out, {g for _, _, g in hs}


def head_passage(text: str) -> dict:
    """The opening of an item's source (title and first lines), as one passage."""
    return {"start": 0, "end": min(HEAD, len(text)), "text": re.sub(r"\s+", " ", text[:HEAD]).strip(), "groups": [], "hit": 0}


def screen_item(item: dict) -> dict | None:
    """Adds passages and matched groups to item (which has `source`); None if nothing matches. An item with `force`
    passes anyway (a meeting on a listed bill); one with `always_screened` (a meeting of a committee in the topic's
    always_screen_committees) that matches nothing is shown to Claude as the opening of its source."""
    ps, gs = passages(item["source"])
    if not ps and not item.get("force"):
        return None
    if not ps and item.get("always_screened"):
        ps = [head_passage(item["source"])]
    item["passages"], item["groups"] = ps, sorted(gs)
    return item


def explore_passages(item: dict) -> dict:
    """Passages for an explored item: around exploration-term hits, or, for a control item that hits
    nothing, the opening of the source (title and first lines)."""
    ps, terms = passages(item["source"], patterns.broad_hits)
    if not ps:
        ps = [head_passage(item["source"])]
    item["passages"], item["groups"], item["broad_terms"] = ps, [], sorted(terms)
    return item


def screen_doc(item: dict) -> dict:
    """A GAO decision or an ethics committee release (gao.py, ethics.py): each goes to Claude whether or not the screen
    matches, since the list is already narrow. Passages are around the screen's hits; with no hit, the opening of the
    text (title and first lines). screen_hit records which."""
    ps, gs = passages(item["source"])
    item["screen_hit"] = bool(ps)
    if not ps:
        head = re.sub(r"\s+", " ", item["source"][:HEAD]).strip()
        ps = [{"start": 0, "end": min(HEAD, len(item["source"])), "text": head, "groups": [], "hit": 0}]
    item["passages"], item["groups"] = ps, sorted(gs)
    return item
