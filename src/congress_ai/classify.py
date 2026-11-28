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

TOPICS = ("AI and frontier models", "AI in government", "Chip and compute export controls",
          "Critical-infrastructure cybersecurity", "Biosecurity and DNA synthesis", "Deepfakes",
          "Data centers and energy for AI", "AI preemption and state laws", "Appropriations language")
Topic = Literal["AI and frontier models", "AI in government", "Chip and compute export controls",
                "Critical-infrastructure cybersecurity", "Biosecurity and DNA synthesis", "Deepfakes",
                "Data centers and energy for AI", "AI preemption and state laws", "Appropriations language"]


class Verdict(BaseModel):
    id: str
    keep: bool
    topics: list[Topic] = Field(default_factory=list)
    quote: str = Field("", description="Exact words copied from one passage of this item, at least one full clause")


class Verdicts(BaseModel):
    verdicts: list[Verdict]


SYSTEM = """You screen items from the U.S. Congress for a weekly email on congressional activity that might touch AI safety, read broadly. In scope:
- AI and frontier models (development, evaluation, liability, chatbots, algorithms making decisions about people)
- AI in government (agency use and acquisition of AI, and federal IT modernization, cloud, software and data systems that AI runs on)
- Chip and compute export controls (semiconductors, advanced computing, the Bureau of Industry and Security, foreign-adversary technology)
- Critical-infrastructure cybersecurity (CISA, cyber incident reporting such as CIRCIA, ransomware, attacks on networks, grid and water systems)
- Biosecurity and DNA synthesis (pathogens, biological weapons, gene synthesis screening, biodefense, pandemic preparedness)
- Deepfakes (synthetic or manipulated media, digital replicas, impersonation by technical means)
- Data centers and energy for AI (data center siting, electricity demand and grid load from computing)
- AI preemption and state laws (federal preemption of or moratoriums on state AI or technology laws)
- Appropriations language (spending bills or report language that funds or restricts any of the above)

Each item is a bill, a committee meeting, or a section of the Congressional Record, shown as passages around words that a keyword screen matched. The screen is deliberately broad, so many items are false hits (a "chip" that is a potato chip, "software" in an unrelated list, "pandemic" in a tax provision, an unrelated "hack").

For each item:
- keep: true if the item itself does something in scope or a member discusses something in scope. When unsure, keep it: a miss is worse than an extra item. Keep a large bill (such as an authorization or appropriations act) if any passage is in scope.
- topics: every topic from the list that the passages support. Empty if keep is false.
- quote: copy, character for character, one sentence or clause from the passages that best shows why the item is in scope. Do not shorten, paraphrase, join separate passages, or fix typos. If keep is false, leave it empty.

Return one verdict per item id, in the order given."""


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
                x["verdict"] = {"status": "unreviewed", "topics": [], "quote": None, "quote_from": None,
                                "why": f"weekly cap ${cap:.2f} reached"}
            continue
        try:
            r = _call(prompt)
        except Exception as exc:  # noqa: BLE001 - recorded; the items show as not reviewed
            problems.append(f"call failed: {type(exc).__name__}: {exc}")
            for x in chunk:
                x["verdict"] = {"status": "unreviewed", "topics": [], "quote": None, "quote_from": None,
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
                x["verdict"] = {"status": "unreviewed", "topics": [], "quote": None, "quote_from": None,
                                "why": "no verdict returned for this item"}
            elif not v.keep:
                x["verdict"] = {"status": "dropped", "topics": [], "quote": v.quote or None, "quote_from": None}
            else:
                ok = quote_ok(v.quote, x["source"])
                if not ok:
                    problems.append(f"{x['id']}: quote not found in source, used the screen passage: {v.quote[:80]!r}")
                x["verdict"] = {"status": "kept", "topics": list(dict.fromkeys(v.topics)) or [],
                                "quote": norm(v.quote).strip(" \"'…") if ok else fallback_quote(x),
                                "quote_from": "claude" if ok else "screen", "claude_quote": v.quote}
        print(f"classified {min(i + BATCH, len(items))}/{len(items)}  spend ${spend.usd:.3f}", file=sys.stderr, flush=True)
    return {"spend": spend.as_dict(), "problems": problems}


if __name__ == "__main__":
    print(json.dumps(Verdicts.model_json_schema(), indent=1))
