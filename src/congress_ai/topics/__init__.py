"""Topics: one module per email, sharing the whole pipeline.

A topic has two files (the words all topics share are in config/text.yaml, read here as TEXT):
- topics/<name>.py: SLUG, GROUPS (the keyword screen), BROAD (exploration terms), GROUP_LABEL, RECALL_PHRASES;
- config/<slug>.yaml: the readable name, the Buttondown tag, schedule, model, effort, weekly cap, prompt and its wording, the closed
  label set (definitions and the regex each label's quote must match), label priority, the lead rules, the committees
  whose meetings always reach Claude, and any sources only this topic reads (`sources:`: GAO legal decisions, ethics
  committee releases).
Attributes are read as Topic.NAME, Topic.TAG, Topic.LABELS and so on, whichever file they come from.

run.py calls use(slug) once; everything else asks active() for the current topic.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import yaml
from pathlib import Path
from types import ModuleType

from . import ai, hiring, nuclear, permitting, transparency

# Every topic the code can run. Which ones the Wednesday scheduled run runs is set in .github/workflows/weekly.yml.
MODULES: dict[str, ModuleType] = {m.SLUG: m for m in (ai, hiring, permitting, nuclear, transparency)}
CONFIG_DIR = Path(__file__).resolve().parents[3] / "config"
REPO_URL = "https://github.com/abigailhaddad/congress-ai-weekly"   # the one place the repo URL is written
CONFIG_URL = REPO_URL + "/blob/main/config/{slug}.yaml"


def grouped_layout(g, labels: list | None = None) -> dict | None:
    """A topic's grouped_layout block (None when it has none): subjects (name -> what belongs there), code_subjects
    (item kind -> subject), the subject for what fits none, min_items (a shorter email keeps the standard layout) and file_by_label (set when the subjects are the labels: an item is filed under its own highest-priority label, no second Claude call). `subjects: labels` takes the topic's labels."""
    if not g:
        return None
    # `subjects: labels` uses the topic's own closed label set (its names and definitions) as the subjects
    subjects = {l["name"]: l["definition"] for l in labels or ()} if g["subjects"] == "labels" else dict(g["subjects"])
    bad = [k for k, v in (g.get("code_subjects") or {}).items() if v not in subjects]
    if bad or not subjects or str(g.get("other") or "") in subjects or not g.get("other"):
        raise SystemExit(f"grouped_layout: code_subjects must name listed subjects, `other` must be set and not a subject ({bad})")
    return {"subjects": subjects, "code_subjects": dict(g.get("code_subjects") or {}), "other": str(g["other"]),
            "min_items": int(g.get("min_items", 8)), "file_by_label": g["subjects"] == "labels"}


def load_config(slug: str) -> dict:
    """config/<slug>.yaml as the attribute names the code uses."""
    c = yaml.safe_load((CONFIG_DIR / f"{slug}.yaml").read_text(encoding="utf-8"))
    if c.get("slug") != slug:
        raise SystemExit(f"config/{slug}.yaml has slug {c.get('slug')!r}")
    return {"NAME": c["name"], "TAG": c["tag"], "FORMER_TAGS": tuple(c.get("former_tags") or ()),
            "SCHEDULE": c["schedule"], "MODEL": c["model"], "EFFORT": c["effort"],
            "CAP_USD": float(c["cap_usd_per_week"]), "BATCH": int(c["batch_size"]),
            "SCOPE": c["scope"], "KEEP_RULE": c["keep_rule"], "CENTRALITY_EXAMPLES": c["centrality_examples"].rstrip("\n"),
            "SUMMARY_FOCUS": c["summary_focus"], "QUOTE_RULE": c["quote_rule"], "FALSE_HITS": c["false_hits"],
            "LABELS": {l["name"]: (l["definition"], l["quote_must_match"]) for l in c["labels"]},
            "LABEL_PRIORITY": tuple(c["label_priority"]),
            "LEAD_LABELS": tuple(c["lead_labels"]) if c.get("lead_labels") is not None else None,
            "LEAD_SUBSTANTIAL_LABELS": tuple(c.get("lead_substantial_labels") or ()),
            "LEAD_FALLBACK": tuple(c.get("lead_fallback") or ()),
            "LIST_ONLY": ({"labels": tuple(c["list_only"]["labels"]),
                           "quote_re": re.compile(c["list_only"]["quote_matches"], re.I)} if c.get("list_only") else None),
            "PROMOTE_LABELS": tuple(c.get("promote_labels") or ()), "PROMPT": c["prompt"].rstrip("\n"),
            # Congress.gov committee system codes (hsha00) whose meetings skip the keyword screen (week.py)
            "LABEL_CHECK_TITLE": bool(c.get("label_check_title")),   # classify.py: a bill's title may back its labels
            "ALWAYS_SCREEN_COMMITTEES": frozenset(str(x["code"]).lower() for x in c.get("always_screen_committees") or ()),
            "SEVERAL_SPEAKERS_NOTE": c["several_speakers_note"],
            "GROUPED_LAYOUT": grouped_layout(c.get("grouped_layout"), c.get("labels")),   # run.apply_grouped: regroup the body by subject (grouped.py)
            "SOURCES": tuple(c.get("sources") or ())}     # extra sources for this topic only: gao (gao.py), ethics (ethics.py)
SITE = "https://data-stories.abigailhaddad.com/{slug}/"
LIST_URL = REPO_URL + "/blob/main/lists/{slug}/{week}.md"
# The words both emails share (section headings, the lead, the full list): config/text.yaml. The subject line: congress_common.subject.
TEXT = yaml.safe_load((CONFIG_DIR / "text.yaml").read_text(encoding="utf-8"))


@dataclass
class Topic:
    m: ModuleType
    cfg: dict = field(init=False)
    compiled: dict = field(init=False)
    broad_compiled: dict = field(init=False)
    label_re: dict = field(init=False)

    def __post_init__(self):
        self.cfg = load_config(self.m.SLUG)
        self.compiled = {g: [re.compile(p, re.I) for p in ps] for g, ps in self.m.GROUPS.items()}
        self.broad_compiled = {k: re.compile(v, re.I) for k, v in self.m.BROAD.items()}
        self.label_re = {k: re.compile(v[1], re.I) for k, v in self.cfg["LABELS"].items()}

    def __getattr__(self, name):          # NAME, TAG, LABELS, ... from the yaml; SLUG, GROUPS, BROAD from the module
        cfg = self.__dict__.get("cfg") or {}
        if name in cfg:
            return cfg[name]
        return getattr(self.m, name)

    @property
    def config_url(self) -> str:
        return CONFIG_URL.format(slug=self.SLUG)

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
