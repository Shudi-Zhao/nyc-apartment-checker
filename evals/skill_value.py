"""Did each skill help? Pools every phase 3 run and compares, on the questions a skill was written for,
the answers given with it switched on and off. Usage: python -m evals.skill_value
"""

import json
from collections import defaultdict
from math import comb
from pathlib import Path

HERE = Path(__file__).parent


def chance(a: int, n: int, b: int, m: int) -> float:
    """Fisher's exact test, two-sided: how likely a gap this big is if the skill did nothing."""
    p = lambda x: comb(n, x) * comb(m, a + b - x) / comb(n + m, a + b)  # noqa: E731
    return sum(p(x) for x in range(max(0, a + b - m), min(n, a + b) + 1) if p(x) <= p(a) * 1.0000001)


def main() -> None:
    skill_of = {q["id"]: q["skills"][0] for q in map(json.loads, (HERE / "datasets/questions-v3.jsonl").open())
                if q["skills"]}
    total, each = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for f in sorted((HERE / "results").glob("*p*3-*.json")):
        run = json.loads(f.read_text())
        # Leave out the runs without the safety rules, so only the skills differ
        if not (run["setup"] or {}).get("safety"):
            continue
        for r in run["rows"]:
            if r["id"] in skill_of:
                on = skill_of[r["id"]] in run["setup"]["skills"]
                ok = all(v is not False for k, v in r["scores"].items() if k != "right_skill")
                for d, key in ((total, skill_of[r["id"]]), (each, r["id"])):
                    d[key, on][0] += ok
                    d[key, on][1] += 1
    print("| Skill | Off | On | Chance of a gap this big by luck |\n|---|---|---|---|")
    for s in sorted(set(skill_of.values())):
        off, on = total[s, False], total[s, True]
        print(f"| {s} | {off[0]}/{off[1]} | {on[0]}/{on[1]} | {chance(*on, *off):.2g} |")
    print("\nQuestions that differ:")
    for q in skill_of:
        off, on = each[q, False], each[q, True]
        if off[0] / off[1] != on[0] / on[1]:
            print(f"  {q} ({skill_of[q]}): off {off[0]}/{off[1]}, on {on[0]}/{on[1]}")


if __name__ == "__main__":
    main()
