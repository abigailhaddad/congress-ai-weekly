"""All of the email's words are in yaml: each topic's name (its Buttondown tag) only in config/<slug>.yaml, the words
both topics share in config/text.yaml. None is typed into the code too, and every entry is used."""
from pathlib import Path

import yaml
from topic_mail import checks

from congress_ai import topics

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "congress_ai"
CODE = sorted(SRC.rglob("*.py"))
SOURCE = {p: p.read_text(encoding="utf-8") for p in CODE}
TEXT_YAML = (ROOT / "config" / "text.yaml").read_text(encoding="utf-8")


def test_topic_name_is_only_in_its_config():
    for slug in topics.MODULES:
        t = topics.get(slug)
        for name in (t.NAME, t.TAG, *t.FORMER_TAGS):
            assert name not in TEXT_YAML
            for p, text in SOURCE.items():
                assert name not in text, f"{p.name} names the topic {name!r}; it belongs only in config/{slug}.yaml"


# a tag only this email sends to can be the readable name itself ("Transparency, ethics and congressional capacity" is
# already about Congress)
NAME_IS_TAG = {"congress-transparency"}


def test_readers_see_the_name_and_buttondown_gets_the_tag():
    # the tag ("AI news") is for Buttondown and the hub's posts/ front matter; subject lines and headings
    # keep the readable name ("AI news in Congress")
    import datetime as dt
    from congress_ai import render
    start = dt.date(2026, 11, 16)
    try:
        for slug in topics.MODULES:
            t = topics.use(slug)
            wk = {"bills": [], "meetings": [], "record": []}
            s, how = render.subject(start, wk, use_model=False)
            assert s == t.NAME and how["top"] is None          # no top item: the readable name alone
            if slug not in NAME_IS_TAG:
                assert t.NAME != t.TAG
            head = render.full_list(start, wk).splitlines()[0]
            assert head.startswith("# " + t.NAME + ": ")
    finally:
        topics.use("congress-ai")


def test_hub_posts_carry_their_topic_tag():
    # the hub build fails when a post's topic is not its topic's Buttondown tag (and on the rest of its contract)
    assert not checks.post_problems(ROOT, {slug: topics.get(slug).TAG for slug in topics.MODULES})


def test_every_text_key_is_used():
    # chambers: looked up by GovInfo's chamber code; gerunds: looked up by a speech summary's first word
    assert not checks.unused_text_keys(topics.TEXT, CODE, skip=("chambers", "gerunds", "shell_titles"))   # shell_titles: its keys are Record headings


def test_no_text_typed_into_code():
    # classify.py writes Claude's input ("Congressional Record section: ..."), not the email: left out (grouped_prompts.py likewise)
    assert not checks.text_in_code_problems(topics.TEXT, [p for p in CODE if p.name not in ("classify.py", "grouped_prompts.py")])


def test_text_yaml_loads_as_read():
    assert topics.TEXT == yaml.safe_load(TEXT_YAML)
