"""Topic: government transparency and ethics (slug congress-transparency; its name and Buttondown tag are in
config). Not on the Tuesday schedule until it is added there on purpose (see README).

What the public can see of government and the rules that keep officials honest: FOIA, open government and
government data, federal records and the National Archives, classification and declassification, whistleblowers,
inspectors general, ethics (the Office of Government Ethics, financial disclosure, stock trading by members and
officials, conflicts of interest, gifts, the revolving door, the Hatch Act, the House and Senate ethics
committees), lobbying and FARA disclosure, and campaign-finance disclosure. The Privacy Act has its own topic.

GROUPS is the keyword screen (case-insensitive regexes; (?-i) for case-sensitive). Words that every week's bills use
in passing are left out on their own: "Inspector General" (each spending bill and many program bills tell an IG
to audit something), "transparency" and "accountability", "classified information" and "conflict of interest"
in grant boilerplate. The patterns ask instead for the statutes and offices by name, or for the words that come
with a change to them. tests/test_topics.py checks known items both ways.
"""
from __future__ import annotations

SLUG = "congress-transparency"
# GovInfo full-text phrases for checks/recall_week.py, the independent recall check.
RECALL_PHRASES = ['"Freedom of Information Act"', '"Federal Records Act"', '"Presidential Records Act"', "declassification",
                  "whistleblower", '"Inspector General Act"', '"Office of Government Ethics"', '"financial disclosure"',
                  '"stock trading"', '"STOCK Act"', '"Hatch Act"', '"revolving door"', '"Lobbying Disclosure Act"',
                  '"Foreign Agents Registration Act"', '"Federal Election Commission"', '"campaign finance"']

GROUPS: dict[str, list[str]] = {
    # FOIA: the Act, its citation (not 552a, the Privacy Act) and exemptions written into other laws.
    "foia": [
        r"Freedom of Information Act", r"(?-i:\bFOIA\b)", r"FOIA Clarification Act", r"section 552(?![a-z])(?:\(\w\)(?:\(\d\))?)? of title 5",
        r"\b5 U\.?\s?S\.?\s?C\.? 552(?![a-z\d])", r"Office of Government Information Services",
    ],
    # Open government and government data: the Sunshine and advisory-committee laws, open data and spending data.
    "open_gov": [
        r"open government", r"government transparency", r"transparency in government", r"Government in the Sunshine Act",
        r"Federal Advisory Committee Act", r"(?-i:\bFACA\b)", r"OPEN Government Data Act",
        r"Foundations for Evidence-Based Policymaking", r"Federal Funding Accountability and Transparency Act",
        r"Digital Accountability and Transparency Act", r"USAspending(?:\.gov)?",
        r"(?:publicly available|public disclosure|disclose(?:d)? to the public)(?s:.{0,60}?)(?:agency records|government records|Federal records)",
        r"non-?\s?disclosure agreements?(?s:.{0,80}?)(?:government|public officials?|agenc\w+)",
    ],
    # Federal and presidential records, the National Archives, classification and declassification.
    "records": [
        r"Federal Records Act", r"Presidential Records Act", r"National Archives and Records Administration",
        r"Archivist of the United States", r"chapters? (?:21|22|29|31|33) of title 44", r"\b44 U\.?\s?S\.?\s?C\.? (?:22|29|31|33)\d\d\b",
        r"records management", r"destruction of (?:Federal |government |agency )?records", r"declassif\w*",
        r"overclassif\w*", r"over-classif\w*", r"(?<!Industry.)classification (?:system|reform|authority|guidance|decisions?)",
        r"Public Interest Declassification Board", r"Information Security Oversight Office",
        r"Executive Order 13526", r"Epstein Files Transparency Act", r"Epstein (?:files|records|documents)",
    ],
    # Transparency of Congress itself: publishing bill and amendment text, committee transcripts and votes, and
    # access to congressional data.
    "congress_open": [
        r"(?:publish\w*|post\w*|make\w* (?:publicly )?available|release\w*)(?s:.{0,60}?)(?:amendment text|text of (?:each|every|all|any) (?:bills?|amendments?)|committee (?:transcripts|votes|roll call votes))",
        r"committee (?:transcripts|votes|roll call votes)(?s:.{0,40}?)(?:online|public(?:ly)?|publish\w*|post\w*)",
        r"(?:congressional|legislative) (?:data|transparency)", r"transparency (?:of|in) Congress",
    ],
    # Whistleblowers and the Office of Special Counsel.
    "whistleblower": [r"whistle-?blow\w*", r"Office of Special Counsel", r"Special Counsel (?:shall|may)"],
    # Inspectors general as an institution: the Act, CIGIE, vacancies, removals and independence, not an IG told to audit.
    "ig": [
        r"Inspectors? General Act", r"Council of the Inspectors General", r"(?-i:\bCIGIE\b)",
        r"(?:remov\w*|fir(?:e|ed|ing)|dismiss\w*|termination of)(?s:.{0,40}?)(?:inspectors? general|watchdogs?)",
        r"inspectors? general(?s:.{0,40}?)(?:independence|vacanc\w*|removal|fired|nominee)",
        r"acting inspectors? general", r"to be (?:the )?Inspector General", r"Inspector General nominees?", r"chapter 4 of title 5", r"\b5 U\.?\s?S\.?\s?C\.? 4(?:0[1-9]|1\d|2[0-4])\b",
    ],
    # Ethics: OGE, financial disclosure, stock trading, the revolving door, gifts, the Hatch Act, emoluments and the
    # House and Senate ethics bodies.
    "ethics": [
        r"Office of Government Ethics", r"Ethics in Government Act", r"chapter 131 of title 5", r"\b5 U\.?\s?S\.?\s?C\.? 131\d\d\b",
        r"financial disclosure", r"(?-i:\bSTOCK Act\b)", r"insider trading(?s:.{0,80}?)(?:Members? of Congress|Congress|lawmakers|officials)",
        r"(?:stocks?|securities|covered investments?) (?:for|by|of) Members of Congress", r"special government employees?",
        r"ethics (?:requirements|standards)",
        # the House and Senate's own ethics rules: the Senate's gift and conflict-of-interest rules, the House Code of
        # Official Conduct, and trading by members and staff on prediction markets
        r"rule XXXV(?:II)?\b", r"Code of Official Conduct", r"rule XXIII of the Rules of the House",
        r"(?:Senators?|Members? of Congress|officers? (?:or|and) employees?)(?s:.{0,80}?)prediction markets?",
        r"Stop Trading on Congressional Knowledge", r"stock trad\w*", r"trad(?:e|ing) (?:individual )?stocks?",
        r"(?:own|owning|hold|holding|trade|trading|purchase|sale)\w* (?:of )?(?:covered |individual )?(?:stocks?|securities)(?s:.{0,60}?)(?:Members? of Congress|Senators?|Representatives?|spouses?)",
        r"(?:Members? of Congress|Senators?|lawmakers)(?s:.{0,60}?)(?:own|owning|hold|holding|trade|trading)\w* (?:individual )?(?:stocks?|securities)",
        r"periodic transaction reports?", r"qualified blind trusts?", r"revolving door", r"post-employment restrictions?",
        r"section 207 of title 18", r"\b18 U\.?\s?S\.?\s?C\.? 20[3-9]\b", r"Hatch Act", r"emoluments? clause", r"\bemoluments\b",
        r"(?:House|Senate) (?:Committee on )?Ethics Committee", r"Committee on Ethics", r"Select Committee on Ethics",
        r"Office of Congressional (?:Ethics|Conduct)", r"ethics (?:pledges?|waivers?|rules|reform|laws?|investigations?|violations?|complaints?|officials?)",
        r"gift (?:ban|rules?)", r"letters? of reproval", r"reprov(?:al|ed)\b(?s:.{0,60}?)(?:Member|Representative|Senator|Ethics)", r"conflicts? of interest(?s:.{0,60}?)(?:officials?|Members?|President|Vice President|employees?|appointees?)",
    ],
    # Lobbying and foreign-agent disclosure.
    "lobbying": [
        r"Lobbying Disclosure Act", r"registered lobbyists?", r"lobbying (?:disclosure|registration|contacts?|activit\w*|reports?)",
        r"Foreign Agents Registration Act", r"(?-i:\bFARA\b)", r"agents? of a foreign principal", r"foreign lobbying",
        r"registered foreign agents?", r"lobbying (?:on behalf of|for) foreign", r"lobbyists? (?:disclosure|registration|gifts?|ban)",
    ],
    # Campaign-finance law and disclosure.
    "campaign_finance": [
        r"Federal Election Commission", r"(?-i:\bFEC\b)", r"Federal Election Campaign Act", r"campaign finance",
        r"dark money", r"super PACs?", r"Citizens United", r"(?-i:\bDISCLOSE Act\b)", r"Honest Ads Act",
        r"(?:independent expenditures?|electioneering communications?)",
        r"disclos\w* (?:of )?(?:political|campaign) (?:contributions|donations|spending|donors)",
    ],
}

# EXPLORATION TIER: looser terms, NOT used to select items. See topics/ai.py for how exploration works.
BROAD: dict[str, str] = {
    "transparency": r"transparen\w*",
    "accountability": r"accountab\w*",
    "inspector general": r"inspectors? general",
    "disclosure": r"disclos\w*",
    "records": r"\brecords\b",
    "classified": r"classified",
    "ethics": r"\bethic\w*",
    "conflict of interest": r"conflicts? of interest",
    "corruption": r"corrupt\w*|bribe\w*|kickback\w*",
    "oversight": r"oversight",
    "public access": r"public(?:ly)? (?:access|available|post\w*)",
    "lobby": r"\blobby\w*",
    "donor": r"donors?|contributions?",
    "retaliation": r"retaliat\w*",
    "watchdog": r"watchdogs?",
}

# Congressional Record text breaks lines mid-phrase ("Freedom of\nInformation Act"), so a space in a pattern above
# matches any run of whitespace.
GROUPS = {g: [p.replace(" ", r"\s+") for p in ps] for g, ps in GROUPS.items()}

# Labels, prompt wording, model and caps are in config/<slug>.yaml.

GROUP_LABEL = {"foia": "FOIA", "open_gov": "Open government and government data",
               "records": "Records, archives and classification", "whistleblower": "Whistleblowers",
               "ig": "Inspectors general", "ethics": "Ethics, financial disclosure and stock trading",
               "lobbying": "Lobbying and foreign agents", "campaign_finance": "Campaign-finance disclosure",
               "congress_open": "Open government and government data"}
