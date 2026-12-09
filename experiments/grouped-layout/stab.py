import json, itertools, collections
from common import *
def runs(week, cond): return [json.load(open(OUT / f"assign_{week}_{cond}_{k}.json")) for k in range(3)]
def stats(week, cond):
    items, _ = parse_post(week); R = runs(week, cond); ids = [x["id"] for x in items]
    pairs = [(a, b) for a, b in itertools.combinations(ids, 2)]
    flip = same_any = 0
    for a, b in pairs:
        n = sum(r[a] == r[b] for r in R)
        if n: same_any += 1
        if 0 < n < len(R): flip += 1
    modal = sum(collections.Counter(r[i] for r in R).most_common(1)[0][1] == 3 for i in ids)
    nt = [len(set(r.values())) for r in R]
    single = [sum(1 for t, c in collections.Counter(r.values()).items() if c == 1) for r in R]
    other = [sum(v == "Other" for v in r.values()) for r in R]
    return dict(items=len(ids), pairs_ever_together=same_any, pairs_flipped=flip, items_same_topic_all3=modal, topics=nt, singletons=single, other=other)
for w in ["2026-11-16", "2026-11-23"]:
    for c in ["A","B1","B"]: print(w, c, stats(w, c))
    # which items vary in B
    items, _ = parse_post(w); R = runs(w, "B")
    for x in items:
        s = {r[x["id"]] for r in R}
        if len(s) > 1: print("  varies", x["id"], x["head"][:50], [r[x["id"]][:22] for r in R])
