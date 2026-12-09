# v3: the reader-requested grouped layout, produced without hand edits

Goal (the reader's request): elevate priority items and group by subject. What is scheduled on the floor or in committee
comes first, then what Congress did, then everything else, with one entry per subject that opens with a bold topic
phrase, then the bill's bold-italic title, number, sponsor and what it would do.

## Method (`v3.py`)

Input: the published post, parsed back into items (the renderer writes it in a fixed format; every item of both
weeks parses), plus Congress.gov API data for scheduled bills (sponsor, introduction date, actions in the edition's
window, the latest earlier passage), saved in `api_cache/`. In production the same fields come from the pipeline's
own week data, so only the parser would change.

Claude does two things, both constrained:
1. **Topic**: one phrase per item from a closed list of 14 (`TOPICS`), Ethics and GAO items assigned by code. Code
   then forces every item about the same bill onto one topic.
2. **"would ..." clause** for each bill, rewritten from the bill's summary. Code accepts it only if every content
   word and number in it is in the summary or title (and no pronouns); otherwise the entry uses the summary verbatim.

Code does everything else, from templates:
- **Section** per item: scheduled items, and items about the same bill or nominees as a scheduled item, go first
  (MEASURES ON THE FLOOR OR IN COMMITTEE); bill actions, committee meetings, ethics releases and procedural floor
  items go in KEY CONGRESSIONAL ACTIONS; speeches, new bills and CRS reports join their topic's highest entry, or
  else go in a plain list (ALSO THIS WEEK) with no topic headings.
- **Order**: entries by their most significant item (congress_common.actions.rank: a bill scheduled for a floor vote
  85, passage 90, ethics release 75, committee report 72, markup 68, hearing 45, procedural floor item 30).
- **Text**: the reader's opener ("**Topic**, scheduled for the House floor the week of Nov 30."), one sentence per bill,
  this window's actions in congress-common's plain English, bullets for everything else in the source's own words,
  and House Ethics releases that only release a report on allegations collapsed into one line naming the members.

## The check (`verify`, no model): every run must pass all of these
- every post item placed exactly once; every post link present; no link that is not in the post
- every number, and every capitalized word, in the sources (post, Congress.gov facts, topic names)
- no raw data (braces, `None`, bare URLs, empty brackets, dict keys); no banned words (admonish, sanction, ...)
- Congress.gov data present for every scheduled bill (a missing fetch is a reported problem, never skipped)

Tested against planted errors: an invented name and number, a raw dict, an added word, adjective or pronoun in a
clause are all caught.

## Results
- 5 full runs per week (topics and clauses from Claude each time), no hand edits.
- Nov 23: all 5 emails identical, 0 problems, 0 clauses rejected. Nov 16: all 5 identical, 0 problems, 0 rejected.
- Independent link reconciliation (separate script): Nov 16 39/39 post links, none extra, none repeated; Nov 23 all
  16 distinct post links (H.R. 11142 is linked twice in the post and once here).
- Read in full against the post and the saved Congress.gov responses: no errors found in the final output.
- Cost: 24 calls, about 42k tokens in and 13k out, about $0.33 at an assumed $3/$15 per million (not verified).

## Bugs found while building it (fixed, and the check now catches the class)
- Congress.gov committee data leaked as a raw dict ("Sent to House {'name': ...}") because API actions were not
  converted to the pipeline's shape before translation. The check did not catch it then; it does now.
- The clause check first rejected good clauses (Creates/create, Bars/bar); replaced by prefix matching and tested
  on good and bad clauses.

## Limits
- Two weeks only (the transparency email has two editions). Repeated runs show consistency, not coverage of other
  weeks' shapes: a week with a Senate floor vote, a signed law or a Senate Ethics release has not been seen.
- The Nov 16 edition was rebuilt on Nov 30, so its scheduled items are as of then (it mentions H.R. 11142,
  introduced Nov 24).
- Bullets keep the pipeline's summaries as written (e.g. Senate Homeland Security's long nominee list), so the email
  is about as long as the current one (Nov 16: 1,265 words vs 1,280).
