"""The README stays short and free of facts that drift (model ids, dollar amounts, numbers), and links the site."""
from pathlib import Path

from topic_mail import checks

README_PATH = Path(__file__).resolve().parents[1] / "README.md"
README = README_PATH.read_text()


SITE = "https://data-stories.abigailhaddad.com"
HUB = [f"{SITE}/{slug}/" for slug in ("congress-ai", "congress-workforce", "congress-transparency")]


def test_readme_house_rules():
    # nothing that drifts (model ids, dollar amounts, numbers) and links each launched topic's page and methods
    assert not checks.readme_problems(README_PATH, must_link=HUB + [u + "#how" for u in HUB])


def test_readme_has_no_dataset_link():
    assert "huggingface.co" not in README   # this repo has no dataset


def test_readme_links_the_topics_not_yet_sent():
    # not on the hub until launched: the README links their methods page, screen and settings in this repo
    for slug, screen in (("congress-permitting", "permitting"), ("congress-nuclear", "nuclear")):
        assert f"/methods/{slug}.md" in README and f"/config/{slug}.yaml" in README
        assert f"/src/congress_ai/topics/{screen}.py" in README
        assert f"https://data-stories.abigailhaddad.com/{slug}/" not in README


def test_readme_links_the_merged_transparency_topic():
    # transparency, ethics and congressional capacity: one email (the capacity topic was folded in on Nov 30, 2026)
    assert "/methods/congress-transparency.md" in README and "/config/congress-transparency.yaml" in README
    assert "/src/congress_ai/topics/transparency.py" in README
    assert "capacity.py" not in README and "congress-capacity" not in README
