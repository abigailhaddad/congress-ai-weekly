# congress-ai-weekly

Two weekly emails for the Federal Data Stories newsletter, sharing one pipeline:

| topic | slug | Buttondown tag | schedule | config |
|---|---|---|---|---|
| AI safety in Congress | `congress-ai` | AI safety in Congress | Tuesdays 21:00 UTC | `src/congress_ai/topics/ai.py` |
| Federal hiring in Congress | `congress-hiring` | Federal hiring in Congress | Wednesdays 21:00 UTC | `src/congress_ai/topics/hiring.py` |

Each topic has a screen file (`src/congress_ai/topics/<name>.py`: keyword screen `GROUPS`, exploration terms `BROAD`) and
a settings file (`config/<slug>.yaml`: Buttondown tag, schedule, model, effort, weekly cap, the prompt and its wording,
the closed label set with definitions and the regex each label's quote must match, and the lead rules). Everything else
is shared.
State, logs and lists are per topic: `state/<slug>.json`, `exploration/<slug>/`, `lists/<slug>/`, `posts/<slug>/`.

The AI topic is a weekly email on what happened in Congress that might touch AI safety, read broadly: AI and frontier models, AI in government and federal IT, chip and compute export controls, critical-infrastructure cybersecurity (including cyber incident reporting), biosecurity and DNA synthesis, deepfakes, data centers and energy, preemption of state laws, and related appropriations language. It is the "AI safety in Congress" topic of the Federal Data Stories newsletter (data-stories.abigailhaddad.com/congress-ai/).

## How it works

1. **Fetch** the week (Monday–Sunday, Eastern): bills with an action dated in the week and bill text GovInfo published in it (`src/congress_ai/week.py`), committee meetings held in it, and every Congressional Record section for those days.
2. **Screen** with the patterns in the topic file ([`topics/ai.py`](src/congress_ai/topics/ai.py), [`topics/hiring.py`](src/congress_ai/topics/hiring.py)): one readable list per group. They are built from topics rather than AI words, so a CIRCIA hearing or a chip export-control bill passes without saying "artificial intelligence".
3. **Classify**: Claude (`claude-opus-5-5`, structured outputs, effort low) reads the passages around each hit and returns keep/drop, centrality (main subject, substantial part, passing mention), topic labels from the topic's closed list with a confidence each, and a quote. Code drops low-confidence labels and any label the quote doesn't support (`classify.py`). Code checks each quote appears word for word in the source. The spend is capped per run.
4. **Render** (`render.py`): code writes every bill number, title, sponsor, date, action, committee, speaker and link. Items are ordered main subject first, then by the week's most significant action (law, passage, committee action, hearing, new bill, floor), then the topic's label priority. The opening line is the most significant main-subject item (for hiring, also a hiring-authority section inside a big bill). Bills show at most two action lines; passing mentions go to a one-line "Also mentioned" section; everything kept is in `lists/<slug>/<week>.md`, linked from the email.

**Exploration.** Each week `explore.py` also samples, with a seed fixed by the week, up to 25 items that miss the screen but hit the topic's looser `BROAD` list, plus up to 8 that hit nothing (a control). Claude classifies them within the same cost cap (reported separately). All are logged to `exploration/<slug>/log.csv`; in-scope quotes from every kept item go to `exploration/<slug>/inscope.csv`. At most two explored items judged in scope go in the email, ranked like any other item and never the lead; the full list and the log mark them. When a looser term has at least 3 in-scope items and a 30% in-scope rate over the last 8 weeks, or a word or phrase recurs in in-scope quotes without matching any pattern, the scheduled run opens or updates a GitHub issue labelled `screen-proposal-<slug>` with the evidence. Nothing edits the screen automatically; terms listed in `exploration/<slug>/declined.txt` are never proposed again.

`state/<slug>.json` remembers bill text versions already screened and bills already reported, so text GovInfo publishes late shows up once under "Found this week, dated earlier".

## Running

```bash
pip install -e ".[test]" && pytest -q
export CONGRESS_API_KEY=...      # api.data.gov key; GovInfo uses the same key
export ANTHROPIC_API_KEY=...
congress-ai --topic congress-ai --week 2026-11-16 --mode dry-run --out out/   # or --topic congress-hiring
```

Modes: `dry-run` writes `out/<week>.md` (the email), `<week>.json` (counts, spend, problems) and `<week>.items.json` (every screened item with Claude's verdict). `draft` saves a Buttondown draft; add `--example --preview-to you@example.com` for a labelled test copy. `send` sends to subscribers with the "AI safety in Congress" tag.

The workflow runs Tuesdays 21:00 UTC. A scheduled run sends only when the repository variable `SEND_ENABLED` is `true`; otherwise it saves a draft.

## Checks

- `tests/test_recall.py`: known in-scope items from the 119th Congress that use no AI words must pass the screen with the AI group removed. `checks/build_recall_set.py` builds the fixtures.
- `checks/recall_week.py`: for a finished week, runs GovInfo full-text searches independently of the pipeline and lists anything they find that the email doesn't have.
