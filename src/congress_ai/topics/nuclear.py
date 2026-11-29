"""Topic: nuclear energy (slug congress-nuclear; its name, the Buttondown tag, is in config). Not on the Tuesday
schedule until it is added there on purpose (see README).

Civilian nuclear power: reactor licensing and the Nuclear Regulatory Commission, advanced and small modular
reactors, the fuel cycle (uranium, enrichment, HALEU), spent fuel and waste, fusion energy, and the Department
of Energy's nuclear energy programs.

GROUPS is the keyword screen (case-insensitive regexes; (?-i) for case-sensitive). Nuclear weapons, the NNSA
stockpile, naval reactors and medical isotopes are out of scope: the screen avoids words that only they use,
and Claude drops what still gets through (keep_rule in config). It started from the editor's patterns and was
narrowed after a dry run on the four weeks starting 2026-10-26 (see the notes by the patterns).
tests/test_recall_nuclear.py and tests/test_topics.py check known items both ways.
"""
from __future__ import annotations

SLUG = "congress-nuclear"
# GovInfo full-text phrases for checks/recall_week.py, the independent recall check.
RECALL_PHRASES = ['"Nuclear Regulatory Commission"', '"advanced reactor"', '"advanced nuclear reactor"',
                  '"small modular reactor"', "microreactor", "HALEU", '"high-assay low-enriched uranium"',
                  '"uranium enrichment"', '"spent nuclear fuel"', '"fusion energy"', '"Atomic Energy Act"']

GROUPS: dict[str, list[str]] = {
    # Reactors and their regulator. The Atomic Energy Act is codified at 42 U.S.C. 2011 and up; the citation pattern
    # leaves out 2000a-2010 (the Civil Rights Act, cited in many unrelated bills) and 2271-2286 (the Act's weapons
    # and restricted-data offenses and the Defense Nuclear Facilities Safety Board).
    "reactors": [
        r"Nuclear Regulatory Commission", r"advanced (?:nuclear )?reactors?", r"small modular reactors?",
        r"microreactors?", r"Atomic Energy Act", r"42 U\.?S\.?C\.? 2(?:01[1-9]|0[2-9]\d|1\d\d|2[0-6]\d|270|28[7-9]|29\d)(?!\d)",
        # not bare "nuclear power" or "nuclear energy": critical-infrastructure lists name "nuclear power plants",
        # laboratory bills list "nuclear energy" among missions, and test-ban bills define a test by its "release of
        # nuclear energy"
        r"Office of Nuclear Energy", r"civil(?:ian)? nuclear",
        r"nuclear (?:energy|power) (?:programs?|projects?|industry|deployment|technolog\w*|research|sector|production|generation|innovation|leadership|plants? (?:licens|construct|restart|uprate)\w*)", r"(?:combined|early site) (?:license|permit)s?",
    ],
    # The fuel cycle, spent fuel and waste.
    "fuel": [
        r"high-assay low-enriched", r"(?-i:HALEU)", r"uranium enrichment", r"spent nuclear fuel",
        r"Nuclear Waste Policy Act", r"Yucca Mountain", r"uranium (?:conversion|mining|imports?|supply)",
        r"high-level radioactive waste", r"(?:consolidated|consent-based) (?:interim )?(?:storage|siting)",
    ],
    # Fusion energy.
    "fusion": [r"fusion (?:energy|machines?|power|reactors?|pilot plants?)"],
}

# Congressional Record text breaks lines mid-phrase ("Nuclear\nRegulatory Commission"), so a space in a pattern
# above matches any run of whitespace.
GROUPS = {g: [p.replace(" ", r"\s+") for p in ps] for g, ps in GROUPS.items()}

# EXPLORATION TIER: looser terms, NOT used to select items. See topics/ai.py for how exploration works.
BROAD: dict[str, str] = {
    "nuclear": r"\bnuclear\b",
    "reactor": r"\breactors?\b",
    "uranium": r"\buranium\b",
    "isotope": r"isotopes?",
    "radioactive": r"radioactiv\w*|radiological",
    "fission": r"\bfission\b",
    "fusion": r"\bfusion\b",
    "Office of Nuclear Energy": r"Office of Nuclear Energy",
    "national laboratory": r"national laborator\w*",
    "baseload": r"baseload|firm power|clean firm",
    "decommissioning": r"decommission\w*",
    "license": r"licens\w*",
}

# Labels, prompt wording, model and caps are in config/<slug>.yaml.

GROUP_LABEL = {"reactors": "Reactor licensing and the NRC", "fuel": "Fuel cycle and enrichment", "fusion": "Fusion"}
