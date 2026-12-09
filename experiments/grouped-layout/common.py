"""Shared: parse posts into items, closed topic list, section rules, API call with token accounting."""
import json, os, re, sys, itertools, collections
from pathlib import Path

POSTS = Path.home() / "Documents/repos/congress-ai-weekly/posts/congress-transparency"
OUT = Path(__file__).parent / "out"
MODEL = "claude-sonnet-5-5"
# Assumed price per million tokens (USD): Sonnet-class list price. Real price of this model id not verified.
PRICE_IN, PRICE_OUT = 3.0, 15.0

LINK = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")

def parse_post(week):
    body = (POSTS / f"{week}.md").read_text().split("---", 2)[2]
    items, section, intro = [], "", []
    for block in re.split(r"\n(?=## |- )", body):
        if block.startswith("## "):
            section = block.split("\n")[0][3:].strip()
            rest = block.split("\n", 1)[1].strip() if "\n" in block else ""
            if section == "Top item" and rest:
                items.append(mk(week, len(items), section, rest))
            continue
        if not section:
            intro.append(block.strip()); continue
        if section and block.startswith("- "):
            # an item is the bullet plus its indented continuation lines; stop at the first blank line (drops footer text)
            keep = []
            for ln in block.split("\n"):
                if not ln.strip(): break
                keep.append(ln)
            items.append(mk(week, len(items), section, "\n".join(keep)[2:]))
    return items, intro

def mk(week, n, section, raw):
    lines = [l.strip() for l in raw.split("\n")]
    return {"id": f"{week[5:]}-{n+1:02d}", "section": section, "raw": raw.strip(),
            "head": LINK.sub(r"\1", lines[0]), "summary": " ".join(lines[1:]),
            "links": [(t, u) for l in lines for t, u in LINK.findall(l)]}

def item_text(x):
    return f"{x['id']} | [{x['section']}] {x['head']}" + (f" || {x['summary']}" if x["summary"] else "")

# Code (not model) decides which section an item belongs to, from the post section it sat under.
KIND = {"Coming up": "A", "Top item": None, "Bills that moved": "B", "Hearings and markups": "B",
        "Ethics committees": "B", "Since Congress returned (Nov 30 and Dec 1)": "B",
        "New bills": "C", "On the floor": "C", "CRS reports": "C", "GAO legal decisions": "C"}
def item_kind(x):
    k = KIND[x["section"]]
    if k: return k
    h = x["head"]  # Top item: classify by its own text
    return "B" if re.search(r"held a|hearing|markup|Passed|Reported", h) else "C"

TOPICS = {  # phrase -> definition (shown to model in condition B)
 "Stock Trading Restriction Legislation": "Bills, speeches and CRS reports about banning or restricting stock trading by Members of Congress (e.g. the Stop Insider Trading Act).",
 "Whistleblower Protection Legislation": "Bills, speeches, floor action on protecting whistleblowers/contractors from retaliation. Nominations of officials with 'whistleblower' in the office title belong under Watchdog Nominations instead.",
 "Watchdog and Oversight Nominations": "Hearings, markups and floor steps on nominations to inspector general posts, Comptroller General, Office of Government Ethics, Federal Election Commission.",
 "Inspectors General Funding and Independence": "Bills about funding or access for inspectors general (not nominations).",
 "Ethics Committee Actions": "House or Senate Ethics Committee releases, reports, rule changes, statements.",
 "Open Government and Public Information": "Bills about databases, FOIA, publishing federal spending/settlement information, banning secret agreements, federal records and advisory-committee transparency, and floor speeches on them.",
 "Epstein Files Transparency": "The Epstein Files Transparency Act and related speeches or votes.",
 "Campaign Finance and the FEC": "Campaign finance disclosure bills and CRS reports on the Federal Election Commission itself (not FEC nominations).",
 "Intelligence and Classification": "Intelligence authorization, declassification of documents, classified information.",
 "Congressional Budget Office and Budget Scoring": "Bills about CBO scoring and budget-process rules.",
 "Congressional Operations and Procedure": "House/Senate procedure and administration: batches of nominations, regular order, appropriations process, House administration CRS products, general Senate floor discussion of institutional change.",
 "Oversight Powers and Executive Power": "Congress's investigative and subpoena powers, Speech or Debate, court cases on executive power and civil service protections.",
 "Conflicts of Interest, Lobbying and Foreign Agents": "Conflict-of-interest and ethics rules for officials and detailees, foreign-agent lobbying, special government employees' outside income.",
 "GAO Legal Decisions": "GAO legal decisions (GAO is a legislative-branch agency).",
 "Other": "Use only if nothing above fits; do not force an item into a topic."}
CODE_ASSIGN = {"Ethics committees": "Ethics Committee Actions", "GAO legal decisions": "GAO Legal Decisions"}

def call_api(system, user, max_tokens=6000, temperature=None):
    import anthropic
    kw = dict(model=MODEL, max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": user}])
    if temperature is not None: kw["temperature"] = temperature
    r = anthropic.Anthropic().messages.create(**kw)
    u = (r.usage.input_tokens, r.usage.output_tokens)
    with open(OUT / "usage.log", "a") as f: f.write(json.dumps({"in": u[0], "out": u[1]}) + "\n")
    return "".join(b.text for b in r.content if b.type == "text"), u

def total_cost():
    p = OUT / "usage.log"
    if not p.exists(): return 0, 0, 0.0
    i = o = 0
    for l in p.read_text().splitlines():
        d = json.loads(l); i += d["in"]; o += d["out"]
    return i, o, (i * PRICE_IN + o * PRICE_OUT) / 1e6

def parse_json(txt):
    m = re.search(r"\{.*\}", txt, re.S)
    return json.loads(m.group(0))
