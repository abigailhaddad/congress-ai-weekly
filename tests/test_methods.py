"""Methods pages stay short and never hard-code what changes: model ids, dollar amounts, counts, or patterns
copied from the keyword screen. They link to the settings file and the screen file instead."""
import re
from pathlib import Path

import pytest
from topic_mail import checks

from congress_ai import topics

ROOT = Path(__file__).resolve().parents[1]


def prose(text: str) -> str:
    return re.sub(r"\]\([^)]*\)", "]", text)   # link targets are allowed to contain anything


@pytest.mark.parametrize("slug", ["congress-ai", "congress-workforce", "congress-permitting", "congress-nuclear",
                                  "congress-transparency"])
def test_methods_page_hard_codes_nothing_that_changes(slug):
    t = topics.get(slug)
    raw = (ROOT / "methods" / f"{slug}.md").read_text()
    text = prose(raw)
    assert not re.search(r"claude-[a-z0-9-]+|\b(?:opus|sonnet|haiku|fable)\b", text, re.I), "model name"
    assert not checks.methods_problems(raw)                    # no model id, dollar amount or number outside links
    pats = [p for ps in t.GROUPS.values() for p in ps] + list(t.BROAD.values())
    regexes = [p for p in pats if re.search(r"[\\()?|\[\]*+{}]", p)]
    for p in regexes:
        assert p not in raw, f"screen pattern pasted: {p}"
    plain_hits = [p for p in pats if p not in regexes and p.lower() in raw.lower()]
    assert len(plain_hits) <= 5, f"looks like a pasted term list: {plain_hits}"   # topic words in prose are fine
    assert not re.search(r"\\b|\(\?[:i-]|\\w", raw), "regex syntax"
    assert f"config/{slug}.yaml" in raw and f"src/congress_ai/topics/" in raw and f"lists/{slug}" in raw
    assert "src/congress_ai/crs.py" in raw and "src/congress_ai/cbo.py" in raw   # one bullet per step, linking its file
    extra = {"congress-transparency": ["- GAO legal decisions", "- Ethics committees", "- Legislative branch offices"]}.get(slug, [])   # sources: in its yaml
    assert len(text.split()) < 120 + 20 * len(extra)                     # each source of the topic's own adds one short bullet
    lines = [l for l in raw.strip().splitlines() if l.strip()]
    assert not lines[0].startswith("-") and all(l.startswith("- ") for l in lines[1:])   # one sentence, then bullets
    assert [l.split(":")[0] for l in lines[1:]] == ["- Data", "- Keyword screen", "- Claude", "- Checks",
                                              "- CRS reports", "- CBO estimates", *extra, "- Full lists"]
    for step, f in (("- GAO legal decisions", "src/congress_ai/gao.py"), ("- Ethics committees", "src/congress_ai/ethics.py"),
                    ("- Legislative branch offices", "src/congress_ai/pages.py")):
        assert (f in raw) == (step in extra)


@pytest.mark.parametrize("slug", ["congress-ai", "congress-workforce", "congress-permitting", "congress-nuclear",
                                  "congress-transparency"])
def test_config_loads_and_fills_the_prompt(slug):
    from congress_ai import classify
    topics.use(slug)
    try:
        p = classify.system_prompt()
        assert not re.search(r"\{(scope|labels|false_hits|keep_rule|centrality_examples|summary_focus|quote_rule|"
                             r"several_speakers_note)\}", p)
        assert f'marked "{topics.active().SEVERAL_SPEAKERS_NOTE}"' in p
        t = topics.active()
        assert set(t.LABEL_PRIORITY) == set(t.LABELS) and t.MODEL and t.CAP_USD > 0
    finally:
        topics.use("congress-ai")
