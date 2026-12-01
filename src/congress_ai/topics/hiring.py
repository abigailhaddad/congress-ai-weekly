"""Topic: the federal workforce (slug congress-workforce; its name and Buttondown tag are in config). Wednesday email.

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

SLUG = "congress-workforce"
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
    # Benefits and leave (workforce topic, not only hiring).
    "benefits": [r"paid (?:parental |family )?leave", r"(?:annual|sick|bereavement|parental) leave", r"\bFEHB\b|\bFERS\b|\bCSRS\b",
                 r"federal employees'? (?:retirement|health benefits|group life)", r"Federal Employees' Compensation Act",
                 r"thrift savings (?:plan|fund)"],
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

# Labels, prompt wording, model and caps are in config/<slug>.yaml.

GROUP_LABEL = {"authorities": "Hiring authorities", "schedule_f": "Schedule Policy/Career and Schedule F",
               "veterans_pref": "Veterans' preference", "probation_removal": "Probation, removals and appeals",
               "rif_freeze": "Layoffs, RIFs and hiring freezes", "merit_opm": "Merit system, OPM and MSPB authority",
               "ses": "Senior Executive Service", "pay": "Pay and locality pay", "telework": "Telework and return to office",
               "assessment": "Hiring process and assessments", "clearance": "Security clearances",
               "benefits": "Benefits and leave"}
