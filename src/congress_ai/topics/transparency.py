"""Topic: government transparency and ethics, and Congress's own capacity to govern (slug congress-transparency; its
name and Buttondown tag are in config). The congressional capacity topic was folded into this one on Nov 30, 2026:
one weekly email, because readers who follow one follow the other.

Transparency and ethics: what the public can see of government and the rules that keep officials honest (FOIA, open
government and government data, the transparency of Congress itself, federal records and the National Archives,
classification and declassification, whistleblowers, inspectors general, ethics (the Office of Government Ethics,
financial disclosure, stock trading by members and officials, conflicts of interest, gifts, the revolving door, the
Hatch Act, the House and Senate ethics committees), lobbying and FARA disclosure, and campaign-finance disclosure.
The Privacy Act has its own topic.

Congress's own capacity: legislative branch appropriations; member and staff pay, staffing and retention; the
support agencies (CRS, GAO, CBO, GPO, the Library of Congress) and their leadership (a Comptroller General nominee,
the 31 U.S.C. 703 commission); House and Senate rules and procedure (the filibuster, discharge petitions, rules
reform packages, party conference rules); modernization of Congress; oversight tools (subpoenas, contempt); the
power of the purse against the executive (impoundment, rescissions, the Impoundment Control Act); and the
continuity and security of Congress (member security programs, Speech or Debate).

GROUPS is the keyword screen (case-insensitive regexes; (?-i) for case-sensitive). Words that every week's bills use
in passing are left out on their own: "Inspector General" (each spending bill and many program bills tell an IG
to audit something), "transparency" and "accountability", "classified information" and "conflict of interest"
in grant boilerplate. The support agencies' names are in hundreds of bills a week ("the Comptroller General shall
submit a report", "as estimated by the Congressional Budget Office"), so a name counts only with words about the
agency itself (its budget, staff, independence or access to records). "Rescind" is in every spending bill, so only
rescission requests and packages count. The patterns ask instead for the statutes and offices by name, or for the
words that come with a change to them. tests/test_topics.py checks known items both ways.

Every meeting of the committees listed under always_screen_committees in config/congress-transparency.yaml reaches
Claude whatever its words (week.py), and is judged on its content like any item.
"""
from __future__ import annotations

SLUG = "congress-transparency"
# GovInfo full-text phrases for checks/recall_week.py, the independent recall check.
RECALL_PHRASES = ['"Freedom of Information Act"', '"Federal Records Act"', '"Presidential Records Act"', "declassification",
                  "whistleblower", '"Inspector General Act"', '"Office of Government Ethics"', '"financial disclosure"',
                  '"stock trading"', '"STOCK Act"', '"Hatch Act"', '"revolving door"', '"Lobbying Disclosure Act"',
                  '"Foreign Agents Registration Act"', '"Federal Election Commission"', '"campaign finance"',
                  '"Legislative Branch Appropriations"', '"Impoundment Control Act"', "impoundment", "filibuster",
                  '"discharge petition"', '"contempt of Congress"', '"congressional subpoena"', '"Congressional Research Service"',
                  '"Modernization of Congress"', '"continuity of Congress"', '"Capitol Police"', '"power of the purse"',
                  '"Members\' Representational Allowance"', '"congressional staff"', '"Comptroller General"',
                  '"Speech or Debate"']

GROUPS: dict[str, list[str]] = {
    # ---- transparency and ethics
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
    # Transparency of Congress itself and its own legislative data: publishing bill and amendment text, committee
    # transcripts and votes, Congress.gov and access to congressional data. A bare Congress.gov link is not counted
    # (CRS footnotes cite it).
    "congress_open": [
        r"(?:publish\w*|post\w*|make\w* (?:publicly )?available|release\w*)(?s:.{0,60}?)(?:amendment text|text of (?:each|every|all|any) (?:bills?|amendments?)|committee (?:transcripts|votes|roll call votes))",
        r"committee (?:transcripts|votes|roll call votes)(?s:.{0,40}?)(?:online|public(?:ly)?|publish\w*|post\w*)",
        r"(?:congressional|legislative) (?:data|transparency)", r"transparency (?:of|in) Congress",
        r"Congress\.gov(?s:.{0,40}?)(?:moderniz\w*|API|data|website|platform|upgrade\w*)", r"legislative (?:branch )?data",
        r"(?:bill|amendment) text(?s:.{0,40}?)(?:machine-readable|publish\w*|post\w* online|public(?:ly)? available)",
        r"Bulk Data Task Force",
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

    # ---- Congress's own capacity
    # Legislative branch appropriations and the offices they fund. The offices' names alone are in tributes ("worked with
    # the Capitol Police") and the Record's list of communications, so they count only with money or security words.
    "leg_approps": [
        r"Legislative Branch Appropriations", r"legislative branch (?:funding|budget|spending|bill|appropriations)",
        r"Members'? Representational Allowances?", r"Senators'? Official Personnel and Office Expense Account",
        r"Chief Administrative Officer of the House", r"Capitol Police Board",
        r"(?:fund\w*|budget|appropriat\w*|salaries and expenses)(?s:.{0,40}?)(?:Capitol Police|Architect of the Capitol)",
        r"(?:Capitol Police|Architect of the Capitol)(?s:.{0,40}?)(?:salaries and expenses|budget|funding)",
        r"Office of Congressional Workplace Rights", r"House of Representatives(?s:.{0,40}?)salaries and expenses",
    ],
    # Member and staff pay, staffing and retention. Bare "committee staff" and "Senate staff" are in every farewell
    # speech and tribute, so staff count only with pay, retention or staffing words.
    "pay_staff": [
        r"(?:pay|salar\w*|compensation) of Members of Congress", r"Members'? (?:pay|salar\w*)", r"congressional (?:pay|salar\w*)",
        r"Member pay", r"No Budget,? No Pay", r"Salaries of Members",
        r"(?:congressional|House|Senate|Hill|committee) staff(?:ers?)?(?s:.{0,40}?)(?:pay|salar\w*|retention|turnover|pay cap|benefits|shortages?|cuts?)",
        r"(?:pay|salar\w*|retention|turnover|recruit\w*|retain\w*)(?s:.{0,40}?)(?:congressional|House|Senate|Hill|committee) staff",
        r"Congressional Management Foundation",
    ],
    # The support agencies as institutions: their funding, staff, independence and access, not a report they're asked
    # for. "According to the Congressional Budget Office" and "the Comptroller General shall submit" are left out.
    "support": [
        r"Congressional Research Service(?s:.{0,80}?)(?:funding|budget|staffing|director|independence|confidential\w*|workforce|cuts?)",
        r"(?:funding|budget|staffing|staff|cuts|independence|appropriations) (?:of|for|at) (?:the )?(?:Congressional Research Service|Government Accountability Office|Congressional Budget Office|Library of Congress|Government Publishing Office)",
        r"(?:Government Accountability Office|Comptroller General)(?s:.{0,60}?)(?:access to (?:agency )?records|independence|appointment of the Comptroller General)",
        r"Comptroller General of the United States(?s:.{0,40}?)(?:nominat\w*|vacanc\w*)",
        # GAO's leadership: a Comptroller General nominee (Eric Ueland, Senate Homeland Security, Nov 19, 2026, listed
        # among a dozen nominees) and the congressional commission that recommends candidates (31 U.S.C. 703(a)(2))
        r"to be (?:the )?Comptroller General", r"Comptroller General (?:nominee|nomination|vacancy)",
        r"nominat\w*(?s:.{0,40}?)(?:as|for|to be) (?:the )?Comptroller General",
        r"\b31 U\.?\s?S\.?\s?C\.? 703\b", r"section 703 of title 31",
        r"Government Accountability Office(?s:.{0,60}?)salaries and expenses",
        # GAO's decisions that the executive broke the Impoundment Control Act or the Antideficiency Act
        r"(?:GAO|Government Accountability Office)(?s:.{0,40}?)(?:decision|found|ruled|concluded|determined)(?s:.{0,80}?)(?:impound\w*|Antideficiency|withh(?:o|e)ld\w*)",
        r"\b31 U\.?\s?S\.?\s?C\.? 716\b", r"section 716 of title 31",
        r"Librarian of Congress", r"Register of Copyrights", r"Director of the Government Publishing Office",
        r"Director of the Congressional Budget Office", r"Office of Technology Assessment",
        r"Library of Congress(?s:.{0,60}?)salaries and expenses", r"Congressional Budget Office(?s:.{0,60}?)salaries and expenses",
        r"Congressional Budget Office(?s:.{0,40}?)(?:independence|scor(?:e|ing) (?:rules|conventions|method\w*))",
        r"Congressional Budget and Impoundment Control Act(?s:.{0,40}?)(?:is|are) amended",
    ],
    # House and Senate rules and procedure. Cloture motions and unanimous-consent requests cite Rule XXII every day, so
    # the Senate's rules count only when changed or debated.
    "procedure": [
        r"filibuster\w*", r"cloture (?:rule|reform|threshold)", r"nuclear option", r"discharge petitions?", r"motion to discharge",
        r"rules? of the House(?s:.{0,40}?)(?:is amended|are amended|amend\w*|change\w*)",
        r"Standing Rules of the Senate(?s:.{0,20}?)(?:is|are) amended", r"(?:amend\w*|chang\w*|reform\w*)(?s:.{0,40}?)(?:the )?Standing Rules of the Senate",
        r"(?:House|Senate) rules (?:changes?|package|reform)", r"rules package", r"(?:changed?|changing) the (?:Senate'?s?|House'?s?) rules",
        r"(?:changed?|changing) the rules of the (?:Senate|House)", r"precedent of the Senate", r"confirmation process",
        r"nominees in batches", r"nominees en bloc",
        r"motion to vacate", r"regular order", r"proxy voting", r"remote voting", r"Byrd rule",
        r"blanket holds?", r"holds? on (?:nominees|nominations)", r"en bloc (?:confirmations?|consideration of nominations)",
        # rules reform packages (Merkley-Daines: cloture, post-cloture time, the intervening day) and party rules
        # (not "all postcloture time expire", in the Senate's unanimous-consent orders every day)
        r"(?:reduc\w*|reform\w*|limit\w*|cut\w*|chang\w*|shorten\w*)(?s:.{0,40}?)post-?cloture", r"post-?cloture (?:debate|time) (?:reform|limits?|rules?)",
        r"intervening day", r"(?:Senate|House) rules reforms?",
        r"reform\w*(?s:.{0,40}?)(?:the )?(?:cloture|filibuster) rules?",
        r"(?:Republican|Democratic) (?:Conference|Caucus) rules?", r"rules of the (?:Republican|Democratic) (?:Conference|Caucus)",
    ],
    # Modernization of Congress and its operations and technology, continuity and security. Congress's own legislative
    # data (Congress.gov, bill text, committee transcripts) is under congress_open above.
    "modernization": [
        r"Modernization of Congress", r"Modernization Subcommittee", r"Select Committee on the Modernization",
        r"congressional (?:modernization|capacity|operations|continuity|reform)", r"modernizing Congress",
        r"continuity of (?:Congress|the House|the Senate)", r"(?:Article One|Article I) (?:powers?|authorit\w*|branch)",
        r"(?:security|protection|safety) of (?:Members of Congress|Senators|lawmakers|the Capitol)", r"(?:Member|congressional) security",
        r"threats against (?:Members of Congress|lawmakers|Senators)", r"vacanc\w* in the (?:House|Senate)",
        r"(?:Congress|this institution) (?:is|has been) broken", r"(?:functioning|dysfunctional|broken) Congress",
        # member security as an institution (protection programs, not tributes to the Capitol Police), Speech or Debate,
        # and surveillance of members' and staff's communications
        r"Sergeant at Arms(?s:.{0,60}?)(?:security|protect\w*) (?:program|funding|allowance|detail)s?",
        r"(?:residential|district office|home) security(?s:.{0,40}?)(?:Members|Senators|lawmakers)",
        r"(?:Members|Senators|lawmakers)'?(?s:.{0,40}?)(?:residential|district office|home) security",
        r"Capitol Police(?s:.{0,40}?)(?:protective (?:details?|services?|operations)|threat assessment)",
        r"Speech or Debate", r"(?:surveil\w*|monitor\w*|spy\w*|wiretap\w*|subpoena\w*)(?s:.{0,60}?)(?:communications|emails?|phone records|data) of (?:Members|Senators|lawmakers|congressional staff)",
        r"(?:Members|Senators|lawmakers|congressional staff)'? (?:communications|emails?|phone records)(?s:.{0,40}?)(?:surveil\w*|monitor\w*|spied|seized|obtained)",
        r"Committee on House Administration(?s:.{0,60}?)(?:moderniz\w*|technolog\w*|digital)",
    ],
    # Oversight tools: subpoenas, contempt, executive privilege, access to information.
    "oversight": [
        r"congressional subpoenas?", r"subpoena\w*(?s:.{0,60}?)(?:Committee on|Congress|House|Senate)\b", r"(?:Committee|Congress|House|Senate)(?s:.{0,60}?)subpoena\w*",
        r"contempt of Congress", r"inherent contempt", r"held in contempt(?s:.{0,40}?)Congress", r"executive privilege",
        r"\b2 U\.?\s?S\.?\s?C\.? 19[2-4]\b", r"oversight (?:authority|power|responsibilit\w*) of (?:the )?Congress",
        # contempt and subpoena enforcement, and the executive limiting testimony or contractors' answers to Congress
        r"statutory contempt", r"criminal contempt(?s:.{0,40}?)(?:Congress|congressional)", r"enforce\w* (?:of )?(?:a |the |its |congressional )?subpoenas?",
        r"(?:bar\w*|prohibit\w*|block\w*|restrict\w*|limit\w*|prevent\w*|forbid\w*)(?s:.{0,60}?)(?:testify\w*|testimony)(?s:.{0,40}?)(?:Congress|congressional|committees?)\b",
        r"contractors?(?s:.{0,60}?)(?:respond\w*|answer\w*|comply\w*)(?s:.{0,30}?)(?:to |with )?(?:congressional|Congress'?s?) (?:oversight|requests?|inquir\w*)",
        r"(?:stonewall\w*|obstruct\w*|ignor\w*|defy\w*|defi\w*)(?s:.{0,40}?)(?:congressional|Congress'?s?) (?:oversight|requests?|subpoenas?)",
    ],
    # The power of the purse against the executive: impoundment, rescissions, apportionment, pocket rescissions.
    # Not "impound" alone (reservoirs impound water) or "apportionment" alone (House seats, water compacts, taxes).
    "purse": [
        r"Impoundment Control Act", r"power of the purse",
        r"impoundments?(?s:.{0,40}?)(?:funds|appropriat\w*|budget|spending|President|Administration|OMB)",
        r"(?:illegal|unlawful|unconstitutional|pocket|President'?s?|Administration'?s?|Trump'?s?) impound\w*", r"impound\w* (?:of )?(?:appropriated )?funds",
        r"rescissions? (?:package|request|bill|message|proposal)", r"pocket rescission\w*", r"special message",
        r"deferrals? of budget authority", r"apportionment of (?:appropriations|funds|budget authority)",
        r"(?:OMB|Office of Management and Budget)(?s:.{0,60}?)apportion\w*", r"apportion\w*(?s:.{0,60}?)(?:OMB|Office of Management and Budget)",
        r"\b31 U\.?\s?S\.?\s?C\.? 15(?:1[1-9])\b", r"Antideficiency Act",
        r"(?:withh(?:o|e)ld\w*|freez\w*|cancel\w*|refus\w* to spend)(?s:.{0,40}?)(?:appropriated funds|funds appropriated by Congress|money Congress appropriated)",
        r"\b2 U\.?\s?S\.?\s?C\.? 68[1-8]\b",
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
    "legislative branch": r"legislative branch",
    "Congress itself": r"(?:the )?Congress'?s? (?:ability|capacity|role|authority)",
    "subpoena": r"subpoena\w*",
    "GAO": r"Government Accountability Office|Comptroller General",
    "CBO": r"Congressional Budget Office",
    "CRS": r"Congressional Research Service",
    "Library of Congress": r"Library of Congress",
    "rescind": r"rescin\w*|rescission\w*",
    "shutdown": r"shutdown|lapse in appropriations|continuing resolution",
    "rules": r"\brules? of the (?:House|Senate)\b|\brules committee\b",
    "cloture": r"cloture",
    "staff": r"\bstaff(?:ers?)?\b",
    "Capitol": r"\bCapitol\b",
    "separation of powers": r"separation of powers|Article I\b",
}

# Congressional Record text breaks lines mid-phrase ("Freedom of\nInformation Act"), so a space in a pattern above
# matches any run of whitespace.
GROUPS = {g: [p.replace(" ", r"\s+") for p in ps] for g, ps in GROUPS.items()}

# Labels, prompt wording, model and caps, and the committees whose meetings always pass, are in config/<slug>.yaml.

GROUP_LABEL = {"foia": "FOIA", "open_gov": "Open government and government data",
               "records": "Records, archives and classification", "whistleblower": "Whistleblowers",
               "ig": "Inspectors general", "ethics": "Ethics, financial disclosure and stock trading",
               "lobbying": "Lobbying and foreign agents", "campaign_finance": "Campaign-finance disclosure",
               "congress_open": "Open government and government data",
               "leg_approps": "Legislative branch appropriations", "pay_staff": "Member and staff pay and staffing",
               "support": "Support agencies", "procedure": "Rules and procedure",
               "modernization": "Modernization, continuity and security",
               "oversight": "Oversight tools", "purse": "Power of the purse"}
