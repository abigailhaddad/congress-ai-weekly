"""Topic: AI safety in Congress (slug congress-ai). Tuesday email.

Everything specific to this topic lives here: the keyword screen (GROUPS), the looser exploration terms
(BROAD), the closed label set with definitions and the regex each label's quote must match (LABELS), and
the words of the prompt that differ between topics. The pipeline itself is shared (see topics/__init__.py).

GROUPS: each group is a list of regular expressions, matched case-insensitively unless the pattern starts
with (?-i). An item passes if any pattern matches its title, text, witnesses or documents. The screen is
built from topics, not from the words "AI" or "AI safety": a cyber incident reporting hearing or a chip
export control bill never needs to say "artificial intelligence" to be in scope. Patterns are deliberately
broad; a false hit costs a fraction of a cent, a miss is invisible. tests/test_recall.py checks a set of
known positives that use no AI words still pass.
"""
from __future__ import annotations

SLUG = "congress-ai"
TAG = "AI safety in Congress"
SCHEDULE = "Tuesdays 21:00 UTC"
# GovInfo full-text phrases for checks/recall_week.py, the independent recall check.
RECALL_PHRASES = ['"artificial intelligence"', '"machine learning"', "deepfake", '"digital replica"', '"synthetic media"',
                  "cybersecurity", '"critical infrastructure"', '"cyber incident"', "ransomware",
                  '"export control"', "semiconductor", '"integrated circuit"', '"data center"', "biosecurity",
                  '"gene synthesis"', '"synthetic DNA"', '"National Institute of Standards and Technology"',
                  '"information technology"', "preemption"]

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
    # The CHIPS Act and chip manufacturing: funding, programs, guardrails, clawbacks (Abigail: "anything about the
    # CHIPS Act we want").
    "chips_act": [
        r"CHIPS (?:and Science )?Act", r"(?-i:\bCHIPS\b)", r"Creating Helpful Incentives to Produce Semiconductors",
        r"National Semiconductor Technology Center", r"\bNSTC\b", r"\bNatcast\b", r"advanced manufacturing investment credit",
        r"section 48D", r"semiconductor manufacturing", r"chip (?:manufacturing|fabrication|plants?|fabs?)", r"\bfabs?\b",
        r"CHIPS for America", r"CHIPS Program Office", r"clawbacks?", r"National Advanced Packaging Manufacturing Program",
        r"Microelectronics Commons",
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


LABELS: dict[str, tuple[str, str]] = {
    "AI and frontier models": (
        "Development, testing, deployment, liability or risks of AI systems, including frontier and general-purpose "
        "models, chatbots, and AI or algorithms making decisions about people.",
        r"artificial intelligence|(?-i:\bA\.?I\.?\b)|machine[- ]learning|language models?|frontier|foundation models?|"
        r"generative|chatbot|algorithm|automated decision|neural|deep[- ]learning|autonomous|superintelligen"),
    "AI in government": (
        "Federal agencies' use, purchase or oversight of AI systems. Not IT modernization that doesn't involve AI.",
        r"artificial intelligence|(?-i:\bA\.?I\.?\b)|machine[- ]learning|algorithm|automated decision|language models?|"
        r"generative|chief (?:artificial intelligence|ai) officers?"),
    "Federal IT modernization": (
        "Federal IT modernization, cloud, software, cybersecurity of agency systems, and the data systems AI runs on.",
        r"information technology|(?-i:\bIT\b)|software|cloud|moderniz|data systems?|legacy|chief (?:information|data) "
        r"officers?|fedramp|digital|electronic health records?|systems? acquisition"),
    "Chip and compute export controls": (
        "Export controls, licensing or enforcement for semiconductors, chipmaking equipment, advanced computing or AI "
        "models; the Bureau of Industry and Security; supply of advanced chips abroad. Not domestic chip manufacturing "
        "(see the CHIPS label), quantum research or general R&D.",
        r"export|semiconductor|integrated circuits?|\bchips?\b|microelectronic|\bGPUs?\b|lithograph|entity list|"
        r"bureau of industry|computing (?:power|capacity)|\bcompute\b|supercomput|wafer|fabrication|foundr"),
    "CHIPS Act and chip manufacturing": (
        "The CHIPS and Science Act and domestic semiconductor manufacturing: CHIPS funding and appropriations, "
        "incentives and the advanced manufacturing investment credit, the NSTC and Natcast, guardrails and clawbacks, "
        "oversight of CHIPS programs, and amendments to the Act. Always at least a substantial part when present.",
        r"CHIPS|semiconductor|\bchips?\b|\bfabs?\b|fabrication|microelectronic|48D|NSTC|Natcast|National Semiconductor|"
        r"advanced (?:manufacturing|packaging)|clawback|foundr|wafer|integrated circuits?"),
    "Critical-infrastructure cybersecurity": (
        "Cybersecurity of networks and critical infrastructure: CISA, cyber incident reporting (CIRCIA), ransomware, "
        "attacks on telecom, grid, water, health or other systems.",
        r"cyber|critical infrastructure|ransomware|malware|hack|intrusion|\bCISA\b|incident|telecommunications|"
        r"communications (?:networks?|infrastructure)|network security|vulnerabilit|information sharing"),
    "Biosecurity and DNA synthesis": (
        "Biological threats to people: pathogens, biological weapons, gene or DNA synthesis screening, biodefense, "
        "pandemic preparedness. Not routine animal health or agriculture programs.",
        r"bio(?:security|safety|defense|logical weapons?|terror\w*|weapons?|logical threats?|technology)|pathogen|"
        r"gene synthesis|\bDNA\b|nucleic|pandemic|select agents?|gain[- ]of[- ]function|dual[- ]use|agroterror|outbreak"),
    "Deepfakes": (
        "Synthetic or digitally manipulated media, digital replicas or forgeries, impersonation of a person's voice or "
        "likeness by technical means.",
        r"deep ?fakes?|digital (?:replica|forger)|synthetic media|manipulated|digitally altered|forger|impersonat|"
        r"voice clon|likeness|intimate visual depiction|computer-generated"),
    "Data centers and energy for AI": (
        "Data center siting, costs, rules or security, and electricity or water demand and grid load from computing.",
        r"data cent(?:er|re)|datacent|hyperscale|large loads?|electricity demand|load growth|ratepayer"),
    "AI preemption and state laws": (
        "Federal preemption of, or moratoriums on, state laws that regulate AI or technology. Not an ordinary "
        "preemption clause in a bill about something else.",
        r"(?s)(?=.*(?:preempt|moratori|state laws?|states? (?:may|shall) not|no state (?:may|shall)|"
        r"(?:laws?|regulations?) of (?:a|any) state|political subdivision))(?=.*(?:artificial intelligence|"
        r"(?-i:\bA\.?I\.?\b)|algorithm|technolog|automated|models?\b))"),
    "Appropriations language": (
        "Spending bills, continuing resolutions or report language that fund or restrict any of the above.",
        r"appropriation|continuing"),   # checked against the title, not the quote
}


# How the prompt describes the email, and how strict keeping is.
SCOPE = "a weekly email on congressional activity that might touch AI safety, read broadly"
KEEP_RULE = "keep: true if any passage is in scope, even a passing mention. When unsure, keep it."
CENTRALITY_EXAMPLES = (
    '"main subject": the item is mainly about them (a cyber incident reporting bill, a hearing on chip export '
    'controls, a floor speech about deepfakes).\n'
    '  "substantial part": a whole title, section or program, or a sustained part of a debate, is in scope inside a '
    'broader item (a cybersecurity title in a defense bill).\n'
    '  "passing mention": one line, a list entry, a definition or a funding line in an item mainly about something '
    'else (a data center program listed in a tax bill; "algorithms" in a social media bill about screen time). '
    'Anything about the CHIPS and Science Act or semiconductor manufacturing incentives (funding, appropriations, '
    'oversight, guardrails, clawbacks, the NSTC or Natcast) is at least a "substantial part", never a passing mention.')
SUMMARY_FOCUS = "for AI safety in the broad sense above"
QUOTE_RULE = "one sentence or clause from the passages that best shows the first label applies"
FALSE_HITS = ('a "chip" that is a potato chip, "software" in an unrelated list, "pandemic" in a tax provision, '
              'an unrelated "hack"')

# Lead and order: among items with the same kind of action, these labels come first (most central to AI
# safety first). A transparent tie-break, not a model judgment.
LABEL_PRIORITY = ("Biosecurity and DNA synthesis", "Chip and compute export controls", "CHIPS Act and chip manufacturing",
                  "AI and frontier models",
                  "Critical-infrastructure cybersecurity", "Deepfakes", "AI preemption and state laws",
                  "Data centers and energy for AI", "AI in government", "Federal IT modernization", "Appropriations language")
# Items with any of these labels are never a passing mention: code raises them to "substantial part".
PROMOTE_LABELS = ("CHIPS Act and chip manufacturing",)
# Labels an item's first label must be in to lead (None: any label).
LEAD_LABELS = None
# Items whose centrality is "substantial part" may lead only if their first label is in this set (none here).
LEAD_SUBSTANTIAL_LABELS: tuple[str, ...] = ()

# Screen group -> label, used only to describe a group in proposals and logs.
GROUP_LABEL = {"ai": "AI and frontier models", "gov_it": "Federal IT modernization", "cyber_ci": "Critical-infrastructure cybersecurity",
               "chips_compute": "Chip and compute export controls", "chips_act": "CHIPS Act and chip manufacturing", "datacenters_energy": "Data centers and energy for AI",
               "bio": "Biosecurity and DNA synthesis", "deepfakes": "Deepfakes", "standards": "AI and frontier models",
               "preemption": "AI preemption and state laws"}
