"""Topic: permitting reform (slug congress-permitting; its name, the Buttondown tag, is in config). Not on the
Tuesday schedule until it is added there on purpose (see README).

How federal environmental review and permitting work: the National Environmental Policy Act (NEPA), FAST-41 and
the Permitting Council, deadlines and page limits, categorical exclusions written into law, judicial review and
statutes of limitations for permits, and the Clean Water Act, Endangered Species Act and historic-preservation
reviews that sit beside NEPA.

GROUPS is the keyword screen (case-insensitive regexes; (?-i) for case-sensitive). It started from the editor's
patterns and was narrowed after a dry run on the four weeks starting 2026-10-26: the bare name of the Act, "categorical
exclusion", "environmental assessment" and "Council on Environmental Quality" hit land conveyances ("the costs of
compliance with the National Environmental Policy Act"), rules of construction, HUD's housing boilerplate ("regulations
entitled ... categorical exclusions not subject to section 58.5") and tributes. Each now needs words that change or
exempt from review nearby. Claude drops what still gets through (keep_rule in config).
tests/test_recall_permitting.py and tests/test_topics.py check known items both ways.
"""
from __future__ import annotations

SLUG = "congress-permitting"
# GovInfo full-text phrases for checks/recall_week.py, the independent recall check.
RECALL_PHRASES = ['"National Environmental Policy Act"', '"categorical exclusion"', '"environmental impact statement"',
                  '"FAST-41"', '"Permitting Council"', '"permitting reform"', '"environmental review"',
                  '"Federal Permitting Improvement Steering Council"']

GROUPS: dict[str, list[str]] = {
    # NEPA itself. The bare name or citation is in almost every land conveyance and water project ("the costs of
    # compliance with the National Environmental Policy Act of 1969 (42 U.S.C. 4321 et seq.)") and in rules of
    # construction ("shall not be construed to affect ... the National Environmental Policy Act"), so it counts only
    # with words that change or exempt from review in the same stretch of text, or as a numbered section of the Act.
    "nepa": [
        # not a surname in an all-caps nominations list ("JASON T. NEPA\nPATRICK A. NORTHAM"), but still in all-caps
        # section headings in bill text ("NEPA REVIEW.")
        r"(?-i:(?<![A-Z]\.\s)\bNEPA\b(?!\s+[A-Z]{2,}\s+[A-Z]\.))",
        r"National Environmental Policy Act(?s:.{0,250}?)(?:shall not apply|does not apply|not (?:be )?subject to|exempt\w*|waiv\w*|is amended|are amended|categorical|deadline|page limit|judicial review|statute of limitations|streamlin\w*|reform\w*|rollbacks?|expedit\w*|shall not be considered|major Federal action)",
        r"(?:shall not apply|does not apply|not (?:be )?subject to|exempt\w*|waiv\w*|categorical\w*|shall not be considered|reform\w*|rollbacks?|streamlin\w*)(?s:.{0,250}?)National Environmental Policy Act",
        r"sections? \d+[A-Za-z]?(?:\([^)]{1,5}\))* of the National Environmental Policy Act", r"\b42 U\.?\s?S\.?\s?C\.? 43(?:3[2-9]|4\d)\w*\b",
        r"section 102\(2\)\(C\)", r"Council on Environmental Quality (?:shall|may)\b", r"National Environmental Policy Act (?:rules|procedures|implementing procedures|regulations)",
        r"(?:shall not be considered|is not|are not|not constitute)(?s:.{0,60}?)major Federal action", r"term .{0,3}major Federal action.{0,3} (?:includes|does not include|means)",
        # a categorical exclusion written into law, adopted or applied as a process; not the sentence that points to
        # another agency's existing exclusions ("regulations entitled ... categorical exclusions not subject to section 58.5")
        r"(?:establish\w*|new|additional|statutory|legislative|adopt\w*|use of|apply(?:ing)?|develop or adopt) (?:a |an |the |one or more |\d+ or more )?categorical exclusions?",
        r"categorical exclusions? (?:established|created|for (?!purposes)|under section 102)",
        r"categor(?:y|ies) of (?:actions|activities)(?s:.{0,80}?)categorically excluded",
        r"environmental (?:impact statements?|assessments?)(?s:.{0,80}?)(?:page|deadline|not later than|shall not exceed|may not exceed|time limit)",
        r"(?:page limits?|deadlines?) (?s:.{0,80}?)environmental (?:impact statements?|assessments?)",
    ],
    # The process as a whole: permitting reform in so many words, streamlining, delays, environmental documents.
    "process": [
        r"permitting reform", r"permit(?:ting)? (?:process\w*|streamlin\w*|delays?|backlogs?|timelines?)",
        r"streamlin\w* (?:the )?(?:federal )?(?:permitting|environmental review)",
        r"environmental reviews? (?:process\w*|deadlines?|timelines?|and authorization|and permitting)",
        r"(?:Federal|interagency) permitting", r"\bpage limits?\b", r"environmental documents?",
    ],
    # FAST-41: the Permitting Council.
    "fast41": [r"FAST-41", r"Permitting Council", r"Federal Permitting Improvement Steering Council", r"4370m",
               r"title XLI of the FAST Act", r"Permitting Dashboard"],
    # Judicial review and litigation limits on permits and approvals.
    "judicial": [r"statute of limitations?(?s:.{0,60}?)(?:permit|approval|environmental review)",
                 r"judicial review(?s:.{0,80}?)(?:environmental|permit)",
                 r"(?:injunctive relief|preliminary injunction|vacatur|vacate)(?s:.{0,120}?)(?:agency action|authorization|permit)"],
    # Reviews beside NEPA: wetlands and water quality permits, historic sites, endangered species consultation, and
    # siting rules for one kind of project.
    "sector": [r"Clean Water Act(?s:.{0,40}?)(?:401|404)", r"section 106 of the National Historic Preservation Act",
               r"54 U\.?S\.?C\.? 306108", r"section 7 of the Endangered Species Act", r"16 U\.?S\.?C\.? 1536",
               r"(?:transmission|pipeline|geothermal|broadband|hydropower|mining) (?:permitting|siting)"],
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

# Congressional Record text breaks lines mid-phrase ("National\nEnvironmental Policy Act"), so a space in a pattern
# above matches any run of whitespace.
GROUPS = {g: [p.replace(" ", r"\s+") for p in ps] for g, ps in GROUPS.items()}

# Labels, prompt wording, model and caps are in config/<slug>.yaml.

GROUP_LABEL = {"nepa": "NEPA exemptions and categorical exclusions in law", "process": "Comprehensive permitting bills",
               "fast41": "FAST-41 and the Permitting Council",
               "judicial": "Judicial review and litigation limits", "sector": "Water, wildlife and historic review"}
