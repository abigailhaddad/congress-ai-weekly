"""Stage 2: model writes one prose entry per topic with {{id}} markers; code swaps markers for the post's own links,
orders sections, and checks coverage and invented tokens. Usage: compose.py <week> <assign_json> """
import sys, json, re, collections
from common import *

SEC = {"A": "MEASURES ON THE FLOOR OR IN COMMITTEE", "B": "KEY CONGRESSIONAL ACTIONS", "C": "ALSO THIS WEEK"}
SYSTEM = """You write entries for a weekly newsletter on congressional transparency and ethics. Each entry covers ONE topic and merges all the items given for it into one short paragraph of plain prose (no bullets, no headings).

Format of each entry:
- Start with the topic phrase in bold exactly as given: **Topic phrase**
- Where the items concern a specific bill, name it in bold italics (***Stop Insider Trading Act***), then its number in parentheses (H.R. 11142), the sponsor if an item states one ("introduced by Rep. X"), and what the bill would do: describe it in the conditional ("would restrict ...") using only the item summaries.
- Put scheduled, forward-looking items first (a Rules Committee step or floor week), then things that already happened, then speeches and reports. Keep it compact: one to four sentences for most entries, more only if there are many distinct items.
- After every clause that relies on an item, put that item's marker exactly as {{id}} (e.g. {{11-23-15}}), directly after the clause, before the period. Use each given item's marker exactly once in the entry; never put a marker for an item not given for this topic. Several items can be cited in one sentence, each marker once.

Hard accuracy rules:
- Use ONLY facts in the item text: names, bill numbers, dates, vote counts, committees, actions. Do not add dates, schedules, sponsors, or purposes that the items do not state. If an item gives no sponsor or date, say nothing about it.
- Never say two different bill numbers are the same bill, even if titles are alike; refer to each by number.
- Describe a floor speech as a speech ("Rep. X spoke on the House floor on Nov 30 on ..."), never as the Congressional Record 'listing' it. Do not name the source (Congressional Record, CRS, GAO) as the actor except as the items do.
- Describe a floor speech as a speech ("Rep. X spoke on the House floor on Nov 30 on ..."), never as the Congressional Record 'listing' it. Do not name the source (Congressional Record, CRS, GAO) as the actor except as the items do.
- Links are attached by code: never mention 'the item', links, or 'also linked'. Say 'introduced by' only if an item says introduced; otherwise say 'sponsored by' for a sponsor named in the item.
- Do not use stronger words than the items: no "admonish", "sanction", "rebuke", "condemn". House Ethics releases are 'reports on allegations' or 'statements'; say exactly what the item says.
- Items of kind 'Coming up' are scheduled for a week or date; report them as scheduled, in the item's own words. Items that happened are in the past tense.
- GAO is a legislative-branch agency, not an executive agency; if you mention GAO, say 'GAO, a legislative-branch agency'.
- Keep the writing plain and neutral. No hype, no advice.
Reply with JSON only: {"entries": {"<topic phrase>": "<markdown paragraph>", ...}}"""

def main(week, assign_path, out_md, prose_path=None):
    items, intro = parse_post(week)
    byid = {x["id"]: x for x in items}
    a = json.load(open(assign_path))
    topics = collections.defaultdict(list)
    for x in items: topics[a[x["id"]]].append(x)
    order = list(TOPICS)
    if prose_path and Path(prose_path).exists():
        entries = json.load(open(prose_path))
    else:
        entries = {}
        prose_topics = [t for t in order if t in topics and t != "Other"]
        user = "\n\n".join(f"TOPIC: {t}\nITEMS:\n" + "\n".join(f"{x['id']} | newsletter section: {x['section']} | {x['head']}" + (f" || {x['summary']}" if x['summary'] else "") for x in topics[t]) for t in prose_topics)
        txt, u = call_api(SYSTEM, user, max_tokens=8000)
        entries = parse_json(txt)["entries"]
        json.dump(entries, open(OUT / f"prose_{week}.json", "w"), indent=1)
        print("prose call tokens", u)
    entries = {k.strip("* :"): v for k, v in entries.items()}
    problems = []
    def link_for(i, seen):
        x = byid[i]; new = [(t, u) for t, u in x["links"] if u not in seen]
        seen.update(u for _, u in new)
        return " (" + ", ".join(f"[{t}]({u})" for t, u in new) + ")" if new else ""
    used = collections.Counter(); sections = {"A": [], "B": [], "C": []}
    for t in order:
        if t not in topics: continue
        its = topics[t]; sec = min(item_kind(x) for x in its)
        if t == "Other":
            for x in its: sections[item_kind(x)].append("- " + x["raw"])
            continue
        if t not in entries: problems.append(f"no entry for {t}"); continue
        txt = entries[t].strip()
        txt = re.sub(r"^\*\*" + re.escape(t) + r"\*\*[:,]?\s*", "", txt)   # code owns the bold topic phrase
        txt = f"**{t}**: " + txt[0].upper() + txt[1:] if False else f"**{t}**: " + txt
        ids = re.findall(r"\{\{([^}]*)\}\}", txt)
        for i in ids:
            used[i] += 1
            if i not in {x["id"] for x in its}: problems.append(f"{t}: marker {i} not in topic")
        src = " ".join(x["head"] + " " + x["summary"] + " " + " ".join(l[0] for l in x["links"]) for x in its)
        # invented-token check: numbers, bill numbers, capitalized words not in the topic's source text
        plain = re.sub(r"\{\{[^}]*\}\}", "", txt).replace("*", "")
        plain = re.sub(r"\b(Also|One|Another|CRS|The|On|It|In|A|An|This|These|Two|Both)\b", "", plain)
        allsrc = " ".join(x["head"] + " " + x["summary"] for x in items) + " " + t
        for tok in set(re.findall(r"[A-Z][A-Za-z\-']+|\d[\d,\.–\-]*\d|\d", plain)):
            tok = tok.strip(".,")
            if tok not in src and tok.lower() not in allsrc.lower(): problems.append(f"{t}: token not in source: {tok}")
        seen = set()
        out = re.sub(r"\s*\{\{([^}]*)\}\}", lambda m: link_for(m.group(1), seen) if m.group(1) in byid else "", txt)
        sections[sec].append(out)
    for x in items:
        if used[x["id"]] < 1 and a[x["id"]] != "Other": problems.append(f"item {x['id']} used {used[x['id']]}x")
    md = []
    if intro and intro[0]: md.append("\n\n".join(intro))
    for s in "ABC":
        if sections[s]:
            md.append(f"## {SEC[s]}\n\n" + "\n\n".join(sections[s]))
    md.append("Written with Claude. [How this is made](https://data-stories.abigailhaddad.com/congress-transparency/#how) · [Code](https://github.com/abigailhaddad/congress-ai-weekly)")
    Path(out_md).write_text("\n\n".join(md) + "\n")
    print("\n".join(problems) or "no problems")

if __name__ == "__main__":
    main(*sys.argv[1:])
