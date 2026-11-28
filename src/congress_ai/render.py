"""The email, in Markdown. Code writes every fact: bill numbers, titles, sponsors, dates, actions,
committees, speakers and links. Claude's part is limited to which items appear, their topic labels,
and the quotes, each of which classify.quote_ok has already found word for word in the source.

Readability rules (from Abigail's review of the first test copies):
- link text is only a short identifier ("S. 3741", "Senate hearing", "Congressional Record"), never a title;
- titles are plain text, at most TITLE_MAX characters, cut at a word;
- long hearing and markup titles are replaced by the in-scope bills or nominees they list (meeting_desc);
- Congress.gov action text is translated into plain English (plain_action); unknown actions keep the raw text;
- a quote that only restates the title or purpose line, or is an all-caps heading, is not shown;
- labels go after the quote, in parentheses; "..., other" labels are not shown;
- procedural Record sections (bill lists, amendment text, communications) never appear in the email.
"""
from __future__ import annotations

import datetime as dt
import html
import re
from urllib.parse import quote as urlquote

from zoneinfo import ZoneInfo

from . import classify, committees
from .topics import active

_EASTERN = ZoneInfo("America/New_York")

CHAMBER = {"HOUSE": "House", "SENATE": "Senate", "EXTENSIONS": "Extensions of Remarks"}
TITLE_MAX = 90


def esc(s) -> str:
    s = html.escape(" ".join(str(s if s is not None else "").split()), quote=False)
    for ch in "\\*_[]`":
        s = s.replace(ch, "\\" + ch)
    return s


def url(u: str) -> str:
    return urlquote(str(u), safe=":/?#=&%@+,;~.-_!$")


def link(text: str, u: str) -> str:
    return f"[{esc(text)}]({url(u)})"


def short_date(d, year: int | None = None) -> str:
    try:
        x = dt.date.fromisoformat(str(d)[:10])
    except ValueError:
        return str(d)
    return f"{x:%b} {x.day}" + (f", {x.year}" if year and x.year != year else "")


def week_label(start: dt.date) -> str:
    end = start + dt.timedelta(days=6)
    return (f"{start:%b} {start.day}–{end.day}" if start.month == end.month
            else f"{start:%b} {start.day} – {end:%b} {end.day}")


def truncate(s: str, n: int = TITLE_MAX) -> str:
    s = " ".join(str(s or "").split())
    if len(s) <= n:
        return s
    cut = s[:n - 1].rsplit(" ", 1)[0].rstrip(",;:—-")
    return cut + "…"


# upper-case form -> how to write it
OFFICIAL_TITLE = re.compile(r"(?i)^(?:to |a bill |an act |a resolution |a joint resolution |a concurrent resolution |"
                            r"making |providing |expressing |recognizing |supporting |designating |authorizing |"
                            r"directing |requesting |condemning |calling )")


def short_title(b: dict) -> str:
    """The bill's short title, cut at TITLE_MAX; empty when it only has an official 'A bill to ...' title,
    which would just repeat the description (Abigail)."""
    t = " ".join(str(b.get("title") or "").split())
    return "" if OFFICIAL_TITLE.match(t) else truncate(t)


ACRONYMS = {a.upper(): a for a in ("AI", "U.S.", "USA", "CISA", "NIST", "DHS", "VA", "FBI", "DOD", "DOE", "NASA", "NDAA",
                                    "OPM", "SES", "DOGE", "IT", "FEMA", "PRC", "CCP", "NDAs", "TSA", "IRS", "GAO", "OMB",
                                    "FCC", "FTC", "NSA", "CIA", "MSPB", "FY", "H.R.", "II", "III", "IV", "USPS", "HHS",
                                    "DOJ", "EPA", "ATF", "ICE", "CBP", "NIH", "CDC", "FDA", "TikTok", "DeepSeek")}
NAME_LEAD = re.compile(r"^(NOMINATION OF|HONORING|RECOGNIZING|TRIBUTE TO|REMEMBERING|CELEBRATING|IN MEMORY OF)\s+(.*)$")


def nice_case(title: str) -> str:
    """GPO's all-caps (or Title Case) Record headings in sentence case, keeping acronyms. After
    'Nomination of', 'Honoring' and similar, the rest is a name and keeps capitals."""
    t = " ".join(str(title or "").replace("--", " — ").split())
    if not t:
        return t
    letters = [c for c in t if c.isalpha()]
    upper = sum(c.isupper() for c in letters) / max(1, len(letters))
    words = t.split(" ")
    stripped = [w.strip("\"'(),.:;!?“”—") for w in words]
    stripped = [w for w in stripped if w[:1].isalpha()]
    title_case = sum(w[:1].isupper() for w in stripped) >= 0.8 * max(1, len(stripped))
    if upper < 0.8 and not title_case:
        return t

    def word(w: str, first: bool) -> str:
        core = w.strip("\"'(),.:;!?“”—")
        if core.upper() in ACRONYMS:
            return w.replace(core, ACRONYMS[core.upper()])
        if any(c.islower() for c in core) and any(c.isupper() for c in core[1:]):
            return w                                    # mixed case such as LoSAPIO: leave alone
        lw = w.lower()
        return lw[:1].upper() + lw[1:] if first else lw

    m = NAME_LEAD.match(t.upper()) if upper >= 0.8 else None
    if m:
        head = m.group(1).capitalize()
        rest = t[len(m.group(1)):].strip()
        return head + " " + " ".join(w if any(c.islower() for c in w) else w.capitalize() for w in rest.split(" "))
    return " ".join(word(w, i == 0) for i, w in enumerate(words))


# ---------------------------------------------------------------- quotes and labels

HEADING = re.compile(r"^[^a-z]*$")
VERB = re.compile(r"\b(?:shall|may|must|will|would|should|is|are|was|were|be|been|has|have|had|can|could|do|does|did|"
                  r"requires?|prohibits?|provides?|establish(?:es)?|directs?|makes?|means|includes?|need|needs)\b", re.I)


def is_heading(q: str) -> bool:
    """A section heading rather than a sentence: all caps, or short with no verb
    ("Department of Veterans Affairs reduction in force notice requirement.")."""
    if HEADING.match(q) or sum(c.isupper() for c in q if c.isalpha()) > 0.8 * max(1, sum(c.isalpha() for c in q)):
        return True
    return len(q.split()) <= 12 and not VERB.search(q)


def quote_shown(item: dict) -> str | None:
    """The quote to print, or None when it adds nothing: an all-caps heading, or a restatement of the
    item's title or purpose line ("To require ...", "A bill to ...", "..., and for other purposes")."""
    q = item["verdict"].get("quote")
    if not q:
        return None
    nq = classify.norm(q).strip(" .;:").lower()
    if is_heading(q):
        return None
    title = classify.norm(item.get("title") or "").strip(" .;:").lower()
    if title and (nq in title or (title in nq and len(nq) <= len(title) + 25)):
        return None
    if re.match(r"^(?:To|A bill to|An Act to|A resolution|A joint resolution|A concurrent resolution)\b", classify.norm(q)):
        return None                                     # the purpose line, which restates the official title
    if nq.endswith("and for other purposes"):
        return None
    summ = item["verdict"].get("summary")
    if summ:                                            # drop a quote that adds nothing beyond the description
        stem = lambda t: {w[:5] for w in re.findall(r"[a-z]+", t.lower()) if len(w) > 3}  # noqa: E731
        qs, ss = stem(q), stem(summ)
        if qs and len(qs & ss) / len(qs) > 0.6:
            return None
    return q


def labels_shown(item: dict) -> list[str]:
    return [l for l in item["verdict"]["topics"] if not l.endswith(", other")]


def why(item: dict) -> str:
    """Nothing extra in the email: no quotes (redundant next to the description) and no topic labels (only some
    items had them). Labels still drive ranking, the lead and the quote check; the full list shows both."""
    return ""


# ---------------------------------------------------------------- actions

ACTION_LINES = 2      # a bill shows at most this many of its week's actions, most significant first
CENT = {"main subject": 2, "substantial part": 1, "passing mention": 0}

# (rank, pattern) for one action's text; the highest-ranked action is the bill's action of the week
ACTION_RANKS = [
    (100, re.compile(r"Became Public Law", re.I)),
    (95, re.compile(r"Signed by President", re.I)),
    (92, re.compile(r"Presented to President|Cleared for White House", re.I)),
    (90, re.compile(r"^(?:Passed|On passage Passed)|Passed (?:the )?(?:House|Senate)|Passed/agreed to in|"
                    r"Resolution agreed to in|On motion to suspend the rules and pass the bill.*Agreed to", re.I)),
    (72, re.compile(r"Reported (?:by|with|without|to|\(Amended\))|Ordered to be Reported|ordered to be reported", re.I)),
    (68, re.compile(r"Mark-?up Session Held", re.I)),
    (58, re.compile(r"^Cloture .*invoked|^Motion to proceed .*agreed to", re.I)),
    (50, re.compile(r"Considered by Senate|Considered under suspension|DEBATE|Motion to proceed", re.I)),
    (40, re.compile(r"Placed on (?:the )?(?:Union|House|Senate Legislative) Calendar", re.I)),
    (20, re.compile(r"Received in the|Referred to|Introduced in", re.I)),
]
# actions never shown: bookkeeping that follows a real action
SILENT = re.compile(r"^(?:Message on (?:Senate|House) action sent|Held at the desk|Motion to reconsider laid on the table|"
                    r"Motion by Senator .* fell|Motion to (?:table|commit) .*(?:fell|withdrawn)|"
                    r"Subcommittee on .* Discharged|Mr\.|Ms\.|Mrs\.|DEBATE -|Considered under suspension|Committee Consideration "
                    r"and Mark-up Session Held|Measure laid before Senate)", re.I)


def action_rank(text: str) -> int:
    return next((r for r, p in ACTION_RANKS if p.search(text or "")), 10)


def _committee(a: dict, chamber_hint: str | None = None) -> str | None:
    name = a.get("committee")
    if not name:
        m = re.search(r"Committee on ([^.]+)", a.get("text") or "")
        name = m.group(1).strip() if m else None
    if not name:
        return None
    name = re.sub(r"\s+Committee$", "", name).strip()
    code = (a.get("committee_code") or "")[:1]
    ch = {"h": "House", "s": "Senate"}.get(code) or chamber_hint
    return f"{ch} {name}" if ch and not name.startswith(ch) else name


def _votes(t: str) -> str | None:
    m = re.search(r"(\d+)\s*-\s*(\d+)", t)
    return f"{m.group(1)}–{m.group(2)}" if m else None


def plain_action(a: dict) -> str | None:
    """Congress.gov action text in plain English; None for bookkeeping that should not be shown.
    Unknown actions keep their text, minus Record cites, vote numbers and calendar numbers."""
    t = " ".join(str(a.get("text") or "").split())
    t = re.sub(r"^Passed/agreed to in (House|Senate): ", "", t)
    if SILENT.search(t):
        return None
    sen_ch = "Senate" if re.search(r"\bSenat|^Committee on ", t) else None   # Senate committee actions start "Committee on"
    v = _votes(t)
    if re.match(r"Became Public Law No: ([\d-]+)", t):
        return f"Became Public Law {re.match(r'Became Public Law No: ([\d-]+)', t).group(1)}."
    if re.match(r"Signed by President", t):
        return "Signed by the President."
    if re.match(r"Presented to President", t):
        return "Sent to the President."
    m = re.match(r"Passed (Senate|House)( with(?:out)? (?:an )?amendments?)?", t, re.I)
    if m:
        how = " by unanimous consent" if re.search(r"Unanimous Consent", t, re.I) else \
              " by voice vote" if re.search(r"voice vote", t, re.I) else (f", {v}" if v else "")
        amended = " with changes" if m.group(2) and "without" not in m.group(2) else ""
        return f"Passed the {m.group(1).capitalize()}{amended}{how}."
    if re.match(r"On passage Passed", t, re.I):
        return f"Passed the House{', ' + v if v else ''}."
    if re.match(r"On motion to suspend the rules and pass the (?:bill|resolution)", t, re.I) and re.search(r"Agreed to", t):
        how = " by voice vote" if re.search(r"voice vote", t, re.I) else (f", {v}" if v else "")
        return f"Passed the House{how}."
    if re.match(r"(?:Resolution|Concurrent resolution) agreed to in (House|Senate)", t, re.I):
        ch = re.match(r"\w+(?: \w+)? agreed to in (House|Senate)", t, re.I).group(1)
        return f"Agreed to in the {ch}{' by unanimous consent' if re.search('Unanimous Consent', t, re.I) else ''}."
    if re.match(r"Cloture on the (?:measure|bill|motion to proceed\S*)[^.]* invoked in Senate", t, re.I):
        return f"Senate voted {v} to end debate." if v else "Senate voted to end debate."
    if re.search(r"ordered to be reported", t, re.I):
        c = _committee(a, sen_ch)
        return f"Approved by the {c} Committee." if c else "Approved in committee."
    if re.search(r"Reported (?:\(Amended\) )?by the Committee on|Reported by Senator", t):
        c = _committee(a, sen_ch or ("House" if "H. Rept" in t else None))
        rep = re.search(r"H\. Rept\. ([\d-]+)", t)
        return f"Reported by the {c} Committee" + (f" (H. Rept. {rep.group(1)})" if rep else "") + "." if c else "Reported by committee."
    if re.match(r"Placed on (?:the )?(?:Union|House|Senate Legislative) Calendar", t, re.I):
        return "Placed on the calendar."
    if re.match(r"Received in the (House|Senate)", t):
        return f"Received in the {re.match(r'Received in the (House|Senate)', t).group(1)}."
    if re.match(r"Considered by Senate", t):
        return "Debated in the Senate."
    if re.match(r"Motion to proceed to consideration of measure made in Senate", t):
        return "Senate moved to take up the bill."
    if re.match(r"Introduced in (House|Senate)", t):
        return "Introduced."
    m = re.search(r"[Rr]eferred to the (?:House |Senate )?Committee on ([^.,]+)", t)
    if m:
        return f"Referred to the {m.group(1).strip()} Committee."
    # fallback: raw text without procedural noise
    t = re.sub(r"\s*\((?:consideration|text|text of measure as reported)[^)]*\)", "", t)
    t = re.sub(r"\s*Record Vote Number: \d+\.?", "", t)
    t = re.sub(r"\s*Calendar No\. \d+\.?", "", t)
    t = re.sub(r" with an amendment in the nature of a substitute", " with changes", t)
    t = re.sub(r" in the nature of a substitute", "", t)
    return t.strip() or None


def _ordered(b: dict) -> list[dict]:
    return sorted(b.get("week_actions") or [],
                  key=lambda a: (-action_rank(a["text"]), a["text"].startswith("Passed/agreed to in"), a["date"]))


def top_action(b: dict) -> dict | None:
    """The week's most significant action that has a plain-English form."""
    for a in _ordered(b):
        if plain_action(a):
            return a
    return None


def top_actions(b: dict, n: int = ACTION_LINES) -> list[dict]:
    """At most n of the week's most significant actions, one per kind, in date order. Received in the
    Senate, placed on the calendar and referrals are dropped when a more substantive action exists."""
    out, ranks, seen = [], set(), set()
    for a in _ordered(b):
        p = plain_action(a)
        r = action_rank(a["text"])
        if not p or r in ranks or p in seen or (out and r <= 40):
            continue
        ranks.add(r)
        seen.add(p)
        out.append(a)
        if len(out) >= n:
            break
    return sorted(out, key=lambda a: a["date"])


def bill_rank(b: dict) -> int:
    a = top_action(b)
    r = action_rank(a["text"]) if a else 0
    if r >= 68:
        return r
    return 20 if b.get("section") == "new" else max(r, 30) if b.get("section") == "moved" else 15


def item_rank(x: dict) -> int:
    if x["kind"] == "bill":
        return bill_rank(x)
    if x["kind"] == "meeting":
        return 5 if str(x.get("status") or "").lower() in {"canceled", "cancelled", "postponed"} else 60
    return 10


def label_priority(x: dict) -> int:
    pr = list(active().LABEL_PRIORITY)
    ts = x["verdict"]["topics"]
    return pr.index(ts[0]) if ts and ts[0] in pr else len(pr)


def order_key(x: dict):
    """Main-subject items before substantial parts, then the week's most significant action, then the
    topic's label priority, then date."""
    v = x["verdict"]
    return (-CENT.get(v.get("centrality"), 0), -item_rank(x), label_priority(x), str(x.get("date") or ""), x["id"])


def lead_key(x: dict):
    v = x["verdict"]
    return (-item_rank(x), -CENT.get(v.get("centrality"), 0), label_priority(x), str(x.get("date") or ""), x["id"])


# ---------------------------------------------------------------- Record sections

PROCEDURAL = re.compile(
    r"^(?:introduction of bills|statements on introduced bills|introductory statement|text of amendments?|text of "
    r"senate amendment|text of house amendment|executive (?:and other )?communications|reports? of committees|"
    r"legislative session|executive session|unanimous consent|notice of intent|senate committee meetings|house committee "
    r"meetings|committee meetings|additional (?:co)?sponsors|public bills|petitions|memorials|amendments submitted|"
    r"authority for committees|privileges of the floor|orders for|message from the|messages from|appointments?|"
    r"program|morning business|measures? (?:read|placed|referred|discharged)|enrolled bills|submitted resolutions|"
    r"submission of concurrent|honoring|recognizing|tribute|remembering|celebrating|in memory|departing|congratulating|"
    r"thanking|i came to work|daily digest|prayer|pledge of allegiance|adjournment|recess|quorum call)", re.I)


def record_bill_dup(s: dict, bills: list[dict]) -> bool:
    """True when the Record section is the floor text of a bill already listed: same title, or a heading
    such as 'SENATE RESOLUTION 961--...' naming one of the listed bills."""
    t = classify.norm(s.get("title") or "").lower().strip(" .")
    for b in bills:
        bt = classify.norm(b.get("title") or "").lower().strip(" .")
        if bt and (t == bt or t.startswith(bt) or (len(t) > 25 and bt.startswith(t))):
            return True
    m = re.match(r"(?i)(senate|house) (joint |concurrent )?(resolution|bill) (\d+)", s.get("title") or "")
    if m:
        kind = {"senate": "s", "house": "h"}[m.group(1).lower()] + \
               {"joint ": "jres", "concurrent ": "conres"}.get((m.group(2) or "").lower(), "") + \
               ("res" if m.group(3).lower() == "resolution" and not m.group(2) else "")
        if m.group(3).lower() == "bill":
            kind = "s" if m.group(1).lower() == "senate" else "hr"
        return any(b["id"].endswith(f"-{kind}-{m.group(4)}") for b in bills)
    return False


def featurable(x: dict) -> bool:
    """Gets a bullet: the in-scope topic is the main subject or a substantial part. A Record section also
    must not be procedural (bill lists, amendment text, communications, tributes)."""
    c = x["verdict"].get("centrality")
    if c not in ("main subject", "substantial part") or not x["verdict"].get("summary"):
        return False                                    # no checked description: one line under Also mentioned
    if x["kind"] == "record":
        return not PROCEDURAL.match(nice_case(x.get("title") or "")) and bool((x.get("title") or "").strip())
    return True


def select(wk: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """(featured, also, list_only): featured get a bullet; also (bills and meetings that mention the topics in
    passing) get one line under "Also mentioned"; list_only (Record sections that are procedural, passing,
    or duplicate a listed bill) appear only in the full list."""
    kept = sorted([x for k in ("bills", "meetings", "record") for x in wk[k] if x["verdict"]["status"] == "kept"
                   and not x.get("upcoming")], key=order_key)
    bills = [x for x in kept if x["kind"] == "bill"]
    featured, also, list_only = [], [], []
    for x in kept:
        if x["verdict"].get("quote_from") not in (None, "claude"):
            list_only.append(x)                         # Claude's quote failed the word-for-word check: not in the email
        elif not x["verdict"]["topics"]:
            list_only.append(x)                         # no label survived the quote check: not shown as in scope
        elif x["kind"] == "record" and (not featurable(x) or record_bill_dup(x, bills)):
            list_only.append(x)
        elif featurable(x):
            featured.append(x)
        else:
            also.append(x)
    return featured, sorted(also, key=lead_key), list_only


# ---------------------------------------------------------------- the lead

def lower_first(p: str) -> str:
    """'Passed the Senate.' -> 'passed the Senate'; keeps House/Senate capitalized at the start."""
    p = p.rstrip(".")
    return p if re.match(r"(House|Senate)\b", p) else p[:1].lower() + p[1:]


def action_phrase(b: dict) -> str:
    a = top_action(b)
    t = a["text"] if a else ""
    r = action_rank(t)
    p = plain_action(a) if a else None
    if b.get("section") == "new" and r < 68:
        return "was introduced"
    if r >= 90 and p:
        return lower_first(p)
    if r == 72:
        return "was approved in committee" if re.search(r"ordered to be reported", t, re.I) else "was reported by committee"
    if r == 68:
        return "was marked up in committee"
    if p:
        return lower_first(p)
    return "saw action"


def can_lead(x: dict) -> bool:
    """The lead is the most significant item whose main subject is in scope (or, for hiring, a substantial
    part whose first label is in LEAD_SUBSTANTIAL_LABELS) and whose week had real news: a floor or committee
    action, a hearing, or a new bill. Being received in the Senate or placed on a calendar is not news."""
    if x.get("explored_in_email") or x["kind"] == "record":
        return False
    ts = x["verdict"]["topics"]
    if active().LEAD_LABELS is not None and not (ts and ts[0] in active().LEAD_LABELS):
        return False
    if x["kind"] == "bill" and x.get("section") != "new" and bill_rank(x) < 50:
        return False
    if not x["verdict"].get("summary"):
        return False                                    # the lead must say what the item does
    c = x["verdict"].get("centrality")
    if c == "main subject":
        return True
    return c == "substantial part" and bool(ts) and ts[0] in active().LEAD_SUBSTANTIAL_LABELS


def lead_item(featured: list[dict]) -> dict | None:
    """The item the opening line is about (see can_lead), or None."""
    return next((x for x in sorted(featured, key=lead_key) if can_lead(x)), None)


def _action_clause(p: str) -> str:
    """'Approved by the X Committee.' -> 'was approved by the X Committee'; 'Passed the Senate, 62–33.' -> 'passed ...'."""
    p = p.rstrip(".")
    if re.match(r"(Approved|Reported|Signed|Sent|Placed|Received|Referred|Introduced|Debated)\b", p):
        return "was " + p[:1].lower() + p[1:]
    if re.match(r"(Passed|Became|Agreed)\b", p):
        return p[:1].lower() + p[1:]
    return "saw action: " + lower_first(p)


def lead(featured: list[dict], year: int | None = None) -> str:
    """The opening line, written by code: the most significant item, with its link, sponsor, plain-English action
    and description. That item does not appear again in the sections below."""
    x = lead_item(featured)
    if x is None:
        return ""
    summary = esc(x["verdict"]["summary"])
    if x["kind"] == "bill":
        st = short_title(x)
        who = f" from {esc(x['sponsor'])}" if x.get("sponsor") else ""
        name = link(x["label"], x["url"]) + (f", {esc(st)}{who}," if st else (f",{who}," if who else ""))
        if x.get("section") == "new":
            return f"New this week: {name} introduced {short_date(x.get('introduced'), year)}. {summary}".replace(",,", ",")
        a = top_action(x)
        clause = _action_clause(plain_action(a)) if a else action_phrase(x)
        when = f" on {short_date(a['date'], year)}" if a else " this week"
        return f"{name} {esc(clause)}{when}. {summary}"
    if x.get("committees"):
        short, sub = committee_short(x["committees"][0])
        com = f"A {short} subcommittee" if sub else short
    else:
        com = "A committee"
    return (f"{esc(com)} held a {meeting_kind(x)} on {short_date(x['date'], year)}: {esc(meeting_desc(x))} "
            f"({link(meeting_link_text(x), x['url'])}). {summary}")


# ---------------------------------------------------------------- hearings and markups

BILL_REF = re.compile(r"\b(H\.\s?R\.|S\.|H\.\s?Res\.|S\.\s?Res\.|H\.\s?J\.\s?Res\.|S\.\s?J\.\s?Res\.)\s?(\d+)")
NOMINEE = re.compile(r"([A-Z][A-Za-z.'\-]+(?: [A-Z][A-Za-z.'\-]+){1,3}), of (?:the )?[A-Z][A-Za-z ]+?, to be (?:an? |the )?(.+?)"
                     r"(?=, (?:vice|and|[A-Z][A-Za-z.'\-]+ [A-Z])|; |\.$|$)")


def meeting_kind(m: dict) -> str:
    t = str(m.get("type") or "").lower()
    title = (m.get("title") or "").lower()
    if "markup" in t or "business meeting" in t or title.startswith("business meeting") or "markup" in title:
        return "markup"
    if "nomination" in title:
        return "nomination hearing"
    return "hearing" if "hearing" in t else "meeting"


def meeting_desc(m: dict, bills_by_label: dict | None = None) -> str:
    """A short description. Titles up to TITLE_MAX are kept. Longer ones (Senate business meetings and
    nomination hearings list every bill and nominee) become the in-scope bills or nominees they list:
    those whose own words match the topic's screen."""
    title = " ".join((m.get("title") or "").split())
    title = title.strip(" “”\"").rstrip(".").strip(" “”\"")                           # titles quoted in the listing
    title = re.sub(r"(?i)^(oversight )?hearings? to examine (?:the )?",
                   lambda m: ("Oversight hearing on " if m.group(1) else "Hearing on "), title)   # Senate listing style
    title = re.sub(r"(?i)^business meeting to consider ", "Markup of ", title)
    if len(title) <= TITLE_MAX:
        return title
    t = active()
    refs = list(BILL_REF.finditer(title))
    hits, screen_hits = [], []
    for i, r in enumerate(refs):
        seg = title[r.end(): refs[i + 1].start() if i + 1 < len(refs) else len(title)]
        if t.groups(seg):
            label = f"{re.sub(r'\s+', '', r.group(1))} {r.group(2)}"     # the form sources.bill_label writes
            screen_hits.append(label)
            if label in (bills_by_label or {}):          # a bill Claude kept this week; the description says what it is
                hits.append(label)
    if not hits:
        hits = screen_hits                               # none kept: the bills whose own words match the screen
    noms = [f"{n.group(1)} to be {truncate(n.group(2), 70)}" for n in NOMINEE.finditer(title) if t.groups(n.group(0))]
    kind = meeting_kind(m)
    if hits or noms:
        what = hits + noms
        joined = what[0] if len(what) == 1 else ", ".join(what[:-1]) + " and " + what[-1]
        head = "Markup including" if kind == "markup" else "Nomination hearing including" if noms and not hits else "Including"
        return f"{head} {joined}"
    return truncate(title)


def meeting_link_text(m: dict) -> str:
    ch = m.get("chamber") or ""
    return f"{ch} {meeting_kind(m)}".strip()


# ---------------------------------------------------------------- lines

def bill_line(b: dict, year: int, actions: bool = True) -> str:
    st = short_title(b)
    bits = [link(b["label"], b["url"]) + (f" {esc(st)}" if st else "")]
    if b.get("sponsor"):
        bits.append(esc(b["sponsor"]))
    if b.get("section") == "new":
        bits.append(f"introduced {short_date(b.get('introduced'), year)}")
    elif b.get("section") == "late":
        bits.append(f"text published {short_date(b.get('text_issued'), year)}")
    line = " · ".join(bits)
    if actions and b.get("section") == "moved":
        line += "".join(f"  \n  {short_date(a['date'], year)}: {esc(plain_action(a))}" for a in top_actions(b))
    return line


def committees_shown(names: list[str]) -> str:
    """'House Small Business Subcommittee on Contracting and Infrastructure' -> 'House Small Business
    (subcommittee)'; several committees joined with '; ', each once."""
    out = []
    for n in names:
        short, sub = committee_short(n)
        shown = f"{short} (subcommittee)" if sub else short
        if shown not in out and not (sub is False and f"{short} (subcommittee)" in out):
            out.append(shown)
    return "; ".join(out)


def meeting_line(m: dict, year: int, bills_by_label: dict | None = None, full_names: bool = False) -> str:
    """full_names: Congress.gov's committee names (the full list, a record), else short names (the email)."""
    bits = [esc(meeting_desc(m, bills_by_label)), short_date(m["date"], year)]
    if m.get("committees"):
        bits.append(esc("; ".join(m["committees"]) if full_names else committees_shown(m["committees"])))
    if m.get("status") and m["status"].lower() != "scheduled":
        bits.append(esc(m["status"]))
    return " · ".join(bits) + f" ({link(meeting_link_text(m), m['url'])})"


def record_line(s: dict, year: int) -> str:
    who = ""
    if s.get("speaker"):
        who = esc(s["speaker"]["label"]) + (" (printed in the Record)" if s["speaker"].get("inserted") else "") + ", "
    where = CHAMBER.get(s.get("chamber"), s.get("chamber") or "")
    return (f"{who}{esc(where)} floor, {short_date(s['date'], year)}: {esc(truncate(nice_case(s['title'])))}"
            f" ({link('Congressional Record', s['url'])})")


def line_for(x: dict, year: int, bills_by_label: dict, full_names: bool = False) -> str:
    if x["kind"] == "bill":
        return bill_line(x, year)
    if x["kind"] == "meeting":
        return meeting_line(x, year, bills_by_label, full_names)
    return record_line(x, year)


def featured_block(x: dict, year: int, bills_by_label: dict) -> list[str]:
    w = why(x)
    line = f"- {line_for(x, year, bills_by_label)}"
    if x["kind"] == "meeting" and not adds_to(x["verdict"]["summary"], meeting_desc(x, bills_by_label)):
        return [line + (f"  \n  {w}" if w else "")]      # the description only restated the meeting's title
    return [f"{line}  \n  {esc(x['verdict']['summary'])}" + (f" {w}" if w else "")]


def also_line(x: dict, year: int, bills_by_label: dict) -> str:
    tag = ""                                            # no topic labels in the email (Abigail)
    if x["kind"] == "bill":
        if x.get("section") == "new":
            when = f"introduced {short_date(x.get('introduced'), year)}"
        else:
            a = top_action(x)
            when = f"{short_date(a['date'], year)}: {lower_first(plain_action(a))}" if a else ""
        na = " · text not yet available" if not x.get("has_text", True) else ""
        st = short_title(x)
        return f"- {link(x['label'], x['url'])}" + (f" {esc(st)}" if st else "") + f" · {esc(when)}{na}{tag}"
    if x["kind"] == "meeting":
        return f"- {esc(meeting_desc(x, bills_by_label))} · {short_date(x['date'], year)} ({link(meeting_link_text(x), x['url'])}){tag}"
    return f"- {record_line(x, year)}{tag}"


def dedupe_joint(items: list[dict]) -> list[dict]:
    """A joint hearing is listed once per committee; keep one, naming it a joint hearing."""
    seen, out = {}, []
    for x in items:
        if x["kind"] != "meeting":
            out.append(x)
            continue
        k = (x.get("date"), " ".join((x.get("title") or "").lower().split()))
        if k in seen:
            seen[k]["joint"] = True
            continue
        seen[k] = x
        out.append(x)
    return out


def coming_up(wk: dict, shown: set | None = None) -> list[dict]:
    """Coming up items worth a line: kept, main subject or substantial part, a checked description, a passing quote
    and a label; meetings still Scheduled and dated after the send; floor bills not already shown above."""
    as_of = wk.get("as_of")
    today = as_of.astimezone(_EASTERN).date() if as_of else None
    out = []
    for x in wk.get("upcoming", []):
        v = x.get("verdict") or {}
        if v.get("status") != "kept" or v.get("centrality") not in ("main subject", "substantial part"):
            continue
        if not v.get("summary") or not v.get("topics") or v.get("quote_from") not in (None, "claude"):
            continue
        if x["kind"] == "meeting":
            if str(x.get("status") or "").lower() != "scheduled":
                continue
            if today and dt.date.fromisoformat(x["date"]) <= today:
                continue
        elif shown and x.get("bill_key") in shown:
            continue
        out.append(x)
    return dedupe_joint(sorted(out, key=lambda x: (x.get("date") or x.get("floor_week") or "", x["id"])))


def committee_short(name: str) -> tuple[str, bool]:
    """'House Oversight and Government Reform Subcommittee on X' -> ('House Oversight', True). Unknown names come
    back in full."""
    return committees.short(name)


def adds_to(summary: str, title: str) -> bool:
    """False when a description only restates the title (most of its words are the title's)."""
    stem = lambda t: {w[:5] for w in re.findall(r"[a-z]+", (t or "").lower()) if len(w) > 3}  # noqa: E731
    ss, tt = stem(summary), stem(title)
    return bool(ss) and len(ss & tt) / len(ss) <= 0.6


def coming_up_block(x: dict) -> list[str]:
    summary = x["verdict"]["summary"]
    if x["kind"] == "meeting":
        d = dt.date.fromisoformat(x["date"])
        com, sub = committee_short(x["committees"][0] if x.get("committees") else (x.get("chamber") or ""))
        note = ("joint subcommittee hearing" if x.get("joint") and sub else "joint hearing" if x.get("joint")
                else "subcommittee hearing" if sub else "")
        if note and meeting_kind(x) != "hearing":
            note = note.replace("hearing", meeting_kind(x))
        kind = meeting_kind(x).capitalize()
        desc = meeting_desc(x)
        says_kind = desc.lower().startswith(("markup", "nomination", "hearing", "oversight hearing", "including"))
        what = desc if (says_kind or note) else f"{kind}: {desc}"
        line = (f"- {d:%a} {d:%b} {d.day} · {esc(com)}" + (f" ({note})" if note else "")
                + f" · {esc(what)} ({link(meeting_link_text(x), x['url'])})")
        if not adds_to(summary, desc):
            return [line]                               # the description only restated the title
    else:
        w = dt.date.fromisoformat(x["floor_week"])
        st = short_title(x)
        line = f"- Week of {w:%b} {w.day} · House floor · {link(x['label'], x['url'])}" + (f" {esc(st)}" if st else "")
        if st and not adds_to(summary, st):
            return [line]
    return [f"{line}  \n  {esc(summary)}"]


SECTIONS = [("Bills that moved", lambda x: x["kind"] == "bill" and x.get("section") == "moved"),
            ("Hearings and markups", lambda x: x["kind"] == "meeting"),
            ("New bills", lambda x: x["kind"] == "bill" and x.get("section") == "new"),
            ("On the floor", lambda x: x["kind"] == "record"),
            ("Found this week, dated earlier", lambda x: x["kind"] == "bill" and x.get("section") == "late")]


def _bills_by_label(wk: dict) -> dict:
    """Bills Claude kept as in scope (main subject or substantial part), by label: a markup is described by these."""
    return {b["label"]: b["title"] for b in wk.get("bills", []) if b.get("label") and b["verdict"]["status"] == "kept"
            and b["verdict"].get("centrality") in ("main subject", "substantial part")}


def body(start: dt.date, wk: dict) -> str:
    year = (start + dt.timedelta(days=6)).year
    featured, also, _ = select(wk)
    bl = _bills_by_label(wk)
    out = []
    ld, top = lead(featured, year), lead_item(featured)
    if ld:
        out += [ld, ""]
    for head, pick in SECTIONS:
        xs = dedupe_joint([x for x in featured if pick(x) and x is not top])   # the lead item is not repeated below
        if xs:
            out += [f"## {head}", ""] + [l for x in xs for l in featured_block(x, year, bl)] + [""]
    # Passing mentions and items without a checked description are only in the full list (Abigail: "Not helpful").
    shown = {x.get("bill_key") or x["id"] for x in featured}
    cu = coming_up(wk, shown)
    if cu:
        out += ["## Coming up", ""] + [l for x in cu for l in coming_up_block(x)] + [""]
    unrev = [x for k in ("bills", "meetings", "record") for x in wk[k] if x["verdict"]["status"] == "unreviewed"]
    if unrev:
        out += ["Some items that passed the keyword screen were not reviewed this week.", ""]
    from .topics import REPO_URL
    out += [f"Written with Claude. {link('How this is made', active().site + '#how')} · {link('Code', REPO_URL)}"]   # one line
    return "\n".join(out)


def full_list(start: dt.date, wk: dict) -> str:
    """Every kept item with its topics, centrality and quote, for lists/<slug>/<week>.md (linked from the email)."""
    year = (start + dt.timedelta(days=6)).year
    bl = _bills_by_label(wk)
    kept = sorted([x for k in ("bills", "meetings", "record") for x in wk[k] if x["verdict"]["status"] == "kept"],
                  key=order_key)
    unrev = [x for k in ("bills", "meetings", "record") for x in wk[k] if x["verdict"]["status"] == "unreviewed"]
    out = [f"# {active().TAG}: everything kept, week of {week_label(start)}, {year}", "",
           "Every item Claude kept from the keyword screen and the exploration sample, most significant first. "
           f"How it is made: {active().site}#how", ""]
    for x in kept:
        q = x["verdict"].get("quote")
        ls = "; ".join(x["verdict"]["topics"])
        summ = x["verdict"].get("summary")
        out.append(f"- {line_for(x, year, bl, full_names=True)}" + (f"  \n  {esc(summ)}" if summ else "") + f"  \n  *{esc(x['verdict'].get('centrality') or '')}*"
                   + (" · *found outside the usual search*" if x.get("pool") else "")
                   + (f" · *({esc(ls)})*" if ls else "") + (f" · “{esc(q)}”" if q else ""))
    up = [x for x in wk.get("upcoming", []) if (x.get("verdict") or {}).get("status") == "kept"]
    if up:
        in_email = {x["id"] for x in coming_up(wk, {b.get("bill_key") or b["id"] for b in select(wk)[0]})}
        as_of = wk.get("as_of")
        stamp = as_of.astimezone(_EASTERN).strftime("%Y-%m-%d %H:%M %Z") if as_of else "unknown"
        rechecked = wk.get("upcoming_rechecked_at")
        out += ["", "## Coming up", "",
                f"Queried live from Congress.gov committee meetings and the House floor schedule as of {stamp}"
                + (f"; meeting status re-checked {rechecked}" if rechecked else "") + ".", ""]
        for x in up:
            when = x.get("date") or "week of " + str(x.get("floor_week"))
            what = x.get("label") or meeting_desc(x)
            status = x.get("status") or "on the House floor schedule"
            shown = "in the email" if x["id"] in in_email else "not in the email"
            out.append(f"- {when} · {link(what, x['url'])} · status: {esc(status)} · {shown} · "
                       f"*{esc(x['verdict'].get('centrality') or '')}*"
                       + (f" · {esc(x['verdict']['summary'])}" if x["verdict"].get("summary") else "")
                       + (f" · “{esc(x['verdict']['quote'])}”" if x["verdict"].get("quote") else ""))
    if unrev:
        out += ["", "## Passed the keyword screen, not reviewed", ""]
        out += [f"- {link(x.get('label') or 'item', x['url'])} {esc(truncate(x['title']))}" for x in unrev]
    return "\n".join(out) + "\n"


def subject(start: dt.date) -> str:
    return f"{active().TAG}: week of {week_label(start)}"
