"""The keyword screen and exploration terms of the active topic.

The patterns themselves live in one readable file per topic: src/congress_ai/topics/ai.py (AI safety) and
src/congress_ai/topics/hiring.py (federal hiring). These functions apply the active topic's patterns
(topics.use() picks it; run.py does that from --topic).
"""
from __future__ import annotations

from .topics import active


def hits(text: str) -> list[tuple[int, int, str]]:
    """Every screen match in text as (start, end, group), in order of position."""
    return active().hits(text)


def groups(text: str) -> set[str]:
    return active().groups(text)


def broad_terms(text: str) -> list[str]:
    """Labels of the exploration terms that appear in text."""
    return active().broad_terms(text)


def broad_hits(text: str) -> list[tuple[int, int, str]]:
    return active().broad_hits(text)
