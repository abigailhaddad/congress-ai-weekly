"""How many of the recall set's known positives Claude keeps, given exactly what the pipeline would show it.

Bills: title + text, screened with the AI-words group included (as in production). Hearings: the title.
Spends real money (about 30 items, a few cents). Writes tests/fixtures/recall/model_result.json.

    python checks/recall_model.py [congress-ai|congress-workforce]
"""
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from congress_ai import classify, screen, topics  # noqa: E402

ROOT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "recall"


def main(topic: str = "congress-ai"):
    global FIX
    topics.use(topic)
    FIX = ROOT / topic
    rows = json.loads((FIX / "recall_set.json").read_text())
    items = []
    for r in rows:
        text = gzip.decompress((FIX / r["text_file"]).read_bytes()).decode() if r.get("text_file") else ""
        it = screen.screen_item({"id": r["id"], "kind": r["kind"], "title": r["title"],
                                 "source": r["title"] + "\n\n" + text})
        if it is None:
            print(f"{r['id']}: does not pass the screen")
            continue
        items.append(it)
    res = classify.classify(items, cap=1.0)
    expect = {r["id"]: r.get("expect", "positive") for r in rows}
    out = [{"id": x["id"], "title": x["title"][:90], "expect": expect[x["id"]], "status": x["verdict"]["status"], "centrality": x["verdict"].get("centrality"),
            "topics": x["verdict"]["topics"], "labels_dropped": x["verdict"].get("labels_dropped"),
            "quote": x["verdict"]["quote"], "quote_from": x["verdict"]["quote_from"]} for x in items]
    (FIX / "model_result.json").write_text(json.dumps({"spend": res["spend"], "problems": res["problems"], "items": out},
                                                      indent=1, ensure_ascii=False) + "\n")
    kept = sum(o["status"] == "kept" for o in out if o["expect"] == "positive")
    neg_dropped = sum(o["status"] == "dropped" for o in out if o["expect"] == "negative")
    n_pos = sum(e == "positive" for e in expect.values())
    n_neg = len(expect) - n_pos
    cent = {c: sum(o["centrality"] == c for o in out) for c in classify.CENTRALITY}
    print(json.dumps({"positives": n_pos, "negatives": n_neg, "passed_screen": len(items),
                      "positives_kept": kept, "negatives_dropped": neg_dropped, "centrality": cent,
                      "spend": res["spend"]}, indent=1))
    for o in out:
        print(o["expect"], o["status"], o["centrality"], o["id"], o["topics"], "dropped:", o["labels_dropped"], (o["quote"] or "")[:90])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "congress-ai")
