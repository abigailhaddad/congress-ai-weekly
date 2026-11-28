"""Claude reads the screened items and says which to keep, under which topics, with a quote.

Model claude-opus-5-5, structured outputs (Pydantic), effort low, server-side refusal fallback on.
Claude writes no prose that reaches the email: only a keep/drop decision, topic labels from a fixed
list, and a quote, which code checks appears word for word in the item's source before it is used.

Spend is capped per run (CAP_USD, override with --cap). Before each call the cost is estimated from
the prompt length; once the cap would be passed, the remaining items are not sent and are listed in
the email as not reviewed.
"""
from __future__ import annotations

import json
import re
import sys
from typing import Literal

from pydantic import BaseModel, Field

MODEL = "claude-opus-5-5"
PRICE_IN, PRICE_OUT = 4.00 / 1e6, 20.00 / 1e6     # USD per token, claude-opus-5-5 (Nov 2026)
FALLBACK = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
CAP_USD = 3.00
BATCH = 8
MIN_QUOTE = 25

# The closed set of topic labels. Each has the definition Claude is given and a regex that the quote (or,
# for Appropriations, the title) must match for code to accept the label: see check_labels().
LABELS: dict[str, tuple[str, str]] = {
    "AI and frontier models": (
        "Development, testing, deployment, liability or risks of AI systems, including frontier and general-purpose "
        "models, chatbots, and AI or algorithms making decisions about people.",
        r"artificial intelligence|(?-i:\bA\.?I\.?\b)|machine[- ]learning|language models?|frontier|foundation models?|"
        r"generative|chatbot|algorithm|automated decision|neural|deep[- ]learning|autonomous|superintelligen"),
    "AI in government": (
        "Federal agencies' use, purchase or oversight of AI, and federal IT modernization, cloud, software and data systems.",
        r"artificial intelligence|(?-i:\bA\.?I\.?\b)|information technology|(?-i:\bIT\b)|software|cloud|moderniz|"
        r"data systems?|chief (?:information|data|ai) officers?|fedramp|digital|automat|electronic health records?|algorithm"),
    "Chip and compute export controls": (
        "Export controls, licensing or enforcement for semiconductors, chipmaking equipment, advanced computing or AI "
        "models; the Bureau of Industry and Security; supply of advanced chips. Not quantum research or general R&D.",
        r"export|semiconductor|integrated circuits?|\bchips?\b|microelectronic|\bGPUs?\b|lithograph|entity list|"
        r"bureau of industry|computing (?:power|capacity)|\bcompute\b|supercomput|wafer|fabrication|foundr"),
    "Critical-infrastructure cybersecurity": (
        "Cybersecurity of networks and critical infrastructure: CISA, cyber incident reporting (CIRCIA), ransomware, "
        "attacks on telecom, grid, water, health or other systems.",
        r"cyber|critical infrastructure|ransomware|malware|hack|intrusion|\bCISA\b|incident|telecommunications|"
        r"communications (?:networks?|infrastructure)|network security|vulnerabilit|information sharing"),
    "Biosecurity and DNA synthesis": (
        "Biological threats to people: pathogens, biological weapons, gene or DNA synthesis screening, biodefense, "
        "pandemic preparedness. Not routine animal health or agriculture programs.",
        r"bio(?:security|safety|defense|logical weapons?|terror\w*|weapons?|logical threats?|technology)|pathogen|"
        r"gene synthesis|\bDNA\b|nucleic|pandemic|select agents?|gain[- ]of[- ]function|dual[- ]use|agroterror|outbreak"),
    "Deepfakes": (
        "Synthetic or digitally manipulated media, digital replicas or forgeries, impersonation of a person's voice or "
        "likeness by technical means.",
        r"deep ?fakes?|digital (?:replica|forger)|synthetic media|manipulated|digitally altered|forger|impersonat|"
        r"voice clon|likeness|intimate visual depiction|computer-generated"),
    "Data centers and energy for AI": (
        "Data center siting, costs, rules or security, and electricity or water demand and grid load from computing.",
        r"data cent(?:er|re)|datacent|hyperscale|large loads?|electricity demand|load growth|ratepayer"),
    "AI preemption and state laws": (
        "Federal preemption of, or moratoriums on, state laws that regulate AI or technology. Not an ordinary "
        "preemption clause in a bill about something else.",
        r"(?s)(?=.*(?:preempt|moratori|state laws?|states? (?:may|shall) not|no state (?:may|shall)|"
        r"(?:laws?|regulations?) of (?:a|any) state|political subdivision))(?=.*(?:artificial intelligence|"
        r"(?-i:\bA\.?I\.?\b)|algorithm|technolog|automated|models?\b))"),
    "Appropriations language": (
        "Spending bills, continuing resolutions or report language that fund or restrict any of the above.",
        r"appropriation|continuing"),   # checked against the title, not the quote
}
TOPICS = tuple(LABELS)
LABEL_RE = {k: re.compile(v[1], re.I) for k, v in LABELS.items()}
Topic = Literal["AI and frontier models", "AI in government", "Chip and compute export controls",
                "Critical-infrastructure cybersecurity", "Biosecurity and DNA synthesis", "Deepfakes",
                "Data centers and energy for AI", "AI preemption and state laws", "Appropriations language"]
CENTRALITY = ("main subject", "substantial part", "passing mention")


class TopicLabel(BaseModel):
    label: Topic
    confidence: Literal["high", "low"]


class Verdict(BaseModel):
    id: str
    keep: bool
    centrality: Literal["main subject", "substantial part", "passing mention"]
    topics: list[TopicLabel] = Field(default_factory=list)
    quote: str = Field("", description="Exact words copied from one passage of this item, at least one full clause")


class Verdicts(BaseModel):
    verdicts: list[Verdict]


_DEFS = "\n".join(f"- {k}: {v[0]}" for k, v in LABELS.items())
SYSTEM = f"""You screen items from the U.S. Congress for a weekly email on congressional activity that might touch AI safety, read broadly. The topics in scope, and the only labels you may use:
{_DEFS}

Each item is a bill, a committee meeting, or a section of the Congressional Record, shown as passages around words that a keyword screen matched. The screen is deliberately broad, so many items are false hits (a "chip" that is a potato chip, "software" in an unrelated list, "pandemic" in a tax provision, an unrelated "hack").

For each item:
- keep: true if any passage is in scope, even a passing mention. When unsure, keep it.
- centrality: how much of the item is about the in-scope topics.
  "main subject": the item is mainly about them (a cyber incident reporting bill, a hearing on chip export controls, a floor speech about deepfakes).
  "substantial part": a whole title, section or program, or a sustained part of a debate, is in scope inside a broader item (a cybersecurity title in a defense bill).
  "passing mention": one line, a list entry, a definition or a funding line in an item mainly about something else (a data center program listed in a tax bill; "algorithms" in a social media bill about screen time).
- topics: the labels the passages support, most important first, each with confidence "high" or "low". Use a label only as defined above. Empty if keep is false.
- quote: copy, character for character, one sentence or clause from the passages that best shows the first label applies. Do not shorten, paraphrase, join separate passages, or fix typos. If keep is false, leave it empty.

Return one verdict per item id, in the order given."""


def check_labels(labels: list[str], quote: str, title: str) -> tuple[list[str], list[str]]:
    """Keeps the labels the quote supports (Appropriations: the title), in Claude's order.
    Returns (accepted, rejected)."""
    ok, bad = [], []
    for l in labels:
        target = title if l == "Appropriations language" else quote
        (ok if LABEL_RE[l].search(target or "") else bad).append(l)
    return ok, bad


def labels_for(text: str) -> list[str]:
    """Labels the text itself supports, used when the quote supports none of Claude's labels."""
    return [l for l in TOPICS if l != "Appropriations language" and LABEL_RE[l].search(text or "")]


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
        return (len(SYSTEM) + len(prompt)) / 3.2 * PRICE_IN + 3000 * PRICE_OUT

    def add(self, usage) -> None:
        self.calls += 1
        self.tokens_in += usage.input_tokens + (getattr(usage, "cache_read_input_tokens", 0) or 0)
        self.tokens_out += usage.output_tokens
        self.usd += usage.input_tokens * PRICE_IN + usage.output_tokens * PRICE_OUT

    def as_dict(self) -> dict:
        return {"model": MODEL, "calls": self.calls, "input_tokens": self.tokens_in, "output_tokens": self.tokens_out,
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
        model=MODEL, max_tokens=12000, system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "low"}, output_format=Verdicts, **FALLBACK)
    return r


def classify(items: list[dict], cap: float = CAP_USD) -> dict:
    """Sets item["verdict"] = {"status": kept|dropped|unreviewed, "topics", "quote", "quote_from"} on every item."""
    spend = Spend(cap)
    problems = []
    for i in range(0, len(items), BATCH):
        chunk = items[i:i + BATCH]
        prompt = "\n\n".join(item_prompt(x) for x in chunk)
        if spend.usd + spend.estimate(prompt) > cap:
            for x in chunk:
                x["verdict"] = {"status": "unreviewed", "topics": [], "quote": None, "quote_from": None, "centrality": None,
                                "why": f"weekly cap ${cap:.2f} reached"}
            continue
        try:
            r = _call(prompt)
        except Exception as exc:  # noqa: BLE001 - recorded; the items show as not reviewed
            problems.append(f"call failed: {type(exc).__name__}: {exc}")
            for x in chunk:
                x["verdict"] = {"status": "unreviewed", "topics": [], "quote": None, "quote_from": None, "centrality": None,
                                "why": "model call failed"}
            continue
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
                if not accepted:
                    accepted = labels_for(quote)[:2]
                x["verdict"] = {"status": "kept", "topics": accepted, "centrality": v.centrality,
                                "quote": quote, "quote_from": "claude" if ok else "screen", "claude_quote": v.quote,
                                "labels_claude": [f"{t.label} ({t.confidence})" for t in v.topics],
                                "labels_dropped": rejected + low}
        print(f"classified {min(i + BATCH, len(items))}/{len(items)}  spend ${spend.usd:.3f}", file=sys.stderr, flush=True)
    return {"spend": spend.as_dict(), "problems": problems}


if __name__ == "__main__":
    print(json.dumps(Verdicts.model_json_schema(), indent=1))
