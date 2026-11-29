"""All of the email's words are in yaml: each topic's name (its Buttondown tag) only in config/<slug>.yaml, the words
both topics share in config/text.yaml. None is typed into the code too, and every entry is used."""
import ast
import re
from pathlib import Path

import yaml

from congress_ai import topics

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "congress_ai"
CODE = {p: p.read_text(encoding="utf-8") for p in SRC.rglob("*.py")}
TEXT_YAML = (ROOT / "config" / "text.yaml").read_text(encoding="utf-8")


def code_strings(text: str) -> list[str]:
    """Every string written in the code, except docstrings (they describe the output) and regular expressions given
    to re (they match the sources' text, not the email's)."""
    tree = ast.parse(text)
    skip = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body
            and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and getattr(n.func.value, "id", None) == "re":
            skip |= {id(c) for a in n.args[:1] for c in ast.walk(a)}
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip]


def leaves(d: dict, path=()):
    for k, v in d.items():
        if isinstance(v, dict):
            yield from leaves(v, path + (k,))
        else:
            yield path + (k,), v


def test_topic_name_is_only_in_its_config():
    for slug in topics.MODULES:
        t = topics.get(slug)
        for name in (t.NAME, t.TAG, *t.FORMER_TAGS):
            assert name not in TEXT_YAML
            for p, text in CODE.items():
                assert name not in text, f"{p.name} names the topic {name!r}; it belongs only in config/{slug}.yaml"


def test_readers_see_the_name_and_buttondown_gets_the_tag():
    # the tag ("AI news") is for Buttondown and the hub's posts/ front matter; subject lines and headings
    # keep the readable name ("AI news in Congress")
    import datetime as dt
    from congress_ai import render
    start = dt.date(2026, 11, 16)
    try:
        for slug in topics.MODULES:
            t = topics.use(slug)
            assert t.NAME != t.TAG
            s = render.subject(start)
            assert s.startswith(t.NAME + ": ") and not s.startswith(t.TAG + ": ")
            wk = {"bills": [], "meetings": [], "record": []}
            head = render.full_list(start, wk).splitlines()[0]
            assert head.startswith("# " + t.NAME + ": ")
    finally:
        topics.use("congress-ai")


def test_hub_posts_carry_their_topic_tag():
    # the hub build fails when a post's topic is not its topic's Buttondown tag
    for slug in topics.MODULES:
        for p in sorted((ROOT / "posts" / slug).glob("*.md")):
            front = yaml.safe_load(p.read_text(encoding="utf-8").split("---\n", 2)[1])
            assert front["topic"] == topics.get(slug).TAG, p
            assert front["slug"] == slug


def test_every_text_key_is_used():
    code = "\n".join(CODE.values())
    for path, _ in leaves(topics.TEXT):
        if path[0] == "chambers":                 # looked up by GovInfo's chamber code
            continue
        assert re.search(rf"""\[["']{path[-1]}["']\]""", code), f"config/text.yaml {'.'.join(path)} is not used"


def test_no_text_typed_into_code():
    # classify.py writes Claude's input ("Congressional Record section: ..."), not the email: left out
    strings = {p.name: code_strings(t) for p, t in CODE.items() if p.name != "classify.py"}
    for path, v in leaves(topics.TEXT):
        for seg in [s.strip() for s in re.split(r"\{[^}]*\}", str(v)) if len(s.split()) >= 2]:
            for name, ss in strings.items():
                assert not any(seg[:40] in s for s in ss), f"{name} repeats config/text.yaml {'.'.join(path)}: {seg[:40]!r}"


def test_text_yaml_loads_as_read():
    assert topics.TEXT == yaml.safe_load(TEXT_YAML)
