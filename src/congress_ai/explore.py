"""Exploration: looking outside the keyword screen, so the screen can grow when the vocabulary shifts.

Each week:
1. sample(): a seeded random sample of items the screen passed over: up to N_BROAD that hit one of the
   exploration terms (the topic's BROAD) and up to N_CONTROL that hit nothing at all (a control).
2. Claude classifies them exactly as it does screened items (run.py), inside the same weekly cost cap.
3. log_rows(): every explored item goes to exploration/<slug>/log.csv with the terms it matched and Claude's
   verdict and quote. In-scope quotes from all kept items go to exploration/<slug>/inscope.csv.
4. At most MAX_IN_EMAIL explored items judged in scope go in the email, marked as found outside the
   usual search (pick_for_email).
5. proposals(): when a term reaches MIN_HITS in-scope items and MIN_RATE of its explored items over
   the last WINDOW_WEEKS weeks, or a word or phrase recurs in in-scope quotes without being in any list,
   proposal_text() writes it up; the weekly workflow opens or updates a GitHub issue with it.
   Nothing here edits a topic's GROUPS: a person decides.

    python -m congress_ai.explore propose --topic congress-ai --out out/proposal.md
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

from . import patterns
from .topics import active

N_BROAD = 25
N_CONTROL = 8
MAX_IN_EMAIL = 2
WINDOW_WEEKS = 8
MIN_HITS = 3
MIN_RATE = 0.30
MIN_PHRASE_ITEMS = 3
MIN_PHRASE_WEEKS = 2

# Per topic: exploration/<slug>/log.csv, inscope.csv, declined.txt (one term or phrase per line: never propose)
def log_path() -> Path:
    return active().explore_dir / "log.csv"


def inscope_path() -> Path:
    return active().explore_dir / "inscope.csv"


def declined_path() -> Path:
    return active().explore_dir / "declined.txt"

LOG_FIELDS = ["week", "item_id", "kind", "pool", "broad_terms", "verdict", "topics", "quote", "title", "url", "emailed"]
INSCOPE_FIELDS = ["week", "item_id", "found_by", "topics", "quote"]


# ---------------------------------------------------------------- sampling

def sample(misses: dict, week: str, n_broad: int = N_BROAD, n_control: int = N_CONTROL) -> list[dict]:
    """Seeded by the week, so a rerun of the same week explores the same items."""
    pool = [x for k in ("bills", "meetings", "record") for x in misses.get(k, [])]
    for x in pool:
        x["broad_terms"] = patterns.broad_terms(x["source"])
    broad = sorted((x for x in pool if x["broad_terms"]), key=lambda x: x["id"])
    none = sorted((x for x in pool if not x["broad_terms"]), key=lambda x: x["id"])
    rng = random.Random(f"{active().SLUG}-explore:{week}")
    picked = rng.sample(broad, min(n_broad, len(broad)))
    control = rng.sample(none, min(n_control, len(none)))
    for x in picked:
        x["pool"] = "broad"
    for x in control:
        x["pool"] = "control"
    return picked + control


def eligible(explored: list[dict]) -> list[dict]:
    """Explored items that could go in the email: kept, a checked label, more than a passing mention."""
    return [x for x in explored if (x.get("verdict") or {}).get("status") == "kept" and x["verdict"]["topics"]
            and x["verdict"].get("centrality") in ("main subject", "substantial part")]


def pick_for_email(explored: list[dict], rank) -> list[dict]:
    """The explored items judged in scope that go in the email: at most MAX_IN_EMAIL, highest rank first. When more
    qualify, the email says how many were left out (render.cut_notes)."""
    kept = eligible(explored)
    kept.sort(key=lambda x: (-rank(x), -len(x["verdict"]["topics"]), x["id"]))
    return kept[:MAX_IN_EMAIL]


# ---------------------------------------------------------------- logs

def _read(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with p.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _write(p: Path, fields: list[str], rows: list[dict]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def log_rows(week: str, explored: list[dict]) -> list[dict]:
    return [{"week": week, "item_id": x["id"], "kind": x["kind"], "pool": x.get("pool", ""),
             "broad_terms": ";".join(x.get("broad_terms") or []), "verdict": x["verdict"]["status"],
             "topics": ";".join(x["verdict"]["topics"]), "quote": x["verdict"]["quote"] or "",
             "title": " ".join(str(x.get("title") or "").split())[:300], "url": x.get("url") or "",
             "emailed": "yes" if x.get("explored_in_email") else "no"} for x in explored]


def inscope_rows(week: str, items: list[dict]) -> list[dict]:
    return [{"week": week, "item_id": x["id"], "found_by": "explore" if x.get("pool") else "screen",
             "topics": ";".join(x["verdict"]["topics"]), "quote": x["verdict"]["quote"] or ""}
            for x in items if x["verdict"]["status"] == "kept"]


def append(p: Path, fields: list[str], week: str, rows: list[dict]) -> None:
    """Replace this week's rows (a rerun of a week overwrites, never duplicates), keep the rest."""
    old = [r for r in _read(p) if r["week"] != week]
    _write(p, fields, sorted(old + rows, key=lambda r: (r["week"], r["item_id"])))


# ---------------------------------------------------------------- proposals

def recent(rows: list[dict], weeks: int = WINDOW_WEEKS) -> list[dict]:
    ws = sorted({r["week"] for r in rows})[-weeks:]
    return [r for r in rows if r["week"] in ws]


def term_stats(rows: list[dict]) -> dict[str, dict]:
    """Per exploration term, over the given rows: items explored (Claude answered), in scope, rate, examples."""
    st: dict[str, dict] = defaultdict(lambda: {"explored": 0, "in_scope": 0, "examples": []})
    for r in rows:
        if r["verdict"] not in ("kept", "dropped"):
            continue
        for t in filter(None, r["broad_terms"].split(";")):
            s = st[t]
            s["explored"] += 1
            if r["verdict"] == "kept":
                s["in_scope"] += 1
                s["examples"].append(r)
    for s in st.values():
        s["rate"] = s["in_scope"] / s["explored"] if s["explored"] else 0.0
    return dict(st)


def promotable(stats: dict[str, dict], declined: set[str] = frozenset()) -> list[str]:
    return sorted((t for t, s in stats.items()
                   if s["in_scope"] >= MIN_HITS and s["rate"] >= MIN_RATE and t not in declined),
                  key=lambda t: (-stats[t]["rate"], -stats[t]["in_scope"], t))


STOP = set("""a an the and or of to in on for by with from at as is are was were be been being that this these those it its
which who whom whose such any all each other than then into under over not no nor shall may must will would can could
should section subsection paragraph title act acts united states federal secretary under including include includes
also more most there their them they such has have had his her him she he our we us you your mr ms mrs president
speaker madam bill amendment amendments congress""".split())


def phrases(text: str) -> set[str]:
    words = [w for w in re.findall(r"[a-z][a-z\-]+", text.lower())]
    out = {w for w in words if len(w) >= 5 and w not in STOP}
    out |= {f"{a} {b}" for a, b in zip(words, words[1:]) if a not in STOP and b not in STOP and len(a) > 2 and len(b) > 2}
    return out


def new_phrases(inscope: list[dict], declined: set[str] = frozenset(), top: int = 10) -> list[tuple[str, int, int]]:
    """Words and two-word phrases in in-scope quotes that no screen or exploration pattern matches,
    found in at least MIN_PHRASE_ITEMS items over at least MIN_PHRASE_WEEKS weeks: (phrase, items, weeks)."""
    items, weeks = Counter(), defaultdict(set)
    for r in inscope:
        for p in phrases(r["quote"]):
            items[p] += 1
            weeks[p].add(r["week"])
    out = []
    for p, n in items.items():
        if n < MIN_PHRASE_ITEMS or len(weeks[p]) < MIN_PHRASE_WEEKS or p in declined:
            continue
        if patterns.groups(p) or patterns.broad_terms(p):
            continue
        out.append((p, n, len(weeks[p])))
    out.sort(key=lambda x: (-x[1], -x[2], x[0]))
    return out[:top]


def proposal_text(stats: dict[str, dict], terms: list[str], new: list[tuple[str, int, int]]) -> str:
    """Markdown for the GitHub issue. Empty string when there is nothing to propose."""
    if not terms and not new:
        return ""
    out = [f"Proposed additions to the {active().NAME} keyword screen (`src/congress_ai/topics/{active().m.__name__.rsplit('.', 1)[-1]}.py`, `GROUPS`). "
           "Nothing has been changed; to accept one, add its pattern to a group. To stop a proposal recurring, "
           f"add the term to `{declined_path()}`.", ""]
    if terms:
        out += [f"## Exploration terms in scope at least {MIN_HITS} times and {MIN_RATE:.0%} of the time "
                f"(last {WINDOW_WEEKS} weeks of exploration)", ""]
        for t in terms:
            s = stats[t]
            out += [f"### `{t}`: {s['in_scope']} of {s['explored']} explored items in scope ({s['rate']:.0%})", "",
                    f"Pattern: `{active().BROAD.get(t, t)}`", ""]
            for r in s["examples"][:5]:
                out.append(f"- {r['week']}: [{r['title'][:120]}]({r['url']}) ({r['topics'].replace(';', '; ')}): "
                           f"“{r['quote'][:300]}”")
            out.append("")
    if new:
        out += [f"## Words and phrases recurring in in-scope quotes that no pattern matches", "",
                "| phrase | in-scope items | weeks |", "|---|---|---|"]
        out += [f"| {p} | {n} | {w} |" for p, n, w in new]
        out.append("")
    return "\n".join(out)


def declined() -> set[str]:
    p = declined_path()
    if not p.exists():
        return set()
    return {l.strip() for l in p.read_text().splitlines() if l.strip() and not l.startswith("#")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="congress_ai.explore")
    ap.add_argument("command", choices=["propose"])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--topic", default="congress-ai")
    a = ap.parse_args(argv)
    from . import topics
    topics.use(a.topic)
    dec = declined()
    stats = term_stats(recent(_read(log_path())))
    text = proposal_text(stats, promotable(stats, dec), new_phrases(recent(_read(inscope_path())), dec))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(text)
    print(f"proposal: {'none' if not text else a.out} (as of {dt.date.today()})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
