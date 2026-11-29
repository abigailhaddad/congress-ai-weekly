"""Builds tests/fixtures/recall/congress-permitting/ and congress-nuclear/: known items for the two topics not yet sent.

Bills: one named text version each (GovInfo package id below), gzipped (public domain), with the title from GPO's
BILLSTATUS XML. Both come from GovInfo addresses that need no API key. The positives are the bills the editor's
brief named; the negatives are bills the screen must not pass (boilerplate review language, weapons-only nuclear).

Run by hand: python checks/build_recall_set_energy.py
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
    "congress-permitting": {
        # package id: why (positives first, then "NOT in scope: ..." negatives)
        "BILLS-119hr2347eas": "Comprehensive permitting bills: the Senate's permitting package, passed Nov 19, 2026 as an amendment to H.R. 2347",
        "BILLS-119s5653is": "Comprehensive permitting bills: Bipartisan American Affordability and Jobs Act of 2026 as introduced",
        "BILLS-119s5588is": "Sector permitting: Ecological Restoration Project Permitting Act of 2026",
        "BILLS-119hr10989ih": "NEPA exemptions and categorical exclusions in law: a categorical exclusion for grid capacity work",
        "BILLS-119s140rs": "NEPA exemptions and categorical exclusions in law: a categorical exclusion for hazard trees",
        "BILLS-119hr10952ih": "NEPA exemptions and categorical exclusions in law: fireshed areas not subject to NEPA",
        "BILLS-119s3493es": "NOT in scope: a land conveyance whose only NEPA language is who pays the costs of compliance.",
        "BILLS-119hr9612eh": "NOT in scope: an enrichment licensing bill whose only NEPA language is a rule of construction.",
    },
    "congress-nuclear": {
        "BILLS-119hr9612rfs": "Fuel cycle and enrichment: American Enrichment Deployment Act",
        "BILLS-119hr5549rfs": "Reactor licensing and the NRC: Efficient Nuclear Licensing Hearings Act",
        "BILLS-119hr3978pcs": "Fuel cycle and enrichment: Nuclear REFUEL Act (reprocessing)",
        "BILLS-119hr11063ih": "Spent fuel and waste: 100 Year Canister Life Act",
        "BILLS-119hr6709ih": "Fusion: Office of Fusion Act of 2025",
        "BILLS-119hr6613ih": "Spent fuel and waste: Nuclear Plant Decommissioning Act of 2025",
        "BILLS-119hr5951ih": "NOT in scope: nuclear weapons testing.",
        "BILLS-119s2176is": "NOT in scope: NNSA weapons-complex infrastructure.",
        "BILLS-119hr10924ih": "NOT in scope: a health bill citing the Civil Rights Act at 42 U.S.C. 2000d.",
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
            (out / f"{pkg}.txt.gz").write_bytes(gzip.compress(text.encode()))
            rows.append({"id": k, "kind": "bill", "title": title(k), "text_file": f"{pkg}.txt.gz", "why": why,
                         "url": sources.bill_url(k), "expect": "negative" if why.startswith("NOT in scope") else "positive"})
        (out / "recall_set.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
        for r in rows:
            src = r["title"] + "\n" + gzip.decompress((out / r["text_file"]).read_bytes()).decode()
            print(slug, r["expect"], r["id"], r["title"][:60], "|", sorted(t.groups(src)))


if __name__ == "__main__":
    main()
