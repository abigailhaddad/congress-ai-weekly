# congress-ai-weekly

A weekly email on what happened in Congress that might touch AI safety, read broadly: AI and frontier models, AI in government and federal IT, chip and compute export controls, critical-infrastructure cybersecurity (including cyber incident reporting), biosecurity and DNA synthesis, deepfakes, data centers and energy, preemption of state laws, and related appropriations language. It is the "AI safety in Congress" topic of the Federal Data Stories newsletter (data-stories.abigailhaddad.com/congress-ai/).

## How it works

1. **Fetch** the week (Monday–Sunday, Eastern): bills with an action dated in the week and bill text GovInfo published in it (`src/congress_ai/week.py`), committee meetings held in it, and every Congressional Record section for those days.
2. **Screen** with the patterns in [`src/congress_ai/patterns.py`](src/congress_ai/patterns.py): one readable list per topic group. They are built from topics rather than AI words, so a CIRCIA hearing or a chip export-control bill passes without saying "artificial intelligence".
3. **Classify**: Claude (`claude-opus-5-5`, structured outputs, effort low) reads the passages around each hit and returns keep/drop, topic labels from a fixed list, and a quote (`classify.py`). Code checks each quote appears word for word in the source. The spend is capped per run.
4. **Render** (`render.py`): code writes every bill number, title, sponsor, date, action, committee, speaker and link. The opening line is picked by code: a bill that became law, then passage, then committee action, then a hearing, then a new bill, then a floor mention.

**Exploration.** Each week `explore.py` also samples, with a seed fixed by the week, up to 25 items that miss the screen but hit the looser `BROAD` list in `patterns.py`, plus up to 8 that hit nothing (a control). Claude classifies them within the same cost cap (reported separately). All are logged to `exploration/log.csv`; in-scope quotes from every kept item go to `exploration/inscope.csv`. At most two explored items judged in scope go in the email, marked "found outside the usual search". When a looser term has at least 3 in-scope items and a 30% in-scope rate over the last 8 weeks, or a word or phrase recurs in in-scope quotes without matching any pattern, the scheduled run opens or updates a GitHub issue labelled `screen-proposal` with the evidence. Nothing edits the screen automatically; terms listed in `exploration/declined.txt` are never proposed again.

`state/state.json` remembers bill text versions already screened and bills already reported, so text GovInfo publishes late shows up once under "Found this week, dated earlier".

## Running

```bash
pip install -e ".[test]" && pytest -q
export CONGRESS_API_KEY=...      # api.data.gov key; GovInfo uses the same key
export ANTHROPIC_API_KEY=...
congress-ai --week 2026-11-16 --mode dry-run --out out/
```

Modes: `dry-run` writes `out/<week>.md` (the email), `<week>.json` (counts, spend, problems) and `<week>.items.json` (every screened item with Claude's verdict). `draft` saves a Buttondown draft; add `--example --preview-to you@example.com` for a labelled test copy. `send` sends to subscribers with the "AI safety in Congress" tag.

The workflow runs Tuesdays 21:00 UTC. A scheduled run sends only when the repository variable `SEND_ENABLED` is `true`; otherwise it saves a draft.

## Checks

- `tests/test_recall.py`: known in-scope items from the 119th Congress that use no AI words must pass the screen with the AI group removed. `checks/build_recall_set.py` builds the fixtures.
- `checks/recall_week.py`: for a finished week, runs GovInfo full-text searches independently of the pipeline and lists anything they find that the email doesn't have.
