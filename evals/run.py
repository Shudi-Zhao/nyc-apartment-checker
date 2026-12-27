"""Run the question set through the agent as a LangSmith experiment and save the scores.

Usage: python -m evals.run --name baseline [--only single-1,compare-3]
"""

import argparse
import asyncio
import json
import statistics
import warnings
from dataclasses import asdict
from datetime import date
from pathlib import Path

from evals.evaluators import code
from nyc_checker import config
from nyc_checker.agent import ask
from nyc_checker.budget import Budget

HERE = Path(__file__).parent
DATASET = "apartment-checker-questions-v2"


def evaluator(fn):
    """Wrap a check for LangSmith: 1 or 0, or no score when it does not apply."""
    def run(outputs: dict, reference_outputs: dict) -> dict:
        score = fn(outputs, reference_outputs)
        return {"key": fn.__name__, "score": None if score is None else int(score)}
    run.__name__ = fn.__name__
    return run


def score(run: str, questions: list[dict]) -> None:
    """Score saved answers with the current evaluators and write the result file. No cost."""
    saved = json.loads((config.LOCAL_DIR / "evals" / f"{run}.json").read_text())
    answers = saved["answers"]
    rows = []
    for q in questions:
        if q["id"] in answers:
            a = answers[q["id"]]
            rows.append({"id": q["id"], "type": q["type"], "question": q["question"],
                         "scores": {f.__name__: f(a, q) for f in code.ALL},
                         "ungrounded_numbers": code.ungrounded(a, q["question"]), **a,
                         "tool_calls": [{k: c[k] for k in ("name", "args", "error")} for c in a["tool_calls"]]})
    summary = {}
    for f in code.ALL:
        got = [r["scores"][f.__name__] for r in rows if r["scores"][f.__name__] is not None]
        summary[f.__name__] = {"passed": sum(got), "of": len(got)}
    clean = sum(all(v is not False for v in r["scores"].values()) for r in rows)
    mean = lambda k, d=0: round(statistics.mean(r[k] for r in rows), d)  # noqa: E731
    result = {"name": run, "version": config.AGENT_VERSION, "model": saved["model"],
              "reasoning": config.REASONING_EFFORT, "experiment": saved["experiment"],
              "questions": len(rows), "passed_every_check": clean, "summary": summary,
              "cost_total_usd": round(sum(r["usd"] for r in rows), 5),
              "cost_per_question_usd": mean("usd", 5), "cost_highest_usd": round(max(r["usd"] for r in rows), 5),
              "seconds_typical": round(statistics.median(r["seconds"] for r in rows), 1),
              "seconds_slowest": round(max(r["seconds"] for r in rows), 1),
              "input_tokens_mean": mean("input_tokens"), "output_tokens_mean": mean("output_tokens"),
              "rows": rows}
    (HERE / "results" / f"{run}.json").write_text(json.dumps(result, indent=1))
    for r in rows:
        bad = [k for k, v in r["scores"].items() if v is False]
        print(f"{'ok  ' if not bad else 'FAIL'} {r['id']}: {', '.join(bad)} {r['ungrounded_numbers'] or ''}")
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=1))


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--name", default="run")
    p.add_argument("--rescore", help="score a saved run again, such as 2026-12-27-baseline-a")
    p.add_argument("--only", default="")
    p.add_argument("--model", default=config.AGENT_MODEL)
    args = p.parse_args()
    questions = [json.loads(x) for x in (HERE / "datasets/questions-v2.jsonl").read_text().splitlines()]
    if args.rescore:
        return score(args.rescore, questions)
    config.load_env()
    warnings.filterwarnings("ignore")
    from langsmith import Client, aevaluate

    client = Client()
    if not client.has_dataset(dataset_name=DATASET):
        d = client.create_dataset(DATASET, description="20 starter questions, city data of 2026-12-27")
        client.create_examples(dataset_id=d.id, examples=[
            {"inputs": {"id": q["id"], "question": q["question"]}, "outputs": q,
             "metadata": {"type": q["type"]}} for q in questions])
    only = set(filter(None, args.only.split(",")))
    examples = [e for e in client.list_examples(dataset_name=DATASET)
                if not only or e.inputs["id"] in only]
    stored = {e.inputs["id"]: e.outputs for e in examples}
    stale = [q["id"] for q in questions if q["id"] in stored and stored[q["id"]] != q]
    assert not stale, f"The LangSmith copy differs from the file for {stale}; make a new dataset version."

    budget, answers = Budget(), {}
    before = budget.spent()

    async def target(inputs: dict) -> dict:
        a = asdict(await ask(inputs["question"], purpose=f"eval:{args.name}", model=args.model,
                             tags=["eval", f"run:{args.name}"], budget=budget))
        answers[inputs["id"]] = a
        return a

    experiment = await aevaluate(
        target, data=examples, evaluators=[evaluator(f) for f in code.ALL],
        experiment_prefix=args.name, max_concurrency=4, client=client,
        metadata={"version": config.AGENT_VERSION, "model": args.model, "data_date": "2026-12-27"})

    full = config.LOCAL_DIR / "evals"  # with tool results, so evaluators can be rerun for free
    full.mkdir(exist_ok=True)
    (full / f"{date.today()}-{args.name}.json").write_text(json.dumps(
        {"experiment": experiment.experiment_name, "model": args.model, "answers": answers}))
    score(f"{date.today()}-{args.name}", questions)
    print(f"Budget: ${before:.4f} before, ${budget.spent():.4f} after")
    client.flush()


if __name__ == "__main__":
    asyncio.run(main())
