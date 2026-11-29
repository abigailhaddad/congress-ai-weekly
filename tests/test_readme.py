"""The README stays short and free of facts that drift (model ids, dollar amounts, numbers), and links the site."""
import re
from pathlib import Path

README = (Path(__file__).resolve().parents[1] / "README.md").read_text()


def prose(text: str) -> str:
    text = re.sub(r"```.*?```", "", text, flags=re.S)        # code blocks may hold commands
    return re.sub(r"\]\([^)]*\)", "]", text)                 # link targets may hold anything


def test_readme_has_nothing_that_drifts():
    p = prose(README)
    assert "claude-" not in README
    assert not re.search(r"\$\s?\d", p)
    assert not re.search(r"\d", p), re.findall(r".{20}\d.{20}", p)


def test_readme_links_the_site_pages():
    for slug in ("congress-ai", "congress-workforce"):
        assert f"https://data-stories.abigailhaddad.com/{slug}/" in README
        assert f"https://data-stories.abigailhaddad.com/{slug}/#how" in README
    assert "huggingface.co" not in README   # this repo has no dataset


def test_readme_links_the_topics_not_yet_sent():
    # not on the hub until launched: the README links their methods page, screen and settings in this repo
    for slug, screen in (("congress-permitting", "permitting"), ("congress-nuclear", "nuclear")):
        assert f"/methods/{slug}.md" in README and f"/config/{slug}.yaml" in README
        assert f"/src/congress_ai/topics/{screen}.py" in README
        assert f"https://data-stories.abigailhaddad.com/{slug}/" not in README
