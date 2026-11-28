"""Topics: one module per email, sharing the whole pipeline.

A topic module (topics/ai.py, topics/hiring.py) defines SLUG, TAG (the Buttondown tag), SCHEDULE, GROUPS (the
keyword screen), BROAD (exploration terms), LABELS (closed label set: definition and the regex a label's quote
must match), the prompt wording that differs (SCOPE, KEEP_RULE, CENTRALITY_EXAMPLES, QUOTE_RULE, FALSE_HITS),
LABEL_PRIORITY and LEAD_SUBSTANTIAL_LABELS (ordering and the lead), and GROUP_LABEL.

run.py calls use(slug) once; everything else asks active() for the current topic.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

from . import ai, hiring

MODULES: dict[str, ModuleType] = {m.SLUG: m for m in (ai, hiring)}
SITE = "https://data-stories.abigailhaddad.com/{slug}/"
LIST_URL = "https://github.com/abigailhaddad/congress-ai-weekly/blob/main/lists/{slug}/{week}.md"


@dataclass
class Topic:
    m: ModuleType
    compiled: dict = field(init=False)
    broad_compiled: dict = field(init=False)
    label_re: dict = field(init=False)

    def __post_init__(self):
        self.compiled = {g: [re.compile(p, re.I) for p in ps] for g, ps in self.m.GROUPS.items()}
        self.broad_compiled = {k: re.compile(v, re.I) for k, v in self.m.BROAD.items()}
        self.label_re = {k: re.compile(v[1], re.I) for k, v in self.m.LABELS.items()}

    def __getattr__(self, name):          # SLUG, TAG, GROUPS, BROAD, LABELS, SCOPE, ... from the module
        return getattr(self.m, name)

    # screen
    def hits(self, text: str) -> list[tuple[int, int, str]]:
        out = []
        for g, ps in self.compiled.items():
            for p in ps:
                out += [(x.start(), x.end(), g) for x in p.finditer(text or "")]
        return sorted(out)

    def groups(self, text: str) -> set[str]:
        return {g for _, _, g in self.hits(text)}

    # exploration
    def broad_terms(self, text: str) -> list[str]:
        return [k for k, p in self.broad_compiled.items() if p.search(text or "")]

    def broad_hits(self, text: str) -> list[tuple[int, int, str]]:
        out = []
        for k, p in self.broad_compiled.items():
            out += [(x.start(), x.end(), k) for x in p.finditer(text or "")]
        return sorted(out)

    # paths and links
    @property
    def state_path(self) -> Path:
        return Path("state") / f"{self.SLUG}.json"

    @property
    def explore_dir(self) -> Path:
        return Path("exploration") / self.SLUG

    @property
    def lists_dir(self) -> Path:
        return Path("lists") / self.SLUG

    @property
    def site(self) -> str:
        return SITE.format(slug=self.SLUG)

    def list_url(self, week) -> str:
        return LIST_URL.format(slug=self.SLUG, week=week)


_TOPICS = {slug: Topic(m) for slug, m in MODULES.items()}
_active = {"slug": ai.SLUG}


def use(slug: str) -> Topic:
    if slug not in _TOPICS:
        raise SystemExit(f"unknown topic {slug!r}; known: {', '.join(_TOPICS)}")
    _active["slug"] = slug
    return _TOPICS[slug]


def active() -> Topic:
    return _TOPICS[_active["slug"]]


def get(slug: str) -> Topic:
    return _TOPICS[slug]
