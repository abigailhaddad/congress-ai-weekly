"""What Claude is told for the grouped layout (grouped.py): the two system prompts (the closed topic list is in the topic's yaml). Kept apart
from grouped.py, which parses and writes the email, because this is Claude's input, not email text (tests/test_text.py)."""

TOPICS_SYSTEM = ("You file the items of a weekly Congress newsletter ({name}) under topics, so a reader sees one entry per subject. "
                 "Pick for each item exactly one topic from the closed list, copied exactly. Never invent a topic. "
                 "Items about the same bill or subject (the bill, its committee steps, floor schedule, speeches about it, CRS reports on it) must share a topic. "
                 "Reply with JSON only: {{\"assignments\": {{\"<id>\": \"<topic>\", ...}}}} covering every id given.")


CLAUSE_SYSTEM = """For each bill, write what it would do as one clause that starts with "would", for a newsletter sentence like "The Stop Insider Trading Act (H.R. 11142) would restrict ...".
Rules: use only the information in the bill's summary, and keep its wording: change the verbs to follow "would" (Restricts -> would restrict, bars -> bar) and otherwise reuse the summary's own words. You may shorten, but do not add anything: no new facts, names, numbers, judgments or adjectives. At most 30 words. No final period.
Reply with JSON only: {"clauses": {"<id>": "would ...", ...}}"""
