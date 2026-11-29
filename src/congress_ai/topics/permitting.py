"""Topic: permitting reform (slug congress-permitting; its name, the Buttondown tag, is in config). Not on the
Tuesday schedule until it is added there on purpose (see README).

How federal environmental review and permitting work: the National Environmental Policy Act (NEPA), FAST-41 and
the Permitting Council, deadlines and page limits, categorical exclusions written into law, judicial review and
statutes of limitations for permits, and the Clean Water Act, Endangered Species Act and historic-preservation
reviews that sit beside NEPA.

GROUPS is the keyword screen (case-insensitive regexes; (?-i) for case-sensitive). Two kinds of text hit
"categorical exclusion" or "environmental assessment" without changing how review works, so the screen leaves
those words out on their own: the boilerplate sentence on a land conveyance or water project ("... is
categorically excluded from the requirements of ...") reaches the screen through its NEPA citation if it has
one, and Claude drops it (keep_rule in config); and a bill that only funds or names an environmental assessment
of one project. The patterns instead ask for the words that come with a change to the process: a new
categorical exclusion "established" or "under section 102", a NEPA "exemption", "environmental review" with
"streamlin"/"deadline"/"page limit", and so on. tests/test_recall_permitting.py checks known items.
"""
from __future__ import annotations

SLUG = "congress-permitting"
# GovInfo full-text phrases for checks/recall_week.py, the independent recall check.
RECALL_PHRASES = ['"National Environmental Policy Act"', '"categorical exclusion"', '"environmental impact statement"',
                  '"FAST-41"', '"Permitting Council"', '"permitting reform"', '"environmental review"',
                  '"Federal Permitting Improvement Steering Council"']

GROUPS: dict[str, list[str]] = {
    # NEPA itself: the statute, its sections and citations, CEQ, and the review documents.
    "nepa": [
        r"National Environmental Policy Act", r"\b42 U\.?S\.?C\.? 43(?:2[1-9]|3\d|4\d)\b", r"section 102\(2\)\(C\)",
        r"categorical(?:ly)? exclu\w*", r"environmental impact statements?", r"environmental assessments?",
        r"major Federal action", r"Council on Environmental Quality",
    ],
    # FAST-41: the Permitting Council.
    "fast41": [r"FAST-41", r"Permitting Council", r"Federal Permitting Improvement Steering Council", r"4370m",
               r"title XLI of the FAST Act"],
    # Judicial review and litigation limits on permits and approvals.
    "judicial": [r"statute of limitations?.{0,60}(?:permit|approval|environmental review)",
                 r"judicial review.{0,80}(?:environmental|permit)"],
    # Reviews beside NEPA: wetlands and water quality permits, historic sites, endangered species consultation.
    "sector": [r"Clean Water Act.{0,40}(?:401|404)", r"section 106 of the National Historic Preservation Act",
               r"54 U\.?S\.?C\.? 306108", r"section 7 of the Endangered Species Act", r"16 U\.?S\.?C\.? 1536"],
}

# EXPLORATION TIER: looser terms, NOT used to select items. See topics/ai.py for how exploration works.
BROAD: dict[str, str] = {
    "permit": r"\bpermit(?:s|ting|ted)?\b",
    "environmental review": r"environmental review",
    "environmental assessment": r"environmental assessments?",
    "categorical exclusion": r"categorical(?:ly)? exclu\w*",
    "impact statement": r"impact statements?",
    "siting": r"\bsiting\b",
    "right-of-way": r"rights?-of-way",
    "transmission": r"transmission lines?|transmission facilit\w*",
    "pipeline": r"pipelines?",
    "consultation": r"consultation",
    "Army Corps": r"Corps of Engineers",
    "FERC": r"Federal Energy Regulatory Commission|\bFERC\b",
    "litigation": r"litigation|lawsuits?",
    "infrastructure": r"infrastructure projects?",
    "approval": r"authorizations?|approvals?",
}

# Labels, prompt wording, model and caps are in config/<slug>.yaml.

GROUP_LABEL = {"nepa": "NEPA exemptions and categorical exclusions in law", "fast41": "FAST-41 and the Permitting Council",
               "judicial": "Judicial review and litigation limits", "sector": "Water, wildlife and historic review"}
