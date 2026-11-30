"""Builds tests/fixtures/recall/: known in-scope items from the 119th Congress that use no AI words.

Bills: the newest text version GovInfo has, saved gzipped (bill text is public domain), with the title.
Hearings: the title as GovInfo's hearing record gives it (CHRG package), since the screen sees titles.
Run once by hand: python checks/build_recall_set.py. Needs CONGRESS_API_KEY.
"""
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from congress_common import http  # noqa: E402
from congress_ai import sources, topics  # noqa: E402

patterns = topics.use("congress-ai")

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "recall" / "congress-ai"

BILLS = {  # key: why it is in scope (topic), checked by hand against its text
    "119-hr-5079": "Critical-infrastructure cybersecurity: reauthorizes the Cybersecurity Information Sharing Act of 2015",
    "119-s-2983": "Critical-infrastructure cybersecurity: extends expired cybersecurity authorities",
    "119-hr-807": "Critical-infrastructure cybersecurity: ransomware response coordination",
    "119-s-245": "Critical-infrastructure cybersecurity: cyber insurance",
    "119-s-5400": "Chip and compute export controls: semiconductor export controls (STRIDE Act)",
    "119-hr-8287": "Chip and compute export controls: Semiconductor Controls Effectiveness Act",
    "119-s-4281": "Chip and compute export controls: multilateral alignment of controls on chipmaking equipment (MATCH Act)",
    "119-hr-8036": "Chip and compute export controls: interagency coordination in export controls",
    "119-s-3741": "Biosecurity and DNA synthesis: Biosecurity Modernization and Innovation Act (gene synthesis)",
    "119-s-3852": "Data centers and energy for AI: GRID Act, rates for data center load",
    "119-s-5645": "Data centers and energy for AI: Data Center Community Empowerment Act",
}
HEARINGS = {  # GovInfo CHRG package: topic
    "CHRG-119hhrg61338": "Critical-infrastructure cybersecurity: reauthorizing cyber information sharing",
    "CHRG-119hhrg60983": "Critical-infrastructure cybersecurity: cyber regulation, including incident reporting",
    "CHRG-119hhrg62627": "Critical-infrastructure cybersecurity: cyber threats to critical infrastructure",
    "CHRG-119hhrg64504": "Data centers and energy for AI / cybersecurity: DHS sector risk management for data centers",
    "CHRG-119hhrg63557": "Critical-infrastructure cybersecurity: oversight of CISA",
    "CHRG-119shrg62989": "Critical-infrastructure cybersecurity: defending communications networks (Salt Typhoon)",
    "CHRG-119hhrg60348": "Critical-infrastructure cybersecurity: securing communications infrastructure",
    "CHRG-119hhrg60547": "Critical-infrastructure cybersecurity: global cyber threats to the homeland",
}
# Held out: chosen after the patterns were last changed (2026-11-27), before running the screen on them,
# to measure recall on items the patterns were not tuned against.
HELDOUT_BILLS = {
    "119-s-4882": "Chip and compute export controls / cybersecurity: ICTS supply chain security",
    "119-s-4840": "Chip and compute export controls: export control enforcement",
    "119-s-4835": "Chip and compute export controls: BIS license administration",
    "119-s-5368": "Critical-infrastructure cybersecurity: water system cyber defense",
    "119-s-1018": "Critical-infrastructure cybersecurity: rural water system cybersecurity",
    "119-s-4491": "Biosecurity and DNA synthesis: biodefense diplomacy",
    "119-s-753": "Chip and compute export controls: strengthening exports against China",
    "119-s-4570": "Chip and compute export controls: trusted hardware procurement (U.S. Tech PATH Act)",
}
HELDOUT_HEARINGS = {
    "CHRG-119hhrg62704": "Biosecurity and DNA synthesis: agroterrorism and veterinary defense",
    "CHRG-119shrg64653": "AI and frontier models / standards: science, standards and strategic competition",
    "CHRG-119shrg65604": "Critical-infrastructure cybersecurity: DoD cyber force generation",
}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for k, why in [*BILLS.items(), *HELDOUT_BILLS.items()]:
        pkg = sources.latest_text_package(k)
        text = sources.bill_text(pkg)
        title = sources.bill_detail(k)["title"]
        (OUT / f"{pkg}.txt.gz").write_bytes(gzip.compress(text.encode()))
        rows.append({"id": k, "kind": "bill", "title": title, "text_file": f"{pkg}.txt.gz", "why": why,
                     "ai_words_in_text": "ai" in patterns.groups(title + "\n" + text),
                     "url": sources.bill_url(k), "heldout": k in HELDOUT_BILLS})
    for p, why in [*HEARINGS.items(), *HELDOUT_HEARINGS.items()]:
        s = http.get(f"https://api.govinfo.gov/packages/{p}/summary", key="govinfo")
        rows.append({"id": p, "kind": "meeting", "title": s["title"], "held": (s.get("heldDates") or [None])[0],
                     "why": why, "ai_words_in_text": "ai" in patterns.groups(s["title"]),
                     "url": f"https://www.govinfo.gov/app/details/{p}", "heldout": p in HELDOUT_HEARINGS})
    (OUT / "recall_set.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps([(r["id"], r["title"][:70], r["ai_words_in_text"]) for r in rows], indent=0))


if __name__ == "__main__":
    main()
