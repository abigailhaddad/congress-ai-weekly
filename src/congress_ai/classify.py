"""Claude reads the screened items and says which to keep, under which topics, with a quote.

Model and effort from config/<slug>.yaml; structured outputs (Pydantic), server-side refusal fallback on.
Claude writes no prose that reaches the email: only a keep/drop decision, topic labels from a fixed
list, and a quote, which code checks appears word for word in the item's source before it is used.

Spend is capped per run (cap_usd_per_week in config/<slug>.yaml, override with --cap). Before each call the cost is estimated from
the prompt length; once the cap would be passed, the remaining items are not sent and are listed in
the email as not reviewed.
"""
from __future__ import annotations

import json
import re
import sys
from typing import Literal

from pydantic import Field, create_model

from .topics import active

# USD per token by model (Nov 2026). The model itself is set per topic in config/<slug>.yaml.
PRICES = {"claude-opus-5-5": (4.00 / 1e6, 20.00 / 1e6)}
FALLBACK = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
MIN_QUOTE = 25

# Topic labels, their definitions and the regexes that check them live in the topic module
# (topics/ai.py, topics/hiring.py). Everything below is built from the active topic.
CENTRALITY = ("main subject", "substantial part", "passing mention")


def labels() -> dict[str, tuple[str, str]]:
    return active().LABELS


def verdicts_model():
    """The structured-output schema for the active topic: labels are a closed Literal set."""
    t = active()
    if t.SLUG in _MODELS:
        return _MODELS[t.SLUG]
    Label = Literal[tuple(t.LABELS)]  # type: ignore[valid-type]
    TopicLabel = create_model(f"TopicLabel_{t.SLUG.replace('-', '_')}", label=(Label, ...),
                              confidence=(Literal["high", "low"], ...))
    Verdict = create_model(f"Verdict_{t.SLUG.replace('-', '_')}", id=(str, ...), keep=(bool, ...),
                           centrality=(Literal["main subject", "substantial part", "passing mention"], ...),
                           topics=(list[TopicLabel], Field(default_factory=list)),
                           what_it_does=(str, Field("", description="One plain-English sentence, at most 25 words, "
                                                                     "on what the item does; empty if the passages don't say")),
                           quote=(str, Field("", description="Exact words copied from one passage of this item, "
                                                              "at least one full clause")))
    Verdicts = create_model(f"Verdicts_{t.SLUG.replace('-', '_')}", verdicts=(list[Verdict], ...))
    _MODELS[t.SLUG] = Verdicts
    return Verdicts


_MODELS: dict = {}


def system_prompt() -> str:
    """The prompt template in config/<slug>.yaml, filled from that file's fields."""
    t = active()
    defs = "\n".join(f"- {k}: {v[0]}" for k, v in t.LABELS.items())
    return t.PROMPT.format(scope=t.SCOPE, labels=defs, false_hits=t.FALSE_HITS, keep_rule=t.KEEP_RULE,
                           centrality_examples=t.CENTRALITY_EXAMPLES, summary_focus=t.SUMMARY_FOCUS, quote_rule=t.QUOTE_RULE)


SMALL = {"The", "A", "An", "Requires", "Lets", "Bars", "Allows", "Directs", "Creates", "Establishes", "Prohibits",
         "Sets", "Gives", "Makes", "Expands", "Extends", "Repeals", "Ends", "Adds", "Changes", "Funds", "Would", "It",
         "This", "Examines", "Discusses", "Calls", "Urges", "Asks", "Reviews", "Considers", "Approves", "Limits",
         "Exempts", "Authorizes", "Restricts", "Protects", "Moves", "Ensures", "Provides", "Increases", "Reduces",
         "Federal", "Senate", "House", "Congress", "United", "States", "U.S.", "American", "Americans"}


# An abbreviation in the description counts as in the text if its full name is there.
EXPANSIONS = {"va": ["veterans affairs"], "opm": ["office of personnel management"], "dhs": ["homeland security"],
              "cisa": ["cybersecurity and infrastructure security agency"], "dod": ["department of defense", "defense"],
              "nist": ["national institute of standards"], "bis": ["bureau of industry and security"],
              "omb": ["office of management and budget"], "mspb": ["merit systems protection board"],
              "fema": ["federal emergency management"], "nsf": ["national science foundation"],
              "gao": ["government accountability office", "comptroller general"], "ses": ["senior executive service"],
              "ai": ["artificial intelligence"], "it": ["information technology"], "fcc": ["federal communications commission"],
              "doe": ["department of energy"], "hhs": ["health and human services"], "sec": ["securities and exchange commission"],
              "chips": ["chips", "creating helpful incentives to produce semiconductors"],
              "ice": ["immigration and customs enforcement"], "fbi": ["federal bureau of investigation"],
              "nga": ["national geospatial"], "cdc": ["centers for disease control", "disease control"],
              "tsa": ["transportation security administration"], "ntia": ["national telecommunications and information"],
              "faa": ["federal aviation administration"], "ftc": ["federal trade commission"], "nsa": ["national security agency"],
              "nasa": ["national aeronautics"], "usda": ["department of agriculture"], "dot": ["department of transportation"],
              "doj": ["department of justice"], "irs": ["internal revenue"], "nih": ["national institutes of health"],
              "fda": ["food and drug"], "epa": ["environmental protection agency"], "ostp": ["office of science and technology policy"],
              "uscis": ["citizenship and immigration services"], "cbp": ["customs and border protection"],
              "nsf": ["national science foundation"], "noaa": ["national oceanic"], "ferc": ["federal energy regulatory"],
              "nerc": ["electric reliability"], "osti": ["scientific and technical information"], "gsa": ["general services administration"],
              "usps": ["postal service"], "ssa": ["social security administration"], "hud": ["housing and urban development"]}


UNNAMED = re.compile(r"(?:^|(?<=\s))(?:[Tt]he |with |by |and |for |to |from |under )?(Commission|Director|Secretary|"
                     r"Administrator|Board|Agency|Chairman|Chair|Department|Office|Council|Corporation|Institute|Center|"
                     r"Bureau)(?=[\s.,;:'’-]|$)")


def check_summary(sentence: str, source: str, title: str, kind: str = "bill") -> tuple[bool, str]:
    """The one-line description passes if it is at most 25 words, every number and every capitalized name or
    acronym in it appears in the source, and it does not just repeat the title. Returns (ok, reason)."""
    s = " ".join((sentence or "").split())
    if not s:
        return False, "empty"
    if len(s.split()) > 25:
        return False, f"{len(s.split())} words, max 25"
    src = norm(source).lower()
    nums = {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", norm(source))}
    for n in re.findall(r"\d[\d,]*(?:\.\d+)?", s):
        if n.replace(",", "").rstrip(".") not in nums:
            return False, f"the number {n} is not in the text; use only numbers from the text"
    words = re.findall(r"[A-Za-z][\w'.\-]*", s)
    for i, w in enumerate(words):
        w2 = re.sub(r"['’]s$", "", w.rstrip(".'")).split("-")[0]   # OPM's -> OPM; DOGE-driven -> DOGE
        name_like = w2.isupper() and len(w2) >= 2 or (w2[:1].isupper() and i > 0)
        if name_like and w2 not in SMALL and w2.lower() not in src and \
                not any(e in src for e in EXPANSIONS.get(w2.lower(), [])):
            return False, f"'{w2}' is not in the text; use only terms from the text"
    for m in UNNAMED.finditer(s):                     # "the Secretary" or "Commission waivers" without saying which
        office = m.group(1)
        before = s[:m.start(1)].split()
        prev = before[-1] if before else ""
        if prev and prev[:1].isupper() and prev not in ("The", "the"):
            continue                                  # "CISA Director", "Smithsonian Secretary": named
        if not re.search(rf"\b{office} of\b|\b[A-Z][\w.&'-]* {office}\b", s[:m.start(1)]) and \
                not re.match(r"\s+of\b", s[m.end():]):
            return False, f"'{office}' does not say which; name the agency or program (for example 'the Energy Secretary')"
    stop = {"the", "and", "for", "of", "to", "a", "an", "in", "on", "by", "bill", "act", "other", "purposes", "its", "with"}
    stems = lambda t: {w[:5] for w in re.findall(r"[a-z]+", t.lower()) if len(w) > 2 and w not in stop}  # noqa: E731
    # Repeating the title only matters for a bill with a short title. A hearing title, or an official
    # "To amend ..." title, is not what a reader sees as the bill's name, and a plain restatement helps.
    official = re.match(r"(?i)^(?:to |a bill |an act |a resolution |a joint resolution |a concurrent resolution |making |providing |expressing )", norm(title))
    st, tt = stems(s), stems(norm(title))
    if kind == "bill" and not official and st and tt and len(st & tt) / len(st) > 0.7:
        return False, "it repeats the title; say what the bill does instead"
    return True, ""


def check_labels(labels: list[str], quote: str, title: str) -> tuple[list[str], list[str]]:
    """Keeps the labels the quote supports (Appropriations: the title), in Claude's order.
    Returns (accepted, rejected)."""
    rx = active().label_re
    ok, bad = [], []
    for l in labels:
        target = title if l == "Appropriations language" else quote
        (ok if rx[l].search(target or "") else bad).append(l)
    return ok, bad


def norm(s: str) -> str:
    s = (s or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("—", "-").replace("–", "-").replace("``", '"').replace("''", '"')
    return re.sub(r"\s+", " ", s).strip()


def quote_ok(quote: str, source: str) -> bool:
    """The quote, trimmed of surrounding quote marks and ellipses, appears in source word for word
    (whitespace and curly/straight quote marks normalized; case kept)."""
    q = norm(quote).strip(" \"'…")
    return len(q) >= MIN_QUOTE and q in norm(source)


def fallback_quote(item: dict) -> str:
    """When Claude's quote fails the check: the sentence around the first screen hit, cut from the source."""
    p = item["passages"][0]["text"] if item.get("passages") else item.get("title", "")
    return p if len(p) <= 320 else p[:317].rsplit(" ", 1)[0] + "…"


def item_prompt(item: dict) -> str:
    head = {"bill": "Bill", "meeting": "Committee meeting", "record": "Congressional Record section"}[item["kind"]]
    lines = [f'<item id="{item["id"]}">', f"{head}: {item.get('title') or ''}"]
    if item["kind"] == "meeting" and item.get("committees"):
        lines.append("Committee: " + "; ".join(item["committees"]))
    for i, p in enumerate(item.get("passages") or [], 1):
        lines.append(f"[{i}] {p['text']}")
    lines.append("</item>")
    return "\n".join(lines)


class Spend:
    def __init__(self, cap: float):
        self.cap, self.usd, self.calls, self.tokens_in, self.tokens_out = cap, 0.0, 0, 0, 0

    def estimate(self, prompt: str) -> float:
        pin, pout = PRICES[active().MODEL]
        return (len(system_prompt()) + len(prompt)) / 3.2 * pin + 3000 * pout

    def add(self, usage) -> None:
        self.calls += 1
        self.tokens_in += usage.input_tokens + (getattr(usage, "cache_read_input_tokens", 0) or 0)
        self.tokens_out += usage.output_tokens
        pin, pout = PRICES[active().MODEL]
        self.usd += usage.input_tokens * pin + usage.output_tokens * pout

    def as_dict(self) -> dict:
        return {"model": active().MODEL, "calls": self.calls, "input_tokens": self.tokens_in, "output_tokens": self.tokens_out,
                "usd": round(self.usd, 4), "cap_usd": self.cap}


_client = None


def client():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()
    return _client


def _call(prompt: str):
    r = client().beta.messages.parse(
        model=active().MODEL, max_tokens=12000, system=system_prompt(),
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": active().EFFORT}, output_format=verdicts_model(), **FALLBACK)
    return r


def classify(items: list[dict], cap: float | None = None) -> dict:
    """Sets item["verdict"] = {"status": kept|dropped|unreviewed, "topics", "quote", "quote_from"} on every item."""
    cap = active().CAP_USD if cap is None else cap
    spend = Spend(cap)
    problems = []
    batch = active().BATCH

    def run(chunk: list[dict]) -> None:
        prompt = "\n\n".join(item_prompt(x) for x in chunk)
        if spend.usd + spend.estimate(prompt) > cap:
            for x in chunk:
                x["verdict"] = {"status": "unreviewed", "topics": [], "quote": None, "quote_from": None, "centrality": None,
                                "why": f"weekly cap ${cap:.2f} reached"}
            return
        try:
            r = _call(prompt)
        except Exception as exc:  # noqa: BLE001 - recorded; the items show as not reviewed
            problems.append(f"call failed: {type(exc).__name__}: {exc}")
            for x in chunk:
                x["verdict"] = {"status": "unreviewed", "topics": [], "quote": None, "quote_from": None, "centrality": None,
                                "why": "model call failed"}
            return
        spend.add(r.usage)
        got = {}
        if r.stop_reason != "refusal" and r.parsed_output is not None:
            got = {v.id: v for v in r.parsed_output.verdicts}
        else:
            problems.append(f"no usable answer (stop_reason={r.stop_reason})")
        for x in chunk:
            v = got.get(x["id"])
            if v is None:
                x["verdict"] = {"status": "unreviewed", "topics": [], "quote": None, "quote_from": None, "centrality": None,
                                "why": "no verdict returned for this item"}
            elif not v.keep:
                x["verdict"] = {"status": "dropped", "topics": [], "quote": v.quote or None, "quote_from": None,
                                "centrality": None}
            else:
                ok = quote_ok(v.quote, x["source"])
                if not ok:
                    problems.append(f"{x['id']}: quote not found in source, used the screen passage: {v.quote[:80]!r}")
                quote = norm(v.quote).strip(" \"'…") if ok else fallback_quote(x)
                high = list(dict.fromkeys(t.label for t in v.topics if t.confidence == "high"))
                low = [t.label for t in v.topics if t.confidence == "low"]
                accepted, rejected = check_labels(high, quote, x.get("title") or "")
                if not accepted:   # no high-confidence label the quote supports: try Claude's low-confidence ones
                    accepted, _ = check_labels(low, quote, x.get("title") or "")
                centrality = v.centrality
                if centrality == "passing mention" and set(accepted) & set(active().PROMOTE_LABELS):
                    centrality = "substantial part"          # e.g. anything about the CHIPS Act (topics/ai.py)
                x["verdict"] = {"status": "kept", "topics": accepted, "centrality": centrality,
                                "centrality_claude": v.centrality,
                                "quote": quote, "quote_from": "claude" if ok else "screen", "claude_quote": v.quote,
                                "labels_claude": [f"{t.label} ({t.confidence})" for t in v.topics],
                                "labels_dropped": rejected + low,
                                "summary_claude": v.what_it_does}
                ok_s, why_s = check_summary(v.what_it_does, x["source"], x.get("title") or "", x["kind"])
                x["verdict"]["summary"] = v.what_it_does.strip() if ok_s else None
                if v.what_it_does and not ok_s:
                    x["verdict"]["summary_problem"] = why_s

    for i in range(0, len(items), batch):
        run(items[i:i + batch])
        print(f"classified {min(i + batch, len(items))}/{len(items)}  spend ${spend.usd:.3f}", file=sys.stderr, flush=True)
    # Claude now and then answers for every item in a batch but one; ask once more about just those, so one skipped
    # item doesn't leave the week unreviewed (which turns a send into a draft)
    missed = [x for x in items if x.get("verdict", {}).get("why") == "no verdict returned for this item"]
    if missed:
        problems.append(f"no verdict for {len(missed)} item(s) on the first pass: asked again: "
                        + ", ".join(x["id"] for x in missed))
        for i in range(0, len(missed), batch):
            run(missed[i:i + batch])
        print(f"re-asked {len(missed)} skipped item(s)  spend ${spend.usd:.3f}", file=sys.stderr, flush=True)
    retry = retry_descriptions([x for x in items if x.get("verdict", {}).get("summary_problem")], spend, problems)
    return {"spend": spend.as_dict(), "problems": problems, "description_retry": retry}


def retry_item_prompt(x: dict) -> str:
    """The item again, with the opening of its text (where bills name their agency or program) and the reason
    the first description failed."""
    head = re.sub(r"\s+", " ", x["source"][:1500]).strip()
    return (item_prompt(x).replace("</item>", "") + f"\n[opening of the text] {head}\n"
            f"Your what_it_does was rejected: {x['verdict']['summary_problem']}. "
            f"Previous attempt: {x['verdict'].get('summary_claude')!r}\n</item>")


def retry_descriptions(failed: list[dict], spend: "Spend", problems: list[str]) -> dict:
    """One retry for items whose description failed a check, telling Claude exactly what failed. Only the
    description is taken from the retry; keep, labels and quote stay from the first answer. An item that
    still fails keeps no description (one line under Also mentioned)."""
    out = {"retried": len(failed), "fixed": 0, "still_failed": 0}
    batch = active().BATCH
    for i in range(0, len(failed), batch):
        chunk = failed[i:i + batch]
        prompt = ("These items were classified already. Return a verdict for each with a corrected what_it_does; "
                  "the other fields may repeat your earlier answer.\n\n" + "\n\n".join(retry_item_prompt(x) for x in chunk))
        got = {}
        if spend.usd + spend.estimate(prompt) <= spend.cap:
            try:
                r = _call(prompt)
                spend.add(r.usage)
                if r.stop_reason != "refusal" and r.parsed_output is not None:
                    got = {v.id: v for v in r.parsed_output.verdicts}
            except Exception as exc:  # noqa: BLE001
                problems.append(f"description retry failed: {type(exc).__name__}: {exc}")
        for x in chunk:
            v = got.get(x["id"])
            first = x["verdict"].pop("summary_problem")
            if v is not None:
                ok_s, why_s = check_summary(v.what_it_does, x["source"], x.get("title") or "", x["kind"])
            else:
                ok_s, why_s = False, "no retry answer"
            x["verdict"]["summary_retry"] = v.what_it_does if v is not None else None
            if ok_s:
                x["verdict"]["summary"] = v.what_it_does.strip()
                out["fixed"] += 1
            else:
                out["still_failed"] += 1
                problems.append(f"{x['id']}: description dropped after retry ({first}; then {why_s})")
    return out


if __name__ == "__main__":
    print(json.dumps(verdicts_model().model_json_schema(), indent=1))
