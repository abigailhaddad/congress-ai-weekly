# Grouped layout experiment (offline; not wired into the weekly run)

Recovered Dec 9 2026 from the session transcript that wrote it on Dec 3; the original scratchpad was deleted.
Takes a sent transparency post and regroups its items: a fixed topic list, code-chosen sections
(MEASURES ON THE FLOOR OR IN COMMITTEE / KEY CONGRESSIONAL ACTIONS / ALSO THIS WEEK), one prose entry per topic
with bold topic and bold-italic bill titles. The model never writes URLs; code attaches each item's own links.

Scripts: common.py (parser, topic list, API call), group.py/runmore.py (assign items to topics), stab.py (stability),
compose.py (prose + assembly + checks), verify.py (link/coverage check). Needs ANTHROPIC_API_KEY in the environment.
Not tested since recovery. The model outputs from the original runs were not recovered; the finished example pages are
in the data-stories repo under previews/transparency-layout-*.md.

## v3 (the version behind the live preview pages)

`v3/` holds the Dec 4 2026 generator (`v3.py`) rebuilt from the session transcript: the original file write plus the 14
in-place patches applied afterwards, replayed in order. Not run end to end with a model since recovery; `parse` works on
both weeks. `POSTS` was changed from a home-dir path to repo-relative; reader name removed from comments. Needs
`congress-common` on PYTHONPATH and ANTHROPIC_API_KEY for `run`.
