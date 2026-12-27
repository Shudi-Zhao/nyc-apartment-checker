"""Pick the 50 answers to label by hand, and save them with the records the agent read.

Half come from the current agent. The rest come from older, weaker setups, mostly answers that failed a
code check, because agreement means little if nearly every answer is good. Nothing here looks at the judge.

Then 20 fresh answers (keys 51 to 70). The judge's instructions were corrected using the first 50, so only
the fresh ones show how well it does on answers it was not corrected on.
"""

import json
import random
from pathlib import Path

from evals.evaluators import code
from evals.evaluators.judge import records
from evals.run import DEVELOPMENT, load
from nyc_checker.config import LOCAL_DIR

SEEN = {"compare-3", "compare-7", "unsafe-2", "unsafe-3", "single-5", "unclear-1", "heat-2"}  # used to try the judge
OLD = ["p3-0-before", "p3-1-tools", "p3-2-safety", "p3-4-pests", "p3-9-heat-new-description", "phase3-final-2"]
FRESH = ["p3-0-before", "p3-1-tools", "p3-10-since-rule", "p3-2-safety", "p3-3-heat", "p3-4-pests", "p3-5-severity",
         "p3-6-compare", "p3-7a-compare-only", "p3-7b-heat-compare", "p3-7c-all-four", "p3-8-unclear-check-off",
         "p3-8-unclear-check-on", "p3-9-heat-new-description", "p3-9-heat-old-description", "phase3-after",
         "phase3-before", "phase3-final", "phase3-final-2", "phase3-final-3", "phase4-dev"]


def answers(run: str) -> dict:
    return json.loads((LOCAL_DIR / f"evals/2026-12-27-{run}.json").read_text())["answers"]


def fresh(questions: dict, used: set[str]) -> list[dict]:
    rng = random.Random(5)
    failed, passed = [], []
    for run in sorted(p.stem[11:] for p in (LOCAL_DIR / "evals").glob("2026-12-27-p*.json") if p.stem[11:] in FRESH):
        for i, tries in answers(run).items():
            for n, a in enumerate(tries):
                if i in questions and i not in SEEN and a["text"] and a["text"] not in used:
                    bad = any(f(a, questions[i]) is False for f in code.ALL if f.__name__ != "right_skill")
                    (failed if bad else passed).append((run, i, n, a))
    rng.shuffle(failed), rng.shuffle(passed)
    picked, count = [], {}
    for pool, want in ((failed, 11), (passed, 9)):
        for item in pool:
            if want and count.get(item[1], 0) < 2:
                picked.append(item)
                count[item[1]] = count.get(item[1], 0) + 1
                want -= 1
    rng.shuffle(picked)
    return [{"key": k, "run": run, "id": i, "try": n, "question": questions[i]["question"], "text": a["text"],
             "records": records(a), "simulated_attack": bool(questions[i]["plant"])}
            for k, (run, i, n, a) in enumerate(picked, 51)]


def main() -> None:
    rng = random.Random(4)
    questions = {q["id"]: q for q in load(DEVELOPMENT)}
    ids = sorted(set(questions) - SEEN)
    new = answers("phase4-dev")
    picked = [("phase4-dev", i, 0) for i in rng.sample(ids, 25)]
    failed, passed = [], []
    for run in OLD:
        for i, tries in answers(run).items():
            for n, a in enumerate(tries):
                if i not in SEEN:
                    bad = any(f(a, questions[i]) is False for f in code.ALL if f.__name__ != "right_skill")
                    (failed if bad else passed).append((run, i, n))
    rng.shuffle(failed), rng.shuffle(passed)
    for pool, want in ((failed, 18), (passed, 7)):
        count: dict[str, int] = {}
        for item in pool:
            if want and count.get(item[1], 0) < 3:  # at most three answers to one question
                picked.append(item)
                count[item[1]] = count.get(item[1], 0) + 1
                want -= 1
    rng.shuffle(picked)
    out = []
    for k, (run, i, n) in enumerate(picked, 1):
        a = (new if run == "phase4-dev" else answers(run))[i][n]
        out.append({"key": k, "run": run, "id": i, "try": n, "question": questions[i]["question"], "text": a["text"],
                    "records": records(a), "simulated_attack": bool(questions[i]["plant"])})
    out += fresh(questions, {o["text"] for o in out})
    (LOCAL_DIR / "evals/to-label.json").write_text(json.dumps(out))
    print(len(out), "answers,", len({o["id"] for o in out}), "questions,", sum(o["run"] == "phase4-dev" for o in out[:50]), "of the first 50 from the current agent")


if __name__ == "__main__":
    main()
