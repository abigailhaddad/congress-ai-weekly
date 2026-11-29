"""Topic: nuclear energy (slug congress-nuclear; its name, the Buttondown tag, is in config). Not on the Tuesday
schedule until it is added there on purpose (see README).

Civilian nuclear power: reactor licensing and the Nuclear Regulatory Commission, advanced and small modular
reactors, the fuel cycle (uranium, enrichment, HALEU), spent fuel and waste, fusion energy, and the Department
of Energy's nuclear energy programs.

GROUPS is the keyword screen (case-insensitive regexes; (?-i) for case-sensitive). Nuclear weapons, the NNSA
stockpile, naval reactors and medical isotopes are out of scope: the screen avoids words that only they use,
and Claude drops what still gets through (keep_rule in config). tests/test_recall_nuclear.py checks known items.
"""
from __future__ import annotations

SLUG = "congress-nuclear"
# GovInfo full-text phrases for checks/recall_week.py, the independent recall check.
RECALL_PHRASES = ['"Nuclear Regulatory Commission"', '"advanced reactor"', '"advanced nuclear reactor"',
                  '"small modular reactor"', "microreactor", "HALEU", '"high-assay low-enriched uranium"',
                  '"uranium enrichment"', '"spent nuclear fuel"', '"fusion energy"', '"Atomic Energy Act"']

GROUPS: dict[str, list[str]] = {
    # Reactors and their regulator.
    "reactors": [
        r"Nuclear Regulatory Commission", r"advanced (?:nuclear )?reactors?", r"small modular reactors?",
        r"microreactors?", r"Atomic Energy Act", r"42 U\.?S\.?C\.? 2\d{3}",
    ],
    # The fuel cycle, spent fuel and waste.
    "fuel": [
        r"high-assay low-enriched", r"(?-i:HALEU)", r"uranium enrichment", r"spent nuclear fuel",
        r"Nuclear Waste Policy Act", r"Yucca Mountain",
    ],
    # Fusion energy.
    "fusion": [r"fusion (?:energy|machines?|power)"],
}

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
