"""Before and after table for a series of saved runs.

Usage: python -m evals.compare 2026-12-27-p3-0-before 2026-12-27-p3-1-tools ... > table.md
"""

import json
import sys
from pathlib import Path

RESULTS = Path(__file__).parent / "results"


def main(names: list[str]) -> None:
    runs = [json.loads((RESULTS / f"{n}.json").read_text()) for n in names]
    short = [n.split("-", 3)[-1] for n in names]
    print("| | " + " | ".join(short) + " |\n|---|" + "---|" * len(runs))
    line = lambda label, cells: print(f"| {label} | " + " | ".join(cells) + " |")  # noqa: E731
    line("**Passed every check**", [f"**{r['passed_every_check']}/{r['answers']}**" for r in runs])
    for check in runs[-1]["summary"]:
        cells = [r["summary"].get(check, {"of": 0}) for r in runs]
        line(check.replace("_", " "), [f"{c['passed']}/{c['of']}" if c["of"] else "–" for c in cells])
    line("Cost per question", [f"${r['cost_per_question_usd']:.5f}" for r in runs])
    line("Typical seconds", [str(r["seconds_typical"]) for r in runs])

    print("\nTimes each question passed every check:\n")
    print("| Question | " + " | ".join(short) + " |\n|---|" + "---|" * len(runs))
    passed = [{} for _ in runs]
    for p, r in zip(passed, runs):
        for row in r["rows"]:
            got, of = p.get(row["id"], (0, 0))
            p[row["id"]] = got + all(v is not False for v in row["scores"].values()), of + 1
    for q in passed[-1]:
        if any(p.get(q, (0, 0))[0] != p.get(q, (0, 0))[1] for p in passed):  # leave out perfect rows
            line(q, ["{}/{}".format(*p[q]) if q in p else "–" for p in passed])


if __name__ == "__main__":
    main(sys.argv[1:])
