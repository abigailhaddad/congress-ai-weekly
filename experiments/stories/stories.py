"""Prototype: one short paragraph per subject, written only from the checked item summaries.

Reads a dry run's <week>.items.json, groups kept items by their first topic label, asks Claude for one paragraph per
group of 2+ items citing items as [[id]], and verifies in code: every marker is an item of that group, every item is
cited, and every content word and number in the paragraph appears in that group's own facts (the same loose word test
the grouped layout uses). Writes a side-by-side markdown file. Sends nothing.

usage: python experiments/stories/stories.py ITEMS_JSON OUT_MD [MODEL]   (run from the repo root; needs ANTHROPIC_API_KEY)
"""
import collections
import json
import re
import sys

sys.path.insert(0, "src")
from congress_ai import grouped as G  # noqa: E402

SYSTEM = """You write one short paragraph per subject for a weekly Congress newsletter, from the facts given for each item.
Rules:
- Use only the facts given. Keep their wording where you can. No new facts, names, numbers, dates, causes, predictions, judgments or adjectives.
- Say what happened, in the order it happened, and say what is still pending only if a fact says so.
- Cite every item at least once with its marker exactly as given, e.g. [[119-hr-11142]], right after the claim it supports. Do not write bill numbers or links yourself.
- Plain past or present tense, no hedging, no advice to the reader, no political reading. At most 90 words.
Reply with JSON only: {"paragraphs": {"<group number>": "<paragraph>", ...}}"""


MAX_ITEMS = 8
MIN_ITEMS = 3


def facts(x):
    v, k = x["verdict"], x["kind"]
    bits = [f"id {x['id']}", f"kind {k}", f"title: {x['title'][:200]}", f"summary: {v['summary']}"]
    if k == "bill":
        bits.append(f"sponsor: {x.get('sponsor')}; introduced {x.get('introduced')}")
        for a in x.get("week_actions", [])[:10]:
            bits.append(f"action {a['date']}: {a['text'][:220]}")
    elif k == "record":
        bits.append(f"{x.get('chamber')} floor, {x['date']}, {(x.get('speaker') or {}).get('label', '')}")
    elif k == "meeting":
        bits.append(f"{x.get('chamber')} committee meeting {x['date']}: {', '.join(x.get('committees') or [])}")
    elif k == "crs":
        bits.append(f"CRS report {x['label']}, {x['date']}")
    else:
        bits.append(f"{k} {x.get('date', '')}")
    return "\n  ".join(bits)


def source_of(xs):
    return " ".join(facts(x) for x in xs)


MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
MON = "(?:" + "|".join(m[:3] + r"(?:" + m[3:] + r")?\.?" if len(m) > 3 and m != "may" else m for m in MONTHS) + ")"
EXTRA_STOP = {"was", "were", "been", "has", "had", "have", "got", "also", "then", "while", "after", "before", "it", "its", "on", "further", "went", "held", "day", "took", "up", "spoke", "against", "ran", "met", "same", "dated", *MONTHS}
ABBREV = {"foia": "freedom of information", "fisa": "foreign intelligence surveillance", "fec": "federal election commission"}


def check(par, xs):
    ids = {x["id"] for x in xs}
    cited = re.findall(r"\[\[([^\]]+)\]\]", par)
    problems = [f"marker not in group: {c}" for c in cited if c not in ids]
    problems += [f"not cited: {i}" for i in sorted(ids - set(cited))]
    text = re.sub(r"\[\[[^\]]+\]\]", " ", par)
    src = source_of(xs)
    src_words = {G.strip_end(w) for w in re.findall(r"[A-Za-z][A-Za-z'’\-]*", src)}
    low = src.lower()
    # a date in the paragraph (December 3) must be a date in the group's facts (2026-12-03)
    dates = [(m, d) for m, d in re.findall(r"\b(" + MON + r")\s+(\d{1,2})\b", text, re.I)]
    badd = [f"date {m} {d}" for m, d in dates if f"-{[x[:3] for x in MONTHS].index(m.lower()[:3]) + 1:02d}-{int(d):02d}" not in src]
    text = re.sub(r"\b" + MON + r"\s+\d{1,2}\b", " ", text, flags=re.I)
    bad = badd + [w for w in re.findall(r"[A-Za-z][A-Za-z'’\-]*", text)
           if w.lower() not in G.STOP and w.lower() not in EXTRA_STOP and not G.matches(w, src_words)
           and not (w.lower() in ABBREV and ABBREV[w.lower()] in low)]
    nums = [n for n in re.findall(r"\d[\d,]*", text) if n.strip(",") not in src]
    if len(text.split()) > 100:
        problems.append("too long")
    return problems + [f"word not in facts: {w}" for w in bad] + [f"number not in facts: {n}" for n in nums]


def link(x):
    lab = x.get("label") or {"meeting": "committee meeting"}.get(x["kind"], x["kind"])
    if x["kind"] == "record":
        lab = f"Record, {x['date'][5:]}"
    return f"[{lab}]({x['url']})"


def main(items_path, out_path, model="claude-sonnet-5-5"):
    items = [i for i in json.load(open(items_path)) if i["verdict"]["status"] == "kept"]
    groups = collections.defaultdict(list)
    for x in sorted(items, key=lambda i: (i.get("date") or i.get("introduced") or "", i["id"])):
        if x["verdict"].get("centrality") in ("main subject", "substantial part"):      # passing mentions stay as lines
            groups[(x["verdict"].get("topics") or ["Other"])[0]].append(x)
    groups = {t: xs[:MAX_ITEMS] for t, xs in groups.items()}      # a longer group is a list, not a story
    multi = {t: xs for t, xs in groups.items() if len(xs) >= MIN_ITEMS}
    names = list(multi)
    user = "\n\n".join(f"Group {n}: {names[n]}\n" + "\n".join("- " + facts(x) for x in multi[names[n]])
                       for n in range(len(names)))
    import anthropic
    r = anthropic.Anthropic().messages.create(model=model, max_tokens=20000, system=SYSTEM,
                                              messages=[{"role": "user", "content": user}])
    txt = "".join(b.text for b in r.content if b.type == "text")
    if "{" not in txt:
        sys.exit(f"no JSON in reply (stop {r.stop_reason}, blocks {[b.type for b in r.content]}, out {r.usage.output_tokens}): {txt[:500]!r}")
    paras = json.JSONDecoder().raw_decode(txt[txt.index("{"):])[0]["paragraphs"]
    open(out_path + ".raw.json", "w").write(json.dumps({"groups": names, "paragraphs": paras}, indent=1))
    retries = 0
    for n, t in enumerate(names):                  # one retry per failing story, told what failed
        probs = check(paras.get(str(n), ""), multi[t])
        if probs:
            retries += 1
            r2 = anthropic.Anthropic().messages.create(model=model, max_tokens=4000, system=SYSTEM, messages=[
                {"role": "user", "content": f"Group 0: {t}\n" + "\n".join("- " + facts(x) for x in multi[t])
                 + f"\n\nYour earlier paragraph failed these checks: {'; '.join(probs)}. Rewrite it using only words from the facts, "
                   f"citing every item once. Write dates like Dec. 2, never 2026-12-02. Fix only the failing words; keep the rest of the earlier paragraph as written. Earlier paragraph: {paras.get(str(n), '')}"}])
            t2 = "".join(b.text for b in r2.content if b.type == "text")
            try:
                paras[str(n)] = json.JSONDecoder().raw_decode(t2[t2.index("{"):])[0]["paragraphs"]["0"]
            except (ValueError, KeyError):
                pass
    out = [f"# Stories prototype ({items_path.split('/')[-1]}), model {model}; "
           f"{r.usage.input_tokens} in, {r.usage.output_tokens} out tokens (first call); {retries} retried\n"]
    ok = bad = 0
    for n, t in enumerate(names):
        xs, par = multi[t], paras.get(str(n), "")
        probs = check(par, xs) if par else ["no paragraph"]
        ok, bad = ok + (not probs), bad + bool(probs)
        by = {x["id"]: x for x in xs}
        shown = re.sub(r"\[\[([^\]]+)\]\]", lambda m: f"({link(by[m[1]])})" if m[1] in by else m[0], par)
        out += [f"\n## {t} ({len(xs)} items): {'PASSES' if not probs else 'FAILS: ' + '; '.join(probs)}\n",
                "**Story:** " + shown + "\n", "**Today's email lines for the same items:**\n"]
        out += [f"- {link(x)} {x['title'][:70]}: {x['verdict']['summary']}" for x in xs]
    singles = [x for x in items if x not in [y for xs in multi.values() for y in xs]]
    out.append(f"\n---\n{ok} stories pass, {bad} fail; {len(singles)} kept items are not in a story and stay as lines.")
    open(out_path, "w").write("\n".join(out))
    email_md = items_path.replace(".items.json", ".md")
    try:
        base = open(email_md).read()
        block = ["## This week, by subject\n"]
        for n, t in enumerate(names):
            by = {x["id"]: x for x in multi[t]}
            par = paras.get(str(n), "")
            if check(par, multi[t]):
                continue                       # a story that fails its check is not shown
            block += [f"**{t}.** " + re.sub(r"\[\[([^\]]+)\]\]", lambda m: f"({link(by[m[1]])})" if m[1] in by else "", par) + "\n"]
        marker = "\n## Bills that moved"
        i = base.find(marker)
        open(out_path.replace(".md", ".email.md"), "w").write(base[:i] + "\n" + "\n".join(block) + base[i:] if i > 0 else "\n".join(block) + base)
    except FileNotFoundError:
        pass
    print(out[-1])


if __name__ == "__main__":
    main(*sys.argv[1:4])
