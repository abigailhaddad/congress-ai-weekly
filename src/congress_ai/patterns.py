"""The keyword screen: what a bill, hearing or Record section must contain to be shown to Claude.

Edit this file to widen or narrow the screen. Each group is a list of regular expressions, matched
case-insensitively unless the pattern starts with (?-i). An item passes if any pattern in any group
matches its title, text, witnesses or documents. Claude then decides which passing items to keep.

The screen is built from topics, not from the words "AI" or "AI safety": a cyber incident reporting
hearing or a chip export control bill never needs to say "artificial intelligence" to be in scope.
Patterns are deliberately broad. A false hit costs a fraction of a cent of Claude time; a miss is
invisible. tests/test_recall.py checks a set of known positives that use no AI words still pass.
"""
from __future__ import annotations

import re

GROUPS: dict[str, list[str]] = {
    # AI itself, and the systems built from it. "AI" is matched case-sensitively so "ai" inside words
    # and Spanish "ai" don't hit; "algorithm" catches recommendation and automated-decision bills.
    "ai": [
        r"artificial intelligence",
        r"(?-i:\bA\.?I\.?(?=[\s,;:)\-]|$))",
        r"machine[- ]learning", r"deep[- ]learning", r"neural networks?",
        r"language models?", r"foundation models?", r"frontier (?:ai|models?)", r"generative",
        r"chatbots?", r"companion (?:bots?|apps?)", r"algorithm\w*", r"automated decision",
        r"autonomous (?:weapons?|systems?|agents?)", r"\bagentic\b", r"superintelligen\w*",
    ],
    # Federal IT: modernization, cloud, security authorizations, the people who run it.
    "gov_it": [
        r"information technology", r"technology modernization", r"\bFedRAMP\b", r"\bFISMA\b",
        r"federal information security", r"chief information officers?", r"chief data officers?",
        r"cloud (?:computing|services?|service providers?)", r"legacy (?:it|systems?)", r"digital service",
        r"software (?:bill of materials|acquisition|supply chain)", r"\bsoftware\b",
        # added after "Beyond Go-Live: VA Electronic Health Record Modernization" (Nov 19, 2026) missed the screen
        r"\bmoderniz\w*", r"electronic health records?",
    ],
    # Cybersecurity and critical infrastructure, including CIRCIA (cyber incident reporting) and CISA.
    "cyber_ci": [
        r"cyber\w*", r"critical infrastructure", r"\bCIRCIA\b", r"\bCISA\b",
        r"incident reporting", r"ransomware", r"malware", r"zero[- ]day", r"(?:security|software) vulnerabilit\w*",
        r"\b(?:salt|volt|flax) typhoon\b", r"\bhack(?:s|ed|ers?|ing)?\b", r"intrusions?", r"information sharing",
        r"operational technology", r"industrial control systems?", r"supply chain (?:security|risk)",
        # added after the recall set missed two telecom-security hearings ("Signal Under Siege: Defending
        # America's Communications Networks"; "Securing the Future of Communications Infrastructure")
        r"(?:tele)?communications (?:networks?|infrastructure|systems?)", r"telecommunications", r"network security",
    ],
    # Export controls on chips and computing, and the chips themselves.
    "chips_compute": [
        r"export controls?", r"export control reform act", r"export administration regulations",
        r"bureau of industry and security", r"entity list", r"foreign direct product", r"\bdeemed exports?\b",
        r"semiconductors?", r"integrated circuits?", r"\bchips?\b", r"microelectronics", r"\bGPUs?\b",
        r"graphics processing", r"lithography", r"\bwafers?\b", r"fabrication facilit\w*",
        r"supercomput\w*", r"high[- ]performance computing", r"computing (?:power|capacity|resources|infrastructure)",
        r"\bcompute\b", r"quantum", r"foreign adversar\w*", r"countr(?:y|ies) of concern",
    ],
    # Data centers and the electricity they need.
    "datacenters_energy": [
        r"data cent(?:er|re)s?", r"datacent(?:er|re)s?", r"hyperscale\w*", r"large[- ]loads?",
        r"electricity demand", r"load growth", r"co-?locat\w*", r"behind[- ]the[- ]meter",
        r"interconnection", r"grid reliability", r"reliability of the (?:electric )?grid", r"bulk[- ]power system",
    ],
    # Biosecurity, gene and DNA synthesis, pathogens.
    "bio": [
        r"biosecurity", r"biosafety", r"biodefense", r"(?:dna|gene|nucleic acid) synthesis",
        r"synthetic (?:dna|biology|nucleic)", r"benchtop", r"biological weapons?", r"bioweapons?",
        r"pathogens?", r"gain[- ]of[- ]function", r"dual[- ]use research", r"select agents?", r"pandemic",
        # added after the held-out recall set missed an agroterrorism hearing
        r"agro-?terror\w*", r"bio-?terror\w*", r"veterinary defense",
    ],
    # Deepfakes, synthetic media, impersonation.
    "deepfakes": [
        r"deep ?fakes?", r"digital (?:replica|forger)\w*", r"synthetic media", r"voice clon\w*",
        r"(?:digitally )?(?:altered|manipulated|fabricated) (?:images?|videos?|audio|media|content|depictions?)",
        r"intimate visual depiction", r"impersonat\w*", r"no fakes", r"take it down",
    ],
    # Standards and the science agencies that write them.
    "standards": [
        r"national institute of standards and technology", r"(?-i:\bNIST\b)", r"office of science and technology policy",
        r"center for ai standards", r"ai safety institute", r"technical standards",
    ],
    # Preemption of state laws, moratoriums: decided by Claude whether it concerns AI.
    "preemption": [r"preempt\w*", r"moratori\w*"],
}

COMPILED: dict[str, list[re.Pattern]] = {g: [re.compile(p, re.I) for p in ps] for g, ps in GROUPS.items()}


# ---------------------------------------------------------------------------------------------------
# EXPLORATION TIER: looser terms, NOT used to select items for the email.
#
# Each week explore.py takes a small seeded random sample of items that MISS the screen above but hit
# one of these, plus a few items that hit nothing (a control), and has Claude classify them the same
# way. Every explored item is logged to exploration/log.csv with the terms it matched and Claude's
# verdict. When a term's in-scope rate clears the bar in explore.py (at least 3 in-scope hits and 30%
# over the last 8 weeks), the weekly run opens a GitHub issue proposing to move it up into GROUPS.
# Nothing here changes GROUPS automatically.
#
# Keys are short labels (they appear in the log and in proposals); values are regexes, case-insensitive.
BROAD: dict[str, str] = {
    "automated": r"automat\w*",
    "model": r"\bmodel(?:s|ing|ed)?\b",
    "autonomous": r"autonom\w*",
    "synthetic": r"synthetic",
    "computing": r"comput(?:er|ers|ing|ational)\b",
    "digital": r"\bdigital\b",
    "data": r"\bdata\b",
    "online platform": r"online|platforms?\b|social media",
    "technology": r"technolog\w*",
    "resilience": r"resilien\w*",
    "biological": r"biolog\w*",
    "electricity/grid": r"electric\w*|\bgrid\b|power plants?|transmission lines?",
    "network": r"networks?\b",
    "security": r"\bsecurity\b",
    "innovation": r"innovat\w*",
    "China/PRC": r"\bchina\b|chinese communist party|\bPRC\b|\bCCP\b",
    "surveillance": r"surveil\w*",
    "privacy": r"privacy|personal (?:data|information)",
    "robotics": r"robot\w*",
    "drones": r"\bdrones?\b|unmanned|uncrewed",
    "satellite/space": r"satellit\w*|space-based",
    "disinformation": r"disinformation|misinformation",
    "fraud/scams": r"\bscams?\b|fraud\w*",
    "children online": r"minors? online|children online|online safety",
    "encryption": r"encrypt\w*",
    "research security": r"research security|talent recruitment",
    "nuclear": r"\bnuclear\b",
    "laboratory": r"laborator\w*|\blabs?\b",
    "standards": r"\bstandards?\b",
    "procurement": r"procure\w*|acquisition",
    "workforce/skills": r"\bSTEM\b|workforce development|digital skills",
}
BROAD_COMPILED: dict[str, re.Pattern] = {k: re.compile(v, re.I) for k, v in BROAD.items()}


def broad_terms(text: str) -> list[str]:
    """Labels of the exploration terms that appear in text."""
    return [k for k, p in BROAD_COMPILED.items() if p.search(text or "")]


def broad_hits(text: str) -> list[tuple[int, int, str]]:
    out = []
    for k, p in BROAD_COMPILED.items():
        out += [(m.start(), m.end(), k) for m in p.finditer(text or "")]
    return sorted(out)


def hits(text: str) -> list[tuple[int, int, str]]:
    """Every match in text as (start, end, group), in order of position."""
    out = []
    for g, ps in COMPILED.items():
        for p in ps:
            out += [(m.start(), m.end(), g) for m in p.finditer(text or "")]
    return sorted(out)


def groups(text: str) -> set[str]:
    return {g for _, _, g in hits(text)}
