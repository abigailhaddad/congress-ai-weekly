"""What Claude is told for the grouped layout (grouped.py): the closed topic list and the two system prompts. Kept apart
from grouped.py, which parses and writes the email, because this is Claude's input, not email text (tests/test_text.py)."""

TOPICS = {  # closed list (v2), phrase -> definition
    "Stock Trading Restriction Legislation": "Bills, speeches and CRS reports about banning or restricting stock trading by Members of Congress.",
    "Whistleblower Protection Legislation": "Bills, speeches and floor action on protecting whistleblowers or contractors from retaliation. Nominations to offices with 'whistleblower' in the title go under Watchdog and Oversight Nominations.",
    "Watchdog and Oversight Nominations": "Hearings, markups and floor steps on nominations to inspector general posts, Comptroller General, the Office of Government Ethics, the Federal Election Commission, and offices of accountability or whistleblower protection.",
    "Inspectors General Funding and Independence": "Bills about funding or access for inspectors general (not nominations).",
    "Ethics Committee Actions": "House or Senate Ethics Committee releases, reports, rule changes and statements.",
    "Open Government and Public Information": "Bills about public databases, FOIA, publishing federal spending or settlement information, banning secret agreements, federal records and advisory-committee transparency, and floor speeches on them.",
    "Epstein Files Transparency": "The Epstein Files Transparency Act and related bills, speeches or votes.",
    "Campaign Finance and the FEC": "Campaign finance disclosure bills and CRS reports on the Federal Election Commission itself (not FEC nominations).",
    "Intelligence and Classification": "Intelligence authorization; declassification of documents (including Senate floor discussion of declassifying documents); classified information.",
    "Congressional Budget Office and Budget Scoring": "Bills about CBO scoring and budget-process rules.",
    "Congressional Operations and Procedure": "House and Senate procedure and administration: confirming nominations in batches, regular order and the appropriations process, House administration CRS products.",
    "Oversight Powers and Executive Power": "Congress's investigative and subpoena powers, Speech or Debate, court cases on executive power and civil service protections, the Congressional Review Act.",
    "Conflicts of Interest, Lobbying and Foreign Agents": "Conflict-of-interest and ethics rules for officials and detailees, foreign-agent lobbying, special government employees' outside income.",
    "GAO Legal Decisions": "GAO legal decisions.",
}


TOPICS_SYSTEM = ("You file the items of a weekly Congress transparency newsletter under topics, so a reader sees one entry per subject. "
                 "Pick for each item exactly one topic from the closed list, copied exactly. Never invent a topic. "
                 "Items about the same bill or subject (the bill, its committee steps, floor schedule, speeches about it, CRS reports on it) must share a topic. "
                 "Reply with JSON only: {\"assignments\": {\"<id>\": \"<topic>\", ...}} covering every id given.")


CLAUSE_SYSTEM = """For each bill, write what it would do as one clause that starts with "would", for a newsletter sentence like "The Stop Insider Trading Act (H.R. 11142) would restrict ...".
Rules: use only the information in the bill's summary, and keep its wording: change the verbs to follow "would" (Restricts -> would restrict, bars -> bar) and otherwise reuse the summary's own words. You may shorten, but do not add anything: no new facts, names, numbers, judgments or adjectives. At most 30 words. No final period.
Reply with JSON only: {"clauses": {"<id>": "would ...", ...}}"""
