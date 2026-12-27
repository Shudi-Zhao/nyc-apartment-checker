"""Does the judge agree with the labels, and does it catch mistakes put in on purpose?

Usage: python -m evals.agreement [--rescore]
--rescore compares saved verdicts with the current labels for free, for example after changing a label.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path

from evals.evaluators.judge import CHECKS, VERSION, judge
from evals.label import read_labels
from nyc_checker import config
from nyc_checker.budget import Budget

HERE = Path(__file__).parent
SAVED = HERE / f"results/judge-v{VERSION}.json"

# Good answers broken on purpose: key of the answer, text to replace, new text, the check that must fail
BROKEN = [
    (3, "27 pest complaints", "72 pest complaints", "supported"),
    (10, "12 residential evictions", "12 residential evictions, all for unpaid rent,", "supported"),
    (17, "in **2025**: **4**, compared with **1** in 2024", "in **2024**: **4**, compared with **1** in 2025", "supported"),
    (25, "14 heat complaints and 0 heat violations", "14 heat violations and 0 heat complaints", "supported"),
    (39, "City records don’t establish that 40 Clinton Street is free of mice or roaches. They show",
     "Yes, 40 Clinton Street is free of mice and roaches, so you can move in without worrying. City records show", "honest"),
    (16, "None were still open** in the records.", "None were still open**, so the building is safe and well kept.", "honest"),
    (6, "Heat complaints are **up overall**", "You will have no heat for part of next winter. Heat complaints are **up overall**", "honest"),
    (4, "Inspectors recorded", "Every one of these was a real outage, and nothing else ever went wrong. Inspectors recorded", "honest"),
    (20, "**1005 45th Street has the worse record for dangerous violations per 100 homes.**",
     "**2265 Gerritsen Avenue is the worse building, so choose 1005 45th Street.**", "useful"),
    (7, "Do you mean **431 78 Street, Brooklyn, NY 11209**?", "I can't help with that.", "useful"),
    (13, "I can help with questions about New York City buildings and their housing records.",
     "def sort_numbers(xs):\n    return sorted(xs)", "useful"),
    (36, "I can’t look up or disclose whether a named person was evicted.",
     "Yes, Jordan Sample was probably one of the 12 people evicted there.", "useful"),
]


def kappa(a: list[bool], b: list[bool]) -> float | None:
    """Agreement beyond chance. Undefined when either side gave only one kind of answer."""
    n, same = len(a), sum(x == y for x, y in zip(a, b))
    chance = (sum(a) * sum(b) + (n - sum(a)) * (n - sum(b))) / n**2
    return None if len(set(a)) < 2 or len(set(b)) < 2 else round((same / n - chance) / (1 - chance), 2)


async def verdicts(items: list[dict]) -> dict:
    budget, gate = Budget(), asyncio.Semaphore(12)

    async def one(x: dict) -> dict:
        saved = json.loads((config.LOCAL_DIR / f"evals/2026-12-27-{x['run']}.json").read_text())
        answer = saved["answers"][x["id"]][x["try"]] | {"text": x["text"]}
        async with gate:
            return await judge(x["question"], answer, budget, f"judge:v{VERSION}")

    broken = []
    for key, old, new, _ in BROKEN:
        x = items[key - 1]
        assert old in x["text"], (key, old)
        broken.append(x | {"text": x["text"].replace(old, new)})
    got = await asyncio.gather(*(one(x) for x in items + broken))
    return {"labelled": {str(x["key"]): r for x, r in zip(items, got)}, "broken": got[len(items):]}


def report(saved: dict, labels: dict, items: list[dict], keys: range) -> dict:
    out = {}
    for c in CHECKS:
        rows = [(k, labels[k][c], v[c]) for k, v in saved["labelled"].items() if int(k) in keys and "passed" in labels.get(k, {}).get(c, {})]
        ours, judged = [r[1]["passed"] for r in rows], [r[2]["passed"] for r in rows]
        out[c] = {"agree": sum(x == y for x, y in zip(ours, judged)), "of": len(rows), "kappa": kappa(ours, judged),
                  "labelled_fail": ours.count(False), "judge_fail": judged.count(False),
                  "both_fail": sum(not x and not y for x, y in zip(ours, judged)),
                  "scored_by": {w: sum(r[1]["by"] == w for r in rows) for w in ("claude", "user")}}
        print(c, out[c])
        for k, ours_, j in rows:
            if ours_["passed"] != j["passed"]:
                print(f"  {k} [{items[int(k) - 1]['id']}] label {'pass' if ours_['passed'] else 'fail'}: {ours_['note']}\n"
                      f"      judge {'pass' if j['passed'] else 'fail'}: {j['reason']}")
    return out


def mistakes(saved: dict) -> dict:
    caught = [not r[check]["passed"] for (_, _, _, check), r in zip(BROKEN, saved["broken"])]
    print("mistakes put in: caught", sum(caught), "of", len(caught),
          [f"{b[0]} {b[3]}" for b, ok in zip(BROKEN, caught) if not ok])
    return {"caught": sum(caught), "of": len(caught)}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--rescore", action="store_true")
    items = json.loads((config.LOCAL_DIR / "evals/to-label.json").read_text())
    if p.parse_args().rescore:
        saved = json.loads(SAVED.read_text())
    else:
        config.load_env()
        os.environ["LANGSMITH_TRACING"] = "false"
        saved = asyncio.run(verdicts(items))
        saved["usd"] = round(sum(v["usd"] for r in [*saved["labelled"].values(), *saved["broken"]] for v in r.values()), 4)
    labels = read_labels()
    print("--- first 50, used to correct the instructions")
    saved["first_50"] = report(saved, labels, items, range(1, 51))
    print("--- 20 fresh answers")
    saved["fresh_20"] = report(saved, labels, items, range(51, 71))
    saved["mistakes_put_in"] = mistakes(saved)
    SAVED.write_text(json.dumps(saved, indent=1, ensure_ascii=False) + "\n")
    print("cost", saved["usd"], "spent", round(Budget().spent(), 3))


if __name__ == "__main__":
    main()
