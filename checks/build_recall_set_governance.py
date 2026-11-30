"""Builds tests/fixtures/recall/congress-transparency/: known items for the transparency, ethics and congressional
capacity email (the congressional capacity topic was folded into it on Nov 30, 2026; its rows are here).

Bills: one named text version each (GovInfo package id below), gzipped (public domain), with the title from GPO's
BILLSTATUS XML. Both come from GovInfo addresses that need no API key. The positives are 119th Congress bills found by
GovInfo title searches (stock trading, FOIA, inspectors general, impoundment, the Senate's rules, legislative branch
appropriations) and bills from the week of 2026-11-16 read by hand; the negatives are bills from that week that an
early version of the screen passed (a NAICS "Classification System", carbon "stocks", consumer "disclosures", a bill
referred to the Committee on House Administration, an expedited-procedure section citing Rule XXII). Added Nov 30, 2026
for areas added then: the House rules package, a contempt-of-Congress resolution, and the Senate
Homeland Security hearing of Nov 19, 2026 (the Office of Government Ethics director, four inspectors general and a
Comptroller General nominee; MEETINGS: the meeting's title, witnesses and documents, as week.py screens them;
Congress.gov's API, so CONGRESS_API_KEY is needed). H.R. 11049, the Government by the People Act, was a negative for
the capacity screen (its only capacity words were its referral to the Committee on House Administration); it is a
campaign-finance bill, which the merged screen passes for Claude to judge, so it is no longer in the set.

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
        "BILLS-119hr9010rh": "Legislative branch appropriations: Legislative Branch Appropriations Act, 2027",
        "BILLS-119s515is": "Power of the purse: repeal of the Impoundment Control Act",
        "BILLS-119s5377is": "Power of the purse: procedures under the Congressional Budget and Impoundment Control Act",
        "BILLS-119s2067is": "Power of the purse: Rescissions Act of 2025",
        "BILLS-119hr6101ih": "Support agencies: CBO Oversight Act",
        "BILLS-119sres379is": "Rules and procedure: Standing Rules of the Senate, en bloc consideration of nominations",
        "BILLS-119hres1439ih": "Rules and procedure: the Senate's cloture and filibuster rules",
        "BILLS-119hres5eh": "Rules and procedure: the House rules package for the 119th Congress",
        "BILLS-119hres1543eh": "Oversight tools: recommending that the House find a witness in contempt of Congress",
        "BILLS-119hr11131ih": "NOT in scope: a workplace safety bill citing the North American Industry Classification System.",
        "BILLS-119hr11089ih": "NOT in scope: a coastal restoration bill measuring carbon stocks.",
        "BILLS-119s5767is": "NOT in scope: student loan disclosures to borrowers.",
        "BILLS-119hr11143ih": "NOT in scope: a voter ID bill referred to the Committee on House Administration.",
        "BILLS-119hr11124ih": "NOT in scope: an expedited-procedure section that cites Rule XXII and each House's rulemaking power.",
    },
}


MEETINGS = {
    "congress-transparency": {
        "senate-338833": "Ethics, inspectors general and support agencies: the Office of Government Ethics director, four "
                         "inspectors general and Eric Ueland's nomination to be Comptroller General, in a hearing on a "
                         "dozen nominees",
    },
}


def meeting_text(chamber: str, event: str) -> tuple[str, str]:
    """Title, and the text week.py screens: title, witnesses and meeting documents."""
    m = http.get(f"https://api.congress.gov/v3/committee-meeting/119/{chamber}/{event}", {"format": "json"},
                 key="congress")["committeeMeeting"]
    wit = [" ".join(x for x in (w.get("name"), w.get("position"), w.get("organization")) if x) for w in m.get("witnesses") or []]
    docs = [d.get("description") or d.get("name") or "" for d in m.get("meetingDocuments") or []]
    return m.get("title") or "", "\n".join(wit + docs)


def title(key: str) -> str:
    c, t, n = key.split("-")
    x = http.get(f"https://www.govinfo.gov/bulkdata/BILLSTATUS/{c}/{t}/BILLSTATUS-{c}{t}{n}.xml")
    # the bill's own title (bill/title), not the first <title> in the file: a related bill's comes first when the
    # bill lists related bills (H.Res. 5's first <title> is the Laken Riley Act's)
    import xml.etree.ElementTree as ET
    return html.unescape(ET.fromstring(x.encode()).find("bill/title").text)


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
        for ev, why in MEETINGS.get(slug, {}).items():
            chamber, event = ev.split("-")
            t_, text = meeting_text(chamber, event)
            (out / f"meeting-{ev}.txt.gz").write_bytes(gzip.compress(text.encode(), mtime=0))
            rows.append({"id": f"meeting-{ev}", "kind": "meeting", "title": t_, "text_file": f"meeting-{ev}.txt.gz",
                         "why": why, "url": f"https://www.congress.gov/event/119th-congress/{chamber}-event/{event}",
                         "expect": "positive"})
        (out / "recall_set.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
        for r in rows:
            src = r["title"] + "\n" + gzip.decompress((out / r["text_file"]).read_bytes()).decode()
            print(slug, r["expect"], r["id"], r["title"][:60], "|", sorted(t.groups(src)))


if __name__ == "__main__":
    main()
