"""Topic: Federal hiring in Congress (slug congress-hiring). Wednesday email.

Changes to how the federal government hires and manages its civilian workforce: hiring authorities (direct
hire, excepted service, Pathways, term and temporary appointments, agency-specific authorities in big bills),
Schedule Policy/Career and Schedule F, veterans' preference, probationary periods, RIFs and hiring freezes,
the competitive service and merit system principles, OPM and MSPB authority, the SES, pay and locality pay,
telework, USAJOBS and assessments, and security clearances as a hiring barrier.

GROUPS is the keyword screen (case-insensitive regexes; (?-i) for case-sensitive). It leans on the language
statutes actually use, e.g. "without regard to the provisions of title 5 governing appointments in the
competitive service", because agency hiring authorities in authorization and appropriations bills rarely
say "hiring". Precision matters more here than for the AI topic, so Claude is told to keep only items that
change or substantively discuss federal hiring or workforce rules. tests/test_recall.py checks known items.
"""
from __future__ import annotations

SLUG = "congress-hiring"
TAG = "Federal hiring in Congress"
SCHEDULE = "Wednesdays 21:00 UTC"
# GovInfo full-text phrases for checks/recall_week.py, the independent recall check.
RECALL_PHRASES = ['"direct hire"', '"excepted service"', '"Schedule F"', '"Schedule Policy/Career"', '"probationary period"',
                  '"reduction in force"', '"hiring freeze"', '"veterans\' preference"', '"Office of Personnel Management"',
                  '"Senior Executive Service"', '"locality pay"', "telework", "USAJOBS", '"competitive service"',
                  '"security clearance"', '"merit system principles"', '"Merit Systems Protection Board"',
                  '"federal employees"', '"civil service"']

GROUPS: dict[str, list[str]] = {
    # Hiring authorities, including the statutory phrasing of agency-specific ones in big bills.
    "authorities": [
        r"direct[- ]hir\w*", r"excepted service", r"competitive service", r"noncompetitive(?:ly)? (?:appoint|hir|eligib)\w*",
        r"hiring authorit\w*", r"appointing authorit\w*", r"appointment authorit\w*", r"pathways (?:program|intern)\w*",
        r"recent graduates? program", r"presidential management fellow\w*", r"term appointments?",
        r"federal internships?", r"internships? (?:in|at|with|within) (?:a |an |the )?(?:federal |executive )?(?:agenc|department|government)",
        r"temporary appointments?", r"schedule [ABCD] (?:appointment|position|authority|of)\w*", r"special hiring",
        r"(?:appoint|hire|employ)\w* .{0,80}without regard to .{0,120}(?:title 5|chapter 33|competitive service|section 3309)",
        r"without regard to the provisions of title 5[^.]{0,80}appointments?",
        r"subchapter I of chapter 33", r"\bsections? 33(?:0[1-9]|1[0-9]|2[0-9]|3[0-9])\b", r"\b5 U\.?S\.?C\.? 33\d\d\b",
        r"expedited hiring", r"time[- ]to[- ]hire", r"hiring (?:process|reform|practices)",
    ],
    # Schedule Policy/Career (the 2025 rule) and Schedule F (the 2020 executive order), and their statutory hooks.
    "schedule_f": [
        r"schedule (?:policy/career|policy career|f)\b", r"policy[- ]influencing", r"policy[- ]determining",
        r"confidential, policy-determining", r"section 7511", r"7511\(b\)\(2\)", r"saving the civil service",
    ],
    # Veterans' preference.
    "veterans_pref": [r"veterans'? preference", r"preference eligibles?", r"\bsections? 3309\b", r"\bsection 2108\b"],
    # Probationary periods, removals, adverse actions, appeals.
    "probation_removal": [
        r"probationary period", r"probationary (?:employees?|status)", r"trial period", r"adverse actions?",
        r"chapter 75 of title 5", r"chapter 43 of title 5", r"merit systems protection board", r"(?-i:\bMSPB\b)",
        r"removal (?:of|from) (?:the )?(?:federal )?(?:employees?|service)",
        # narrow forms: bare "for cause" and "at will" hit dozens of unrelated bills a week
        r"(?:removal|removable|remove\w*) for cause|for-cause (?:removal|protections?)", r"at-will employ\w*|employed at will",
    ],
    # Layoffs, RIFs, hiring freezes, deferred resignation.
    "rif_freeze": [
        r"reductions? in force", r"(?-i:\bRIFs?\b)", r"layoffs?", r"furlough\w*", r"hiring freeze", r"freeze on hiring",
        r"deferred resignation", r"workforce reductions?", r"reorganization plans?", r"separation incentive",
        r"voluntary early retirement", r"\bVERA\b|\bVSIP\b",
        # added after the recall set's "Rightsizing Government" hearing title missed
        r"rightsiz\w*",
    ],
    # The civil service system: merit principles, OPM, prohibited personnel practices, unions, classification.
    "merit_opm": [
        r"merit system principles?", r"prohibited personnel practices?", r"office of personnel management",
        r"(?-i:\bOPM\b)", r"civil service", r"federal workforce", r"federal employees?", r"federal civilian employees?",
        r"collective bargaining .{0,60}(?:federal|agenc)", r"chapter 71 of title 5", r"federal labor relations", r"official time", r"classification of positions", r"position classification",
        r"chief human capital officers?", r"human capital",
    ],
    # Senior Executive Service.
    "ses": [r"senior executive service", r"(?-i:\bSES\b)", r"senior level positions?"],
    # Pay.
    "pay": [r"locality pay", r"general schedule", r"pay (?:raise|increase|adjustment|freeze|parity|cap)", r"special rates? of pay",
            r"critical pay", r"basic pay", r"rates? of pay", r"\bsection 53\d\d\b", r"\bFEPCA\b", r"pay comparability",
            # added after the recall set's VA bonus-payment hearing title missed
            r"bonus (?:payments?|pay)", r"employee bonus\w*", r"bonuses? (?:for|to) (?:\w+ )?employees"],
    # Telework and return to office.
    "telework": [r"telework\w*", r"remote work", r"return[- ]to[- ](?:the[- ])?office", r"in-person work", r"official duty station"],
    # USAJOBS, assessments, qualifications.
    "assessment": [
        r"\bUSAJOBS\b", r"\bUSA Hire\b", r"subject[- ]matter expert", r"\bSME-?QA\b", r"rule of (?:three|many)",
        r"category rating", r"skills?[- ]based hiring", r"qualifications? (?:standards?|requirements?)",
        r"self-assessment questionnaires?", r"job announcements?", r"vacancy announcements?", r"shared certificates?",
        r"degree requirements?",
    ],
    # Security clearances as a hiring barrier.
    "clearance": [r"security clearances?", r"background investigations?", r"suitability (?:determinations?|adjudications?|reviews?|for (?:federal )?employment)", r"trusted workforce",
                  r"clearance (?:backlog|process|reciprocity)"],
}

# EXPLORATION TIER: looser terms, NOT used to select items. See topics/ai.py for how exploration works.
BROAD: dict[str, str] = {
    "personnel": r"personnel",
    "employee": r"\bemployees?\b",
    "workforce": r"workforce",
    "staffing": r"staffing|understaff\w*|vacanc\w*",
    "appoint": r"appoint\w*",
    "hire": r"\bhir(?:e|es|ed|ing)\b",
    "recruit/retain": r"recruit\w*|retention|retain\w*",
    "agency head": r"head of (?:the|an|each) agency",
    "career": r"\bcareer\b",
    "political appointee": r"political appointees?|noncareer",
    "accountability": r"accountab\w*",
    "performance": r"performance (?:management|appraisal|ratings?|plans?)",
    "bonus/incentive": r"bonus\w*|incentive pay|recruitment incentive|retention incentive",
    "student loan repayment": r"student loan repayment",
    "training": r"training program|apprentice\w*",
    "veteran": r"\bveterans?\b",
    "contractor": r"contractors?",
    "union": r"\bunions?\b|labor organization",
    "whistleblower": r"whistleblow\w*",
    "efficiency": r"efficien\w*|DOGE",
    "shutdown": r"shutdown|lapse in appropriations",
    "retirement": r"retirement|annuit\w*|FERS|CSRS",
    "health benefits": r"FEHB|health benefits",
    "leave": r"paid leave|annual leave|sick leave|administrative leave",
    "detail/transfer": r"\bdetail(?:ed|ee)?s?\b|reassign\w*|relocat\w*",
}

# The closed set of labels: definition given to Claude, and the regex its quote must match (Appropriations:
# the title). Specific labels first; "Federal workforce, other" catches real changes that fit none of them.
LABELS: dict[str, tuple[str, str]] = {
    "Hiring authorities": (
        "New or changed authority to appoint people: direct hire, excepted service, noncompetitive or expedited "
        "appointment, term or temporary appointments, Pathways and internships, Schedule A-D, or an agency allowed "
        "to hire without regard to competitive-service rules.",
        r"direct[- ]hir|excepted service|appoint|\bhir(?:e|es|ed|ing)\b|noncompetitive|term|temporary|internship|"
        r"pathways|schedule [ABCD]\b|without regard to|competitive service|33\d\d|employ"),
    "Schedule Policy/Career and Schedule F": (
        "Placing positions in Schedule Policy/Career or Schedule F, or limiting that, and the related "
        "policy-influencing position rules.",
        r"schedule (?:policy/career|policy career|f)\b|policy[- ]influencing|policy[- ]determining|7511|"
        r"confidential|reclassif|transfer of positions"),
    "Veterans' preference": (
        "Veterans' preference in hiring, retention or layoffs, and who counts as preference eligible.",
        r"veteran|preference eligible|3309|2108|3313|3326"),
    "Probation, removals and appeals": (
        "Probationary or trial periods, removals and adverse actions, performance-based actions, and appeal "
        "rights, including at the MSPB.",
        r"probation|trial period|remov|adverse action|chapter 75|chapter 43|appeal|merit systems protection|MSPB|"
        r"terminat|disciplin|for[- ]cause|at[- ]will|performance"),
    "Layoffs, RIFs and hiring freezes": (
        "Reductions in force, layoffs, furloughs, hiring freezes, deferred resignation, workforce cuts or "
        "reorganizations that move or cut staff.",
        r"reductions? in force|\bRIF|layoff|furlough|freeze|separat|reduction|downsiz|deferred resignation|"
        r"reorganiz|eliminat"),
    "Merit system, OPM and MSPB authority": (
        "The competitive service and merit system principles, prohibited personnel practices, and the powers "
        "of OPM and the MSPB over the civil service.",
        r"merit|competitive service|prohibited personnel|Office of Personnel Management|\bOPM\b|"
        r"Merit Systems Protection|civil service|2301|2302|title 5"),
    "Senior Executive Service": (
        "Rules for the SES and senior-level positions.",
        r"senior executive|\bSES\b|senior[- ]level"),
    "Pay and locality pay": (
        "Federal civilian pay rates and raises, locality pay, special rates, pay caps and pay incentives.",
        r"\bpay\b|salar|compensat|locality|general schedule|wage|bonus|incentive|53\d\d|rates?"),
    "Telework and return to office": (
        "Telework, remote work and in-person work requirements for federal employees.",
        r"telework|remote|in-person|office|duty station"),
    "Hiring process and assessments": (
        "How applicants are assessed and selected: USAJOBS, USA Hire, subject-matter-expert qualification "
        "assessments, rule of many, category rating, qualification standards, degree requirements, time to hire.",
        r"USAJOBS|assess|USA Hire|subject[- ]matter|rule of|category rating|time[- ]to[- ]hire|announcement|"
        r"applicant|qualif|resume|résumé|certificat|degree|skills?"),
    "Security clearances": (
        "Security clearances, background investigations and suitability as a barrier or step in hiring.",
        r"clearance|background investigation|suitab|vetting|adjudicat|trusted workforce"),
    "Federal workforce, other": (
        "Another change to federal civilian employment rules, workforce size or structure, or union rights "
        "that none of the labels above fits.",
        r"employ|workforce|personnel|civil serv|union|bargaining|official time|position|staff"),
    "Appropriations language": (
        "Spending bills or continuing resolutions that set hiring, staffing or pay rules for agencies.",
        r"appropriation|continuing"),   # checked against the title, not the quote
}

SCOPE = ("a weekly email for readers who know federal hiring well, on what Congress did that changes how the "
         "federal government hires and manages its civilian workforce")
KEEP_RULE = ("keep: true only if the item changes, proposes to change, or substantively discusses federal civilian "
             "hiring or workforce rules (an agency's authority to appoint, pay, remove or lay off its employees "
             "counts, even inside a large bill). Do not keep items that only mention federal employees in passing, "
             "such as a penalty that applies to \"officers and employees of the United States\", a reporting "
             "requirement on an agency, military personnel rules for service members, contractor staffing, or "
             "state and private-sector jobs. A provision that only sets or funds a number of positions (\"the Attorney "
             "General may hire 650 investigators\") is staffing, not a hiring authority: it is at most a passing mention.")
CENTRALITY_EXAMPLES = (
    '"main subject": the item is mainly about federal hiring or the federal workforce (a probationary-period bill, '
    'a hearing on USAJOBS, a floor speech about RIFs).\n'
    '  "substantial part": a section of a broader bill grants or changes a hiring authority, pay rule or personnel '
    'rule for an agency\'s civilian workforce (a direct-hire section in a defense authorization bill). Treat any '
    'section that grants an agency authority to appoint people as at least a substantial part.\n'
    '  "passing mention": a line in an item mainly about something else (an agency told to report on staffing).')
SUMMARY_FOCUS = "for federal hiring or the federal civilian workforce"
QUOTE_RULE = ("one sentence or clause from the passages that best shows the first label applies. For a section "
              "that grants or changes a hiring authority, quote the words that grant it (for example \"may appoint "
              "... without regard to ...\")")
FALSE_HITS = ('"term" in a contract, "temporary appointment" of a court officer, "suitability" of a site, "internship" '
              'at a private company, military "personnel" rules')

LABEL_PRIORITY = ("Hiring authorities", "Schedule Policy/Career and Schedule F", "Probation, removals and appeals",
                  "Layoffs, RIFs and hiring freezes", "Veterans' preference", "Hiring process and assessments",
                  "Merit system, OPM and MSPB authority", "Senior Executive Service", "Security clearances",
                  "Pay and locality pay", "Telework and return to office", "Federal workforce, other",
                  "Appropriations language")
PROMOTE_LABELS: tuple[str, ...] = ()
# The lead must be a change to how the government hires: only items whose first label is one of these can lead.
LEAD_LABELS = ("Hiring authorities", "Schedule Policy/Career and Schedule F", "Veterans' preference",
               "Probation, removals and appeals", "Layoffs, RIFs and hiring freezes", "Hiring process and assessments",
               "Merit system, OPM and MSPB authority", "Security clearances")
# A hiring authority granted inside a big bill can lead even though the bill is about something else.
LEAD_SUBSTANTIAL_LABELS = ("Hiring authorities", "Schedule Policy/Career and Schedule F", "Veterans' preference",
                           "Probation, removals and appeals", "Layoffs, RIFs and hiring freezes")

GROUP_LABEL = {"authorities": "Hiring authorities", "schedule_f": "Schedule Policy/Career and Schedule F",
               "veterans_pref": "Veterans' preference", "probation_removal": "Probation, removals and appeals",
               "rif_freeze": "Layoffs, RIFs and hiring freezes", "merit_opm": "Merit system, OPM and MSPB authority",
               "ses": "Senior Executive Service", "pay": "Pay and locality pay", "telework": "Telework and return to office",
               "assessment": "Hiring process and assessments", "clearance": "Security clearances"}
