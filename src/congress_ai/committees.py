"""Short committee names for email lines: "House Oversight and Government Reform Subcommittee on X" -> "House Oversight".

Rows come from Congress.gov's committee list for the 119th Congress (checks/build_committees.py drafts them and
saves tests/fixtures/committees-119.json); the short names are hand-edited to what people call each committee.
A committee not in the table is shown under its full name.
"""
import re

# (system code, chamber, Congress.gov name, short name as shown)
TABLE = [
    # House
    ("hsag00", "House", "Agriculture Committee", "House Agriculture"),
    ("hsap00", "House", "Appropriations Committee", "House Appropriations"),
    ("hsas00", "House", "Armed Services Committee", "House Armed Services"),
    ("hsba00", "House", "Financial Services Committee", "House Financial Services"),
    ("hsbu00", "House", "Budget Committee", "House Budget"),
    ("hsed00", "House", "Education and Workforce Committee", "House Education and Workforce"),
    ("hsfa00", "House", "Foreign Affairs Committee", "House Foreign Affairs"),
    ("hsgo00", "House", "Oversight and Government Reform Committee", "House Oversight"),
    ("hsha00", "House", "Committee on House Administration", "House Administration"),
    ("hshm00", "House", "Homeland Security Committee", "House Homeland Security"),
    ("hsif00", "House", "Energy and Commerce Committee", "House Energy and Commerce"),
    ("hsii00", "House", "Natural Resources Committee", "House Natural Resources"),
    ("hlig00", "House", "Intelligence (Permanent Select) Committee", "House Intelligence"),
    ("hsju00", "House", "Judiciary Committee", "House Judiciary"),
    ("hspw00", "House", "Transportation and Infrastructure Committee", "House Transportation and Infrastructure"),
    ("hsru00", "House", "Rules Committee", "House Rules"),
    ("hssm00", "House", "Small Business Committee", "House Small Business"),
    ("hsso00", "House", "Ethics Committee", "House Ethics"),
    ("hssy00", "House", "Science, Space, and Technology Committee", "House Science"),
    ("hsvr00", "House", "Veterans' Affairs Committee", "House Veterans' Affairs"),
    ("hswm00", "House", "Ways and Means Committee", "House Ways and Means"),
    ("hlzs00", "House", "Select Committee on the Strategic Competition Between the United States and the Chinese "
                        "Communist Party", "House China Select Committee"),
    ("hotl00", "House", "Tom Lantos Human Rights Commission", "Tom Lantos Human Rights Commission"),
    # Senate
    ("ssaf00", "Senate", "Agriculture, Nutrition, and Forestry Committee", "Senate Agriculture"),
    ("ssap00", "Senate", "Appropriations Committee", "Senate Appropriations"),
    ("ssas00", "Senate", "Armed Services Committee", "Senate Armed Services"),
    ("ssbk00", "Senate", "Banking, Housing, and Urban Affairs Committee", "Senate Banking"),
    ("ssbu00", "Senate", "Budget Committee", "Senate Budget"),
    ("sscm00", "Senate", "Commerce, Science, and Transportation Committee", "Senate Commerce"),
    ("sseg00", "Senate", "Energy and Natural Resources Committee", "Senate Energy and Natural Resources"),
    ("ssev00", "Senate", "Environment and Public Works Committee", "Senate Environment and Public Works"),
    ("ssfi00", "Senate", "Finance Committee", "Senate Finance"),
    ("ssfr00", "Senate", "Foreign Relations Committee", "Senate Foreign Relations"),
    ("ssga00", "Senate", "Homeland Security and Governmental Affairs Committee", "Senate Homeland Security"),
    ("sshr00", "Senate", "Health, Education, Labor, and Pensions Committee", "Senate HELP"),
    ("ssju00", "Senate", "Judiciary Committee", "Senate Judiciary"),
    ("ssra00", "Senate", "Rules and Administration Committee", "Senate Rules"),
    ("sssb00", "Senate", "Small Business and Entrepreneurship Committee", "Senate Small Business"),
    ("ssva00", "Senate", "Veterans' Affairs Committee", "Senate Veterans' Affairs"),
    ("slet00", "Senate", "Ethics (Select) Committee", "Senate Ethics"),
    ("slin00", "Senate", "Intelligence (Select) Committee", "Senate Intelligence"),
    ("slia00", "Senate", "Indian Affairs Committee", "Senate Indian Affairs"),
    ("spag00", "Senate", "Aging (Special) Committee", "Senate Aging"),
    ("scnc00", "Senate", "United States Senate Caucus on International Narcotics Control", "Senate Narcotics Caucus"),
    # Joint
    ("jsec00", "Joint", "Joint Economic Committee", "Joint Economic Committee"),
    ("jjec00", "Joint", "Joint Economic Committee", "Joint Economic Committee"),
    ("jhje00", "Joint", "Joint Economic Committee", "Joint Economic Committee"),
    ("jstx00", "Joint", "Joint Committee on Taxation", "Joint Taxation Committee"),
    ("jslc00", "Joint", "Joint Committee on the Library", "Joint Library Committee"),
    ("jspr00", "Joint", "Joint Committee on Printing", "Joint Printing Committee"),
    ("jcse00", "Joint", "Commission on Security and Cooperation in Europe (U.S. Helsinki Commission)",
     "Helsinki Commission"),
    ("jcuc00", "Joint", "U.S.-China Economic and Security Review Commission", "U.S.-China Commission"),
    ("jcpk00", "Joint", "Congressional-Executive Commission on China", "China Commission"),
]


def name_forms(chamber: str, name: str) -> set[str]:
    """The ways a committee's name appears in Congress.gov records: the committee list says "Oversight and
    Government Reform Committee", meetings say "House Oversight and Government Reform"."""
    base = re.sub(r"^Committee on (the )?", "", re.sub(r" Committee$", "", name))
    forms = {name, base, f"Committee on {base}", f"{chamber} Committee on {base}", f"{chamber} {base}",
             f"{chamber} {name}"}
    nopar = re.sub(r"\s*\([^)]*\)", "", base)                      # "Aging (Special)" -> "Aging"
    forms |= {nopar, f"{chamber} {nopar}"}
    if base.startswith(chamber + " "):                             # "House Administration"
        forms.add(base)
    return {" ".join(f.split()) for f in forms}


_claims: dict[str, set[str]] = {}
for _code, _chamber, _name, _short in TABLE:
    for _f in name_forms(_chamber, _name):
        _claims.setdefault(_f.lower(), set()).add(_short)
# a form two committees share ("Judiciary", "Budget" with no chamber) settles nothing: leave it out
FORMS: dict[str, str] = {f: next(iter(s)) for f, s in _claims.items() if len(s) == 1}
_BY_LENGTH = sorted(FORMS, key=len, reverse=True)


def short(name: str) -> tuple[str, bool]:
    """(short name, whether the record named a subcommittee or other unit under the committee). A name that
    matches no committee in TABLE comes back in full."""
    n = " ".join((name or "").split())
    low = n.lower().replace("\u2019", "'")                         # "Veterans’ Affairs"
    for f in _BY_LENGTH:
        if low == f:
            return FORMS[f], False
        if low.startswith(f + " ") or low.startswith(f + ","):
            return FORMS[f], True
    return n, False
