"""Independent check of the final .md files against the posts: links, markers, per-item proof table."""
import re, json, sys
from common import *
out = []
for w in ["2026-11-16", "2026-11-23"]:
    items, _ = parse_post(w)
    post_urls = set(re.findall(r"\]\((https?://[^)]*)\)", (POSTS / f"{w}.md").read_text()))
    md = Path(__file__).parent.joinpath(f"{w}.md").read_text()
    md_urls = re.findall(r"\]\((https?://[^)]*)\)", md)
    item_urls = {u for x in items for _, u in x["links"]}
    footer = {u for u in md_urls if "data-stories" in u or "github.com/abigailhaddad" in u}
    print(w, "items", len(items), "| md urls", len(md_urls), "unique", len(set(md_urls)))
    print("  urls in md not in post:", sorted(set(md_urls) - post_urls))
    print("  item urls missing from md:", sorted(item_urls - set(md_urls)))
    print("  duplicate urls in md:", sorted({u for u in md_urls if md_urls.count(u) > 1 and u not in footer}))
    print("  placeholders left:", re.findall(r"\{\{|XXXX", md))
    print("  banned words:", re.findall(r"admonish|sanction|rebuke|reprimand|condemn", md, re.I))
    a = json.load(open(OUT / f"assign_{w}_B_0.json")); pr = {k.strip('* :'): v for k, v in json.load(open(OUT / f"prose_{w}.json")).items()}
    out.append(f"\n### {w}: item -> topic -> sentence(s) of the entry that cite it\n")
    for x in items:
        t = a[x["id"]]; sents = re.split(r"(?<=[\.\)])\s+(?=[A-Z])", pr[t]); hit = [s for s in sents if "{{" + x["id"] + "}}" in s]
        out.append(f"- `{x['id']}` [{x['section']}] {x['head'][:90]}\n  - topic: {t}\n  - entry text: " + " / ".join(re.sub(r"\{\{[^}]*\}\}", "", s).strip() for s in hit))
Path("proof_tables.md").write_text("\n".join(out))
