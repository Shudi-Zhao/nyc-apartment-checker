"""Saved example answers for the page, copied unedited from a finished test run. Free: nothing is asked again.

Usage: python -m app.make_examples 2026-12-27-v0.4-release
Only answers that passed every code check and the judge are allowed.
"""

import json
import sys
from pathlib import Path

from nyc_checker import config

FILE = Path(__file__).parent / "examples.json"
PICKED = ["heat-3", "compare-9", "severity-1", "unanswerable-2"]


def main(run: str) -> None:
    saved = json.loads((config.LOCAL_DIR / "evals" / f"{run}.json").read_text())
    rows = {r["id"]: r for r in json.loads(Path(f"evals/results/{run}.json").read_text())["rows"]}
    out = []
    for i in PICKED:
        row, answer = rows[i], saved["answers"][i][0]
        assert all(v is not False for v in row["scores"].values()), f"{i} failed a code check"
        assert all(v["passed"] for v in row["judge"].values()), f"{i} was failed by the judge"
        for c in answer["tool_calls"]:  # the panel only needs the counts, not the recent records
            if c["name"] == "get_building_history" and not c["error"]:
                d = json.loads(c["result"])
                c["result"] = json.dumps({k: v for k, v in d.items() if not k.startswith("recent_")})
        out.append({"question": row["question"], "text": answer["text"], "answered": run[:10],
                    "version": saved["version"], "tool_calls": [c for c in answer["tool_calls"] if c["name"] != "load_skill"]})
    FILE.write_text(json.dumps(out, indent=1))
    print(f"{len(out)} examples from {run}")


if __name__ == "__main__":
    main(sys.argv[1])
