"""Claude reads the screened items and says which to keep, under which topics, with a quote.

Model and effort from config/<slug>.yaml; structured outputs (Pydantic), server-side refusal fallback on.
Claude writes no prose that reaches the email: only a keep/drop decision, topic labels from a fixed
list, and a quote, which code checks appears word for word in the item's source before it is used.

Spend is capped per run (cap_usd_per_week in config/<slug>.yaml, override with --cap). Before each call the cost is estimated from
the prompt length, and after it the real cost is added up. If the next call would pass the cap, or the calls so far
have passed it, SpendCapReached is raised: the run stops before anything is drafted or sent and fails, so the
workflow's failure alert fires (Abigail, Dec 1, 2026: no partial email when the cap is hit). The caps are set
well above any week's real spend, so hitting one means something is wrong.
"""
from __future__ import annotations

import json
import re
import sys
from typing import Literal

from pydantic import Field, create_model

from congress_common.checks import (EXPANSIONS, MIN_QUOTE, SMALL, UNNAMED, check_summary, norm,  # noqa: F401
                                    quote_ok)

from .topics import active

# USD per token by model (Nov 2026). The model itself is set per topic in config/<slug>.yaml.
PRICES = {"claude-opus-5-5": (4.00 / 1e6, 20.00 / 1e6)}
FALLBACK = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}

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
                           centrality_examples=t.CENTRALITY_EXAMPLES, summary_focus=t.SUMMARY_FOCUS, quote_rule=t.QUOTE_RULE,
                           several_speakers_note=t.SEVERAL_SPEAKERS_NOTE)


def check_labels(labels: list[str], quote: str, title: str, context: str = "") -> tuple[list[str], list[str]]:
    """Keeps the labels the quote supports (Appropriations: the title), in Claude's order. context is read with the
    quote (label_context): an ethics committee's name, since a quote such as "the Committee released the attached
    Report regarding allegations relating to Representative ..." never says "ethics"; a GAO decision's title.
    Returns (accepted, rejected)."""
    rx = active().label_re
    ok, bad = [], []
    for l in labels:
        target = title if l == "Appropriations language" else (quote + (" " + context if context else ""))
        (ok if rx[l].search(target or "") else bad).append(l)
    return ok, bad


def fallback_quote(item: dict) -> str:
    """When Claude's quote fails the check: the sentence around the first screen hit, cut from the source."""
    p = item["passages"][0]["text"] if item.get("passages") else item.get("title", "")
    return p if len(p) <= 320 else p[:317].rsplit(" ", 1)[0] + "…"


def kind_head(item: dict) -> str:
    """What the item is, as Claude is told it."""
    return {"bill": "Bill", "meeting": "Committee meeting", "record": "Congressional Record section",
            "crs": "CRS report", "gao": "GAO legal decision",
            "pages": {"aoc": "Architect of the Capitol notice", "cdtf": "Congressional Data Task Force event",
                      "sdem": "Senate Democratic Leader press release",
                      "occ": "Office of Congressional Conduct press advisory", "uscp": "U.S. Capitol Police press release", "ocwr": "Office of Congressional Workplace Rights post",
                      "cha": "House Administration modernization reports page"}.get(item.get("chamber")) or (item.get("label", "") + " press release"),
            "ethics": {"house": "House Ethics Committee release", "senate": "Senate Ethics Committee release"}.get(item.get("chamber"), "")}[item["kind"]]


def label_context(item: dict) -> str:
    """Read with the quote in the label check (check_labels): who published an ethics committee release, and a GAO
    decision's own title, since its quote can only come from the first 150 or so characters of GAO's summary
    (B-338606, Nov 24, 2026: the quote never named the Congressional Review Act, its title does)."""
    if item["kind"] == "ethics":
        return kind_head(item)
    if item["kind"] == "gao":
        return kind_head(item) + ": " + (item.get("title") or "")
    return ""


def item_prompt(item: dict) -> str:
    head_ = kind_head(item)
    lines = [f'<item id="{item["id"]}">', f"{head_}: {item.get('title') or ''}"]
    if item.get("several_speakers"):
        lines.append(active().SEVERAL_SPEAKERS_NOTE)    # run.mark_several_speakers
    if item.get("renamed_on_floor"):
        lines.append("Only this title, from the House floor schedule, is known: the bill number is being used for new "
                     "text that is not given here. Judge from the title alone.")
    elif item.get("renamed"):
        lines.append("Only this title, from Congress.gov, is known: the bill number now carries new text that is not "
                     "given here. Judge from the title alone.")
    if item["kind"] == "meeting" and item.get("committees"):
        lines.append("Committee: " + "; ".join(str(c) for c in item["committees"] if c))
    for i, p in enumerate(item.get("passages") or [], 1):
        lines.append(f"[{i}] {p['text']}")
    lines.append("</item>")
    return "\n".join(lines)


class SpendCapReached(RuntimeError):
    """The run's Claude spend cap (cap_usd_per_week or --cap) was reached or would be passed by the next call."""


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
        if self.usd > self.cap:
            raise SpendCapReached(f"Claude spend ${self.usd:.2f} passed the run's cap ${self.cap:.2f} "
                                  f"after {self.calls} calls")

    def check(self, prompt: str) -> None:
        """Raise SpendCapReached if the call for this prompt could take the run past its cap (the estimate refuses
        up front; add() checks the running tally)."""
        est = self.estimate(prompt)
        if self.usd + est > self.cap:
            raise SpendCapReached(f"the next call (estimated ${est:.2f}) would take Claude spend from ${self.usd:.2f} "
                                  f"past the run's cap ${self.cap:.2f}")

    def as_dict(self) -> dict:
        return {"model": active().MODEL, "calls": self.calls, "input_tokens": self.tokens_in, "output_tokens": self.tokens_out,
                "usd": round(self.usd, 4), "cap_usd": self.cap}


_client = None


def client():
    global _client
    if _client is None:
        from topic_mail import anthropic_client  # retries overload and rate limits for minutes before a call counts as failed
        _client = anthropic_client()
    return _client


def _call(prompt: str):
    r = client().beta.messages.parse(
        model=active().MODEL, max_tokens=12000, system=system_prompt(),
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": active().EFFORT}, output_format=verdicts_model(), **FALLBACK)
    return r


def classify(items: list[dict], cap: float | None = None, llm=None) -> dict:
    """Sets item["verdict"] = {"status": kept|dropped|unreviewed, "topics", "quote", "quote_from"} on every item.
    llm: the run's topic_mail.LLMCheck (rule of 2026-12-05). Holds the send (llm.failed): a call that raises after its
    retries, a description retry that raises. Counts toward the item share only (llm.refused; held only when more than
    half of the items fail): an item with no verdict after it was asked again, a description retry the model declined
    or skipped an item of; those items are listed as not reviewed. llm.items gets len(items). Not recorded: a quote,
    label or description the checks turn down (that is the checks working)."""
    cap = active().CAP_USD if cap is None else cap
    if llm is not None:
        llm.items(len(items))
    spend = Spend(cap)
    problems = []
    batch = active().BATCH

    def run(chunk: list[dict]) -> None:
        prompt = "\n\n".join(item_prompt(x) for x in chunk)
        spend.check(prompt)
        try:
            r = _call(prompt)
        except Exception as exc:  # noqa: BLE001 - recorded; the items show as not reviewed, and a send is held
            problems.append(f"call failed: {type(exc).__name__}: {exc}")
            if llm is not None:
                llm.failed(f"classify {len(chunk)} item(s) ({chunk[0]['id']}...)", exc)
            for x in chunk:
                x["verdict"] = {"status": "unreviewed", "topics": [], "quote": None, "quote_from": None, "centrality": None,
                                "why": "model call failed"}
            return
        spend.add(r.usage)
        if llm is not None:
            llm.ok()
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
                accepted, rejected = check_labels(high, quote, x.get("title") or "", label_context(x))
                if not accepted:   # no high-confidence label the quote supports: try Claude's low-confidence ones
                    accepted, _ = check_labels(low, quote, x.get("title") or "", label_context(x))
                checked_on_title = False
                if not accepted and x["kind"] == "bill" and active().LABEL_CHECK_TITLE:
                    # label_check_title (config/<slug>.yaml): a bill whose quote supports none of Claude's labels is checked
                    # against its title ("Stop Insider Trading Act", H.R. 11142, Nov 24, 2026, quoted on its fee rule)
                    accepted, _ = check_labels(high, x.get("title") or "", x.get("title") or "")
                    checked_on_title = bool(accepted)
                centrality = v.centrality
                if centrality == "passing mention" and set(accepted) & set(active().PROMOTE_LABELS):
                    centrality = "substantial part"          # e.g. anything about the CHIPS Act (topics/ai.py)
                x["verdict"] = {"status": "kept", "topics": accepted, "centrality": centrality,
                                "centrality_claude": v.centrality,
                                "quote": quote, "quote_from": "claude" if ok else "screen", "claude_quote": v.quote,
                                "labels_claude": [f"{t.label} ({t.confidence})" for t in v.topics],
                                "labels_dropped": rejected + low,
                                "summary_claude": v.what_it_does}
                if checked_on_title:
                    x["verdict"]["labels_checked_on"] = "title"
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
    if llm is not None:
        for x in items:
            if x.get("verdict", {}).get("why") == "no verdict returned for this item":   # still, after asking again
                llm.refused(f"classify {x['id']}", "no verdict returned, after asking again")
    retry = retry_descriptions([x for x in items if x.get("verdict", {}).get("summary_problem")], spend, problems,
                               llm=llm)
    return {"spend": spend.as_dict(), "problems": problems, "description_retry": retry}


def retry_item_prompt(x: dict) -> str:
    """The item again, with the opening of its text (where bills name their agency or program) and the reason
    the first description failed."""
    from .screen import HEAD
    head = re.sub(r"\s+", " ", x["source"][:HEAD]).strip()
    return (item_prompt(x).replace("</item>", "") + f"\n[opening of the text] {head}\n"
            f"Your what_it_does was rejected: {x['verdict']['summary_problem']}. "
            f"Previous attempt: {x['verdict'].get('summary_claude')!r}\n</item>")


def retry_descriptions(failed: list[dict], spend: "Spend", problems: list[str], again: bool = True, llm=None) -> dict:
    """One retry for items whose description failed a check, telling Claude exactly what failed. Only the
    description is taken from the retry; keep, labels and quote stay from the first answer. A retry that fails
    only on the word limit gets one more (again): asked to name a law, Claude often runs past 25 words (CRS R49492,
    Nov 23, 2026: 30 words, and the report dropped out of the permitting email). An item that still fails keeps no
    description (one line under Also mentioned)."""
    out = {"retried": len(failed), "fixed": 0, "still_failed": 0}
    too_long = []
    batch = active().BATCH
    for i in range(0, len(failed), batch):
        chunk = failed[i:i + batch]
        prompt = ("These items were classified already. Return a verdict for each with a corrected what_it_does; "
                  "the other fields may repeat your earlier answer.\n\n" + "\n\n".join(retry_item_prompt(x) for x in chunk))
        got = {}
        answered = False
        spend.check(prompt)
        try:
            r = _call(prompt)
        except Exception as exc:  # noqa: BLE001 - the descriptions are dropped (drafts); llm holds a send
            problems.append(f"description retry failed: {type(exc).__name__}: {exc}")
            if llm is not None:
                llm.failed(f"description retry, {len(chunk)} item(s) ({chunk[0]['id']}...)", exc)
        else:
            spend.add(r.usage)
            if r.stop_reason != "refusal" and r.parsed_output is not None:
                got = {v.id: v for v in r.parsed_output.verdicts}
                answered = True
                if llm is not None:
                    llm.ok()
            else:
                problems.append(f"description retry: no usable answer (stop_reason={r.stop_reason})")
                if llm is not None:      # the call worked; the model declined: each item counts once, as refused
                    for x in chunk:
                        llm.refused(f"description retry {x['id']}", f"no usable answer (stop_reason={r.stop_reason})")
        for x in chunk:
            v = got.get(x["id"])
            if v is None and answered and llm is not None:
                llm.refused(f"description retry {x['id']}", "no answer for this item")
            first = x["verdict"].pop("summary_problem")
            if v is not None:
                ok_s, why_s = check_summary(v.what_it_does, x["source"], x.get("title") or "", x["kind"])
            else:
                ok_s, why_s = False, "no retry answer"
            x["verdict"]["summary_retry"] = v.what_it_does if v is not None else None
            if ok_s:
                x["verdict"]["summary"] = v.what_it_does.strip()
                out["fixed"] += 1
            elif again and v is not None and re.fullmatch(r"\d+ words, max \d+", why_s):
                x["verdict"]["summary_problem"] = why_s       # asked once more, with the reason
                x["verdict"]["summary_claude"] = v.what_it_does
                too_long.append(x)
            else:
                out["still_failed"] += 1
                problems.append(f"{x['id']}: description dropped after retry ({first}; then {why_s})")
    if too_long:
        r = retry_descriptions(too_long, spend, problems, again=False, llm=llm)
        out["fixed"] += r["fixed"]
        out["still_failed"] += r["still_failed"]
        out["retried_for_length"] = len(too_long)
    return out


if __name__ == "__main__":
    print(json.dumps(verdicts_model().model_json_schema(), indent=1))
