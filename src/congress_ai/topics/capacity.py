"""Topic: congressional capacity (slug congress-capacity; its name and Buttondown tag are in config). Not on the
Tuesday schedule until it is added there on purpose (see README).

Congress's own ability to govern: legislative branch appropriations; member and staff pay, staffing and retention;
the support agencies (CRS, GAO, CBO, GPO, the Library of Congress); House and Senate rules and procedure (the
filibuster, discharge petitions, rules changes); modernization of Congress; oversight tools (subpoenas, contempt);
the power of the purse against the executive (impoundment, rescissions, the Impoundment Control Act); and the
continuity and security of Congress. Added Nov 30, 2026: GAO's
leadership (a Comptroller General nominee, the 31 U.S.C. 703 commission), rules reform packages and party conference
rules, contempt and subpoena enforcement, member security programs and Speech or Debate, and Congress's own
technology and legislative data.

GROUPS is the keyword screen (case-insensitive regexes; (?-i) for case-sensitive). The support agencies' names
are in hundreds of bills a week ("the Comptroller General shall submit a report", "as estimated by the
Congressional Budget Office"), so a name counts only with words about the agency itself (its budget, staff,
independence or access to records). "Rescind" is in every spending bill, so only rescission requests and
packages count. tests/test_topics.py checks known items both ways.
"""
from __future__ import annotations

SLUG = "congress-capacity"
# GovInfo full-text phrases for checks/recall_week.py, the independent recall check.
RECALL_PHRASES = ['"Legislative Branch Appropriations"', '"Impoundment Control Act"', "impoundment", "filibuster",
                  '"discharge petition"', '"contempt of Congress"', '"congressional subpoena"', '"Congressional Research Service"',
                  '"Modernization of Congress"', '"continuity of Congress"', '"Capitol Police"', '"power of the purse"',
                  '"Members\' Representational Allowance"', '"congressional staff"', '"Comptroller General"',
                  '"Speech or Debate"']

GROUPS: dict[str, list[str]] = {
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
    # Modernization of Congress and its operations, technology, continuity and security.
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
        # Congress's own technology and legislative data
        r"Congress\.gov(?s:.{0,40}?)(?:moderniz\w*|API|data|website|platform|upgrade\w*)", r"legislative (?:branch )?data",
        r"(?:bill|amendment) text(?s:.{0,40}?)(?:machine-readable|publish\w*|post\w* online|public(?:ly)? available)",
        r"committee (?:transcripts|votes)(?s:.{0,40}?)(?:online|public(?:ly)?|publish\w*|post\w*)",
        r"(?:publish\w*|post\w*|release\w*)(?s:.{0,40}?)committee (?:transcripts|votes)", r"Bulk Data Task Force",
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
    "legislative branch": r"legislative branch",
    "Congress itself": r"(?:the )?Congress'?s? (?:ability|capacity|role|authority)",
    "oversight": r"oversight",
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

# Congressional Record text breaks lines mid-phrase ("Impoundment\nControl Act"), so a space in a pattern above
# matches any run of whitespace.
GROUPS = {g: [p.replace(" ", r"\s+") for p in ps] for g, ps in GROUPS.items()}

# Labels, prompt wording, model and caps are in config/<slug>.yaml.

GROUP_LABEL = {"leg_approps": "Legislative branch appropriations", "pay_staff": "Member and staff pay and staffing",
               "support": "Support agencies", "procedure": "Rules and procedure", "modernization": "Modernization, continuity and security",
               "oversight": "Oversight tools", "purse": "Power of the purse"}
