"""Builds tests/fixtures/recall/congress-transparency/ and congress-capacity/: known items for the two topics not yet sent.

Bills: one named text version each (GovInfo package id below), gzipped (public domain), with the title from GPO's
BILLSTATUS XML. Both come from GovInfo addresses that need no API key. The positives are 119th Congress bills found by
GovInfo title searches (stock trading, FOIA, inspectors general, impoundment, the Senate's rules, legislative branch
appropriations) and bills from the week of 2026-11-16 read by hand; the negatives are bills from that week that an
early version of the screen passed (a NAICS "Classification System", carbon "stocks", consumer "disclosures", bills
referred to the Committee on House Administration, an expedited-procedure section citing Rule XXII).

Run by hand: python checks/build_recall_set_governance.py
"""
import gzip
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from congress_common import http  # noqa: E402

from congress_ai import sources, topics  # noqa: E402

ROOT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "recall"
http.UA = {"User-Agent": "congress-ai-weekly (github.com/abigailhaddad/congress-ai-weekly)"}

SETS = {
    "congress-transparency": {
        # package id: why (positives first, then "NOT in scope: ..." negatives)
        "BILLS-119hr7008ih": "Ethics, financial disclosure and stock trading: Stop Insider Trading Act (House, January 2026)",
        "BILLS-119hr11142ih": "Ethics, financial disclosure and stock trading: Stop Insider Trading Act (House, November 2026)",
        "BILLS-119s1498rs": "Ethics, financial disclosure and stock trading: HONEST Act, stock trading by members",
        "BILLS-119sres708ats": "Ethics, financial disclosure and stock trading: Senate rule barring trading on prediction markets",
        "BILLS-119hr1099ih": "FOIA: CLEAR Act",
        "BILLS-119s3687is": "Inspectors general: Inspectors General Independence Act",
        "BILLS-119s5725is": "Whistleblowers: Expanding Whistleblower Protections for Contractors Act",
        "BILLS-119hr11102ih": "Open government and government data: subaward reporting under the Federal Funding Accountability and Transparency Act",
        "BILLS-119hr11075ih": "Open government and government data: No Secret Deals Act, nondisclosure agreements with government",
        "BILLS-119hr11131ih": "NOT in scope: a workplace safety bill citing the North American Industry Classification System.",
        "BILLS-119hr11089ih": "NOT in scope: a coastal restoration bill measuring carbon stocks.",
        "BILLS-119s5767is": "NOT in scope: student loan disclosures to borrowers.",
    },
    "congress-capacity": {
        "BILLS-119hr9010rh": "Legislative branch appropriations: Legislative Branch Appropriations Act, 2027",
        "BILLS-119s515is": "Power of the purse: repeal of the Impoundment Control Act",
        "BILLS-119s5377is": "Power of the purse: procedures under the Congressional Budget and Impoundment Control Act",
        "BILLS-119s2067is": "Power of the purse: Rescissions Act of 2025",
        "BILLS-119hr6101ih": "Support agencies: CBO Oversight Act",
        "BILLS-119sres379is": "Rules and procedure: Standing Rules of the Senate, en bloc consideration of nominations",
        "BILLS-119hres1439ih": "Rules and procedure: the Senate's cloture and filibuster rules",
        "BILLS-119hr11049ih": "NOT in scope: a campaign-finance bill whose only capacity words are its referral to the Committee on House Administration.",
        "BILLS-119hr11143ih": "NOT in scope: a voter ID bill referred to the Committee on House Administration.",
        "BILLS-119hr11124ih": "NOT in scope: an expedited-procedure section that cites Rule XXII and each House's rulemaking power.",
    },
}


def title(key: str) -> str:
    c, t, n = key.split("-")
    x = http.get(f"https://www.govinfo.gov/bulkdata/BILLSTATUS/{c}/{t}/BILLSTATUS-{c}{t}{n}.xml")
    return html.unescape(re.search(r"<title>(.*?)</title>", x, re.S).group(1))


def key_of(pkg: str) -> str:
    m = sources.PKG.match(pkg)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"


def main():
    for slug, rows_in in SETS.items():
        t = topics.use(slug)
        out = ROOT / slug
        out.mkdir(parents=True, exist_ok=True)
        rows = []
        for pkg, why in rows_in.items():
            k = key_of(pkg)
            text = sources.bill_text(pkg)
            (out / f"{pkg}.txt.gz").write_bytes(gzip.compress(text.encode(), mtime=0))
            rows.append({"id": k, "kind": "bill", "title": title(k), "text_file": f"{pkg}.txt.gz", "why": why,
                         "url": sources.bill_url(k), "expect": "negative" if why.startswith("NOT in scope") else "positive"})
        (out / "recall_set.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
        for r in rows:
            src = r["title"] + "\n" + gzip.decompress((out / r["text_file"]).read_bytes()).decode()
            print(slug, r["expect"], r["id"], r["title"][:60], "|", sorted(t.groups(src)))


if __name__ == "__main__":
    main()
