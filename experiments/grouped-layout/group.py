"""Stage 1: assign every item to one topic from the closed list. Conditions:
 A = closed list, names only, model assigns all items.
 B = closed list with one-line definitions; code pre-assigns Ethics and GAO items; model assigns the rest."""
import sys, json, collections, itertools
from common import *

def run_once(week, cond, temperature=None):
    items, _ = parse_post(week)
    pre = {}
    if cond == "B":
        pre = {x["id"]: CODE_ASSIGN[x["section"]] for x in items if x["section"] in CODE_ASSIGN}
    todo = [x for x in items if x["id"] not in pre]
    names = list(TOPICS)
    if cond == "A":
        lst = "\n".join(f"- {n}" for n in names)
    else:
        lst = "\n".join(f"- {n}: {d}" for n, d in TOPICS.items())
    system = ("You file the items of a weekly Congress transparency newsletter under topics, so a reader sees one entry per subject. "
              "Pick for each item exactly one topic from the closed list, copied exactly. Never invent a topic. "
              "Items about the same bill or subject (the bill, its committee steps, floor schedule, speeches about it, CRS reports on it) must share a topic. "
              "Prefer a listed topic over 'Other'. Reply with JSON only: {\"assignments\": {\"<id>\": \"<topic>\", ...}} covering every id given.")
    user = f"Topics:\n{lst}\n\nItems (id | [newsletter section] line || summary):\n" + "\n".join(item_text(x) for x in todo)
    txt, u = call_api(system, user, temperature=temperature)
    a = parse_json(txt)["assignments"]
    a.update(pre)
    bad = [i for i in a if a[i] not in TOPICS] + [x["id"] for x in items if x["id"] not in a]
    return a, u, bad

if __name__ == "__main__":
    week, cond, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
    for k in range(n):
        a, u, bad = run_once(week, cond, temperature=None)
        (OUT / f"assign_{week}_{cond}_{k}.json").write_text(json.dumps(a, indent=1))
        print(week, cond, k, u, "bad:", bad, "topics:", len(set(a.values())))
    print("cumulative in/out/$", total_cost())
