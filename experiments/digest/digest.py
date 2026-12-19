"""Experimental ranked digest: a ranked list of up to 15 numbered items, each with a headline, a short paragraph and a
"Why it matters" line, plus an "At a glance" block. Sends nothing; writes a local .md and .html.

Everything is written only from the checked item facts and verified in code (same loose word/number test as
experiments/stories): every [[id]] marker is a real kept item, and every content word, number and date in the text
appears in the facts of the items that text cites. A piece that still fails after one retry is dropped, and the
output says how many were dropped. "Why it matters" is limited to what the facts support (stage, vote, what is
pending); it cannot add background the facts do not contain.

usage: python experiments/digest/digest.py ITEMS_JSON OUT_STEM [MODEL]  (up to 15 ranked entries, 6 in "At a glance")   (repo root; needs ANTHROPIC_API_KEY)
"""
import html
import json
import re
import sys

sys.path.insert(0, "src")
sys.path.insert(0, "experiments/stories")
import stories as S  # noqa: E402

SYSTEM = """You write a ranked weekly digest on Congress, institutions, ethics, transparency and capacity, from the facts given for each item.
Background notes (hand-written, true, cite as [[ctx:key]]):
{ctx}

Choose the {n} most important developments (fewer if fewer matter) and rank them, most important first. Importance means, in this order: (1) legislative-branch appropriations and Congress's power of the purse (impoundment, rescissions, apportionment, withheld or redirected funds, spending directions and reporting mandates); (2) oversight and information access (subpoenas, testimony, access to records, enforcement); (3) ethics findings about members; (4) floor passage or enactment of bills about Congress itself or its oversight, and changes to how Congress is run, staffed or overseen; (5) committee work and reports; bill introductions last. Within a tier, put floor action and enactment above committee steps, and newer above older. Several items about one development belong in one entry. Leave out routine items.
For each entry give:
- "headline": a plain sentence, at most 14 words, saying what happened.
- "body": 2 to 4 sentences, at most 90 words: what happened, in order, and what is still pending only if a fact says so.
- "why": a single sentence, at most 35 words, ONLY when a background note gives the concrete next step for this development (e.g. the other chamber must act, the House must adopt the rule, the President has days to sign or veto). Say what that next step is for this entry, cite the note, e.g. [[ctx:second_chamber]], and do not restate the body. Use second_chamber only for H.R. bills the House passed, amended_return only for S. bills the House amended, sent_to_president only when the facts say the bill was sent or presented to the President. Otherwise set "why" to an empty string. Never explain what a procedure or committee is. It is shown under "Why it matters".
Then give "glance": one short sentence (at most 25 words) per entry for the top {g} entries, in the same order, for an "At a glance" list.
Rules:
- Use only the facts given. Keep their wording where you can. No new facts, names, numbers, dates, causes, predictions, judgments or adjectives. No background knowledge.
- Every entry's headline-body-why text, taken together, must cite every item it uses with the marker exactly as given, e.g. [[119-hr-11142]], right after the claim. Put markers in body and why; none in headline or glance. Do not write bill numbers or links yourself.
- Write dates like Dec. 2. Plain past or present tense, no hedging, no advice to the reader, no political reading.
Reply with JSON only: {{"entries": [{{"headline": "...", "body": "...", "why": "...", "glance": "..."}}, ...]}}"""


ALL = {}      # every item by id, kept or dropped, set in main: lets a why line be checked against actions the model was not shown
CTX = json.load(open("experiments/digest/context.json"))
NEXT_STEP = {"second_chamber", "amended_return", "house_rule", "sent_to_president"}      # the only notes a why line may rest on


def ctx_item(key):
    return {"id": "ctx:" + key, "kind": "ctx", "title": "", "verdict": {"summary": CTX[key]}}


def pool(items):
    out = []
    for x in items:
        if x["verdict"]["status"] != "kept":
            continue
        if x["verdict"].get("centrality") == "passing mention":
            continue
        out.append(x)
    return sorted(out, key=lambda i: (i.get("date") or i.get("introduced") or "", i["id"]))


def cited(text):
    return re.findall(r"\[\[([^\]]+)\]\]", text)


def verify(e, by):
    """problems for one entry; checks against the facts of exactly the items its body and why cite"""
    ids = cited(e.get("body", "") + " " + e.get("why", ""))
    by = dict(by, **{"ctx:" + k: ctx_item(k) for k in CTX})
    probs = [f"marker not an item: {i}" for i in ids if i not in by]
    xs = [by[i] for i in dict.fromkeys(ids) if i in by]
    if not [i for i in ids if not i.startswith("ctx:")]:
        probs.append("no real item cited")
    if not xs:
        return probs + ["no items cited"]
    e = dict(e, why=re.sub(r"^\s*why it matters:\s*", "", e.get("why", ""), flags=re.I))
    for field in ("headline", "body", "why", "glance"):
        t = e.get(field, "")
        if not t and field == "why":
            continue
        if not t:
            probs.append(f"empty {field}")
            continue
        fake = t if field in ("body", "why") else t + " " + " ".join(f"[[{x['id']}]]" for x in xs)
        p = S.check(fake, xs)
        # body and why are checked together for citation coverage, so ignore "not cited" per field
        probs += [f"{field}: {q}" for q in p if not q.startswith("not cited")]
    if len(e.get("body", "").split()) > 100:
        probs.append("body too long")
    if e.get("why", "").strip() and not NEXT_STEP & {i[4:] for i in cited(e["why"]) if i.startswith("ctx:")}:
        probs.append("why must rest on a next-step note (" + ", ".join(sorted(NEXT_STEP)) + ") or be empty")
    wk = {i[4:] for i in cited(e["why"]) if i.startswith("ctx:")} if e.get("why", "").strip() else set()
    bills = [i for i in ids if i.startswith("119-")]
    if "second_chamber" in wk and (not bills or any(not i.startswith("119-hr-") for i in bills)):
        probs.append("second_chamber applies only when every cited bill is an H.R.")
    if "amended_return" in wk and (not bills or any(not i.startswith("119-s-") for i in bills)):
        probs.append("amended_return applies only when every cited bill is an S. bill")
    if "sent_to_president" in wk and not any("sent to the president" in S.source_of([by[i]]).lower() or "presented to president" in S.source_of([by[i]]).lower() for i in bills if i in by):
        probs.append("sent_to_president needs a cited action saying it was sent or presented to the President")
    if "house_rule" in wk:
        for n_ in re.findall(r"H\.\s?Res\.\s?(\d+)", e["why"] + " " + e.get("body", "")):
            for x in ALL.get(f"119-hres-{n_}", []):
                if any("agreeing to the resolution agreed to" in a["text"].lower() for a in x.get("week_actions", [])):
                    probs.append(f"H. Res. {n_} was already adopted; the rule is not pending")
    if len(e.get("why", "").split()) > 40:
        probs.append("why too long")
    return probs


def link_of(x):
    return S.link(x)


def render_md(entries, by, glance_n, meta):
    def cites(t):
        return re.sub(r"\s*\[\[([^\]]+)\]\]", lambda m: f" ({link_of(by[m[1]])})" if m[1] in by else "", t)
    out = [f"# Congress Digest (experimental), week of {meta['week_start']} to {meta['week_end']}\n",
           "Congressional institutions, ethics, transparency and capacity, ranked by importance: appropriations and the power of the purse first.\n",
           "## At a glance\n"]
    out += [f"- {e['glance']}" for e in entries[:glance_n]]
    out.append("")
    out.append(meta["coverage"] + "\n")
    for n, e in enumerate(entries, 1):
        out += [f"## {n}. {e['headline']}\n", cites(e["body"]) + "\n", ("*Why it matters:* " + cites(re.sub(r"^\s*why it matters:\s*", "", e["why"], flags=re.I)) + "\n") if e["why"].strip() else ""]
    out.append("---\n" + meta["footer"])
    return "\n".join(out)


def md_to_html(md):
    body = []
    for line in md.split("\n"):
        line = html.escape(line)
        line = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', line)
        line = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", line)
        if line.startswith("# "):
            body.append(f"<h1>{line[2:]}</h1>")
        elif line.startswith("## "):
            body.append(f"<h2>{line[3:]}</h2>")
        elif line.startswith("- "):
            body.append(f"<li>{line[2:]}</li>")
        elif line == "---":
            body.append("<hr>")
        elif line.strip():
            body.append(f"<p>{line}</p>")
    h = "\n".join(body)
    h = re.sub(r"(<li>.*?</li>\n?)+", lambda m: f"<ul>{m[0]}</ul>", h, flags=re.S)
    return ("<!doctype html><meta charset=utf-8><title>Congress Digest (experimental)</title>"
            "<body style='font:16px/1.5 Georgia,serif;max-width:720px;margin:2em auto;padding:0 1em;color:#222'>" + h)


def main(items_path, out_stem, model="claude-sonnet-5-5", n=15, g=6):
    meta_path = items_path.replace(".items.json", ".json")
    m = json.load(open(meta_path))
    raw = json.load(open(items_path))
    for x in raw:
        ALL.setdefault(x["id"], []).append(x)
    items = pool(raw)
    by = {x["id"]: x for x in items}
    user = "\n\n".join("- " + S.facts(x) + f"\n  centrality: {x['verdict'].get('centrality')}" for x in items)
    import anthropic
    cl = anthropic.Anthropic()
    system = SYSTEM.format(n=n, g=g, ctx="\n".join(f"- [[ctx:{k}]] {v}" for k, v in CTX.items()))
    r = cl.messages.create(model=model, max_tokens=20000, system=system, messages=[{"role": "user", "content": user}])
    txt = "".join(b.text for b in r.content if b.type == "text")
    entries = json.JSONDecoder().raw_decode(txt[txt.index("{"):])[0]["entries"]
    open(out_stem + ".raw.json", "w").write(json.dumps(entries, indent=1))
    kept, dropped, retried = [], [], 0
    for e in entries:
        probs = verify(e, by)
        for _attempt in range(2 if probs else 0):      # up to two rewrites, each told what failed
            if not probs:
                break
            retried += 1
            ids = list(dict.fromkeys(cited(e.get("body", "") + " " + e.get("why", ""))))
            xs = [by[i] for i in ids if i in by] + [ctx_item(i[4:]) for i in ids if i.startswith("ctx:") and i[4:] in CTX]
            r2 = cl.messages.create(model=model, max_tokens=4000, system=system, messages=[{"role": "user", "content":
                "Facts:\n" + "\n".join("- " + S.facts(x) for x in xs) + f"\n\nYour earlier entry failed these checks: {'; '.join(probs)}. "
                "Rewrite the entry using only words from the facts, citing every item you use. Fix only what failed; keep the rest as written. "
                'Reply with JSON only: {"entries": [{"headline": "...", "body": "...", "why": "...", "glance": "..."}]}\n\nEarlier entry: '
                + json.dumps(e)}])
            t2 = "".join(b.text for b in r2.content if b.type == "text")
            try:
                e = json.JSONDecoder().raw_decode(t2[t2.index("{"):])[0]["entries"][0]
                probs = verify(e, by)
            except (ValueError, KeyError, IndexError):
                pass
        (dropped if probs else kept).append((e, probs))
    entries_ok = [e for e, _ in kept]
    down = m.get("llm_check", {}).get("sources_down") or m.get("fetch_errors") or []
    meta = {
        "week_start": m["week_start"], "week_end": m["week_end"],
        "coverage": (f"*Coverage:* built from Congress.gov bills and actions, the Congressional Record, committee meetings, CRS, "
                     f"House and Senate ethics releases and AOC/CDTF pages for {m['week_start']} to {m['week_end']}; "
                     f"{len(items)} items kept after screening, {len(entries_ok)} entries shown."),
        "footer": ("Experimental. Procedural background in the Why it matters lines comes from a short hand-written glossary (experiments/digest/context.json), not from the items. In code, every item link is a real item and every content word, number and date is found in the cited items' facts (a word-level check, not a check of meaning); "
                   f"{len(dropped)} drafted entries failed the check and were left out."),
    }
    md = render_md(entries_ok, by, min(g, len(entries_ok)), meta)
    open(out_stem + ".md", "w").write(md)
    open(out_stem + ".html", "w").write(md_to_html(md))
    # private note for the operator, not part of the digest
    note = [f"entries drafted {len(entries)}, shown {len(entries_ok)}, retried {retried}, dropped {len(dropped)}"]
    note += [f"DROPPED '{e.get('headline', '')}': {'; '.join(p)}" for e, p in dropped]
    note += [f"SOURCE DOWN: {d}" for d in down]
    open(out_stem + ".private.txt", "w").write("\n".join(note))
    print("\n".join(note))
    print(f"tokens in {r.usage.input_tokens}, out {r.usage.output_tokens}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
