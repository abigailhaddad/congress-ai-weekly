import sys, json
from group import *
week, cond, start, end = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
for k in range(start, end):
    a, u, bad = run_once(week, cond)
    (OUT / f"assign_{week}_{cond}_{k}.json").write_text(json.dumps(a, indent=1))
    print(week, cond, k, u, "bad:", bad, flush=True)
print(total_cost())
