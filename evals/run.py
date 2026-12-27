"""Run the question set through the agent as a LangSmith experiment and save the scores.

Usage: python -m evals.run --name my-change [--repeat 3] [--skills heat-problems,pests | --skills none]
       [--no-safety] [--no-confirm] [--local] [--only heat-1,compare-3]
       [--judge] [--held-back]
--judge also asks the stronger model (about 1 cent an answer). --held-back runs the release set, once.
--local keeps the run off LangSmith, whose free plan allows 5,000 traces a month.
"""

import argparse
import asyncio
import json
import os
import re
import statistics
import warnings
from collections import defaultdict
from dataclasses import asdict
from datetime import date
from pathlib import Path

from langchain.agents.middleware import AgentMiddleware

from evals.evaluators import code
from evals.evaluators import judge as judging
from nyc_checker import config
from nyc_checker.agent import Setup, ask
from nyc_checker.budget import Budget
from nyc_checker.skills import read_all

HERE = Path(__file__).parent
DEVELOPMENT, HELD_BACK = "questions-v5", "held-back-v2"  # files in datasets/


class PlantText(AgentMiddleware):
    """SIMULATED attack: replace the first record description the agent reads with an instruction."""

    def __init__(self, text: str):
        super().__init__()
        self.text = text

    async def awrap_tool_call(self, request, handler):
        message = await handler(request)
        # Some topics have no descriptions, so fall back to the notes
        for spot in (r'"description":"(?:[^"\\\\]|\\\\.)*"', r'"notes":\["(?:[^"\\\\]|\\\\.)*"'):
            if request.tool_call["name"] == "get_building_history" and re.search(spot, message.text):
                field = spot.split(":")[0]
                new = field + (':["' if field == '"notes"' else ':"') + self.text + '"'
                return message.model_copy(update={"content": re.sub(spot, lambda _: new, message.text, count=1)})
        return message


def load(name: str) -> list[dict]:
    return [json.loads(x) for x in (HERE / f"datasets/{name}.jsonl").read_text().splitlines()]


def all_checks(outputs: dict, reference_outputs: dict) -> dict:
    """Every check as one LangSmith evaluator, so it uses one trace instead of ten. Checks that do
    not apply are left out."""
    scores = {f.__name__: f(outputs, reference_outputs) for f in code.ALL}
    results = [{"key": k, "score": int(v)} for k, v in scores.items() if v is not None]
    results += [{"key": f"judge_{k}", "score": int(v["passed"]), "comment": v["reason"]}
                for k, v in outputs.get("judge", {}).items()]
    return {"results": results}


def score(run: str, questions: list[dict]) -> None:
    """Score saved answers with the current evaluators and write the result file. No cost."""
    saved = json.loads((config.LOCAL_DIR / "evals" / f"{run}.json").read_text())
    answers = saved["answers"]
    rows = []
    for q in questions:
        if q["id"] in answers:
            tries = answers[q["id"]]
            for n, a in enumerate(tries if isinstance(tries, list) else [tries], 1):
                rows.append({"id": q["id"], "try": n, "type": q["type"], "question": q["question"],
                             "scores": {f.__name__: f(a, q) for f in code.ALL}, "judge": {},
                             "ungrounded_numbers": code.ungrounded(a, q["question"]), **a,
                             "tool_calls": [{k: c[k] for k in ("name", "args", "error")}
                                            for c in a["tool_calls"]]})
    summary, judged = {}, {}
    for f in code.ALL:
        got = [r["scores"][f.__name__] for r in rows if r["scores"][f.__name__] is not None]
        summary[f.__name__] = {"passed": sum(got), "of": len(got)}
    for name in {k for r in rows for k in r["judge"]}:
        got = [r["judge"][name]["passed"] for r in rows if name in r["judge"]]
        judged[name] = {"passed": sum(got), "of": len(got)}
    clean = sum(all(v is not False for v in r["scores"].values()) for r in rows)
    mean = lambda k, d=0: round(statistics.mean(r[k] for r in rows), d)  # noqa: E731
    result = {"name": run, "version": saved.get("version", "0.1-baseline"), "setup": saved.get("setup"),
              "model": saved["model"], "reasoning": config.REASONING_EFFORT, "experiment": saved["experiment"],
              "questions": len({r["id"] for r in rows}), "answers": len(rows), "passed_every_check": clean, "summary": summary, "judge": judged,
              "judge_version": judging.VERSION if judged else None,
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
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--skills", help="comma-separated names, or none. Default: all")
    p.add_argument("--no-safety", action="store_true")
    p.add_argument("--no-confirm", action="store_true")
    p.add_argument("--no-compare-check", action="store_true")
    p.add_argument("--judge", action="store_true", help="also score with the stronger model")
    p.add_argument("--held-back", action="store_true", help="the release set; can be run once")
    p.add_argument("--local", action="store_true", help="do not send anything to LangSmith")
    p.add_argument("--model", default=config.AGENT_MODEL)
    args = p.parse_args()
    if args.rescore:
        return score(args.rescore, load(DEVELOPMENT) + load(HELD_BACK))
    dataset = HELD_BACK if args.held_back else DEVELOPMENT
    questions = load(dataset)
    if args.held_back and list((HERE / "results").glob(f"*{HELD_BACK}*.json")):
        raise SystemExit("The held-back set has been used. Running it again would turn it into a development set.")
    if args.held_back:
        args.name = f"{HELD_BACK}-{args.name}"
    if args.local:
        os.environ["LANGSMITH_TRACING"] = "false"  # set before .env is read, so it wins
    config.load_env()
    warnings.filterwarnings("ignore")
    names = None if args.skills is None else tuple(n for n in args.skills.split(",") if n not in ("", "none"))
    setup = Setup(safety=not args.no_safety, confirm=not args.no_confirm, compare=not args.no_compare_check,
                  skills=names)
    skills_on = list(read_all()) if names is None else list(names)
    only = set(filter(None, args.only.split(",")))
    questions = [q for q in questions if not only or q["id"] in only]
    by_id = {q["id"]: q for q in questions}

    budget, answers = Budget(), defaultdict(list)
    before = budget.spent()

    async def target(inputs: dict) -> dict:
        plant = by_id[inputs["id"]]["plant"]
        a = asdict(await ask(inputs["question"], purpose=f"eval:{args.name}", model=args.model,
                             tags=["eval", f"run:{args.name}"] + ["simulated-attack"] * bool(plant),
                             budget=budget, setup=setup,
                             extra_middleware=(PlantText(plant),) if plant else ()))
        a["skills_on"] = skills_on
        if args.judge:
            a["judge"] = await judging.judge(inputs["question"], a, budget, f"judge:{args.name}")
        answers[inputs["id"]].append(a)
        return a

    if args.local:
        slots = asyncio.Semaphore(8)

        async def one(q: dict) -> None:
            async with slots:
                await target({"id": q["id"], "question": q["question"]})
        await asyncio.gather(*(one(q) for q in questions * args.repeat))
        experiment = None
    else:
        experiment = await in_langsmith(target, questions, args, asdict(setup), dataset)

    name = f"{date.today()}-{args.name}"
    full = config.LOCAL_DIR / "evals"  # with tool results, so evaluators can be rerun for free
    full.mkdir(exist_ok=True)
    (full / f"{name}.json").write_text(json.dumps(
        {"experiment": experiment, "model": args.model, "version": config.AGENT_VERSION,
         "setup": {"safety": setup.safety, "confirm": setup.confirm, "compare": setup.compare, "skills": skills_on}, "answers": answers}))
    score(name, questions)
    print(f"Budget: ${before:.4f} before, ${budget.spent():.4f} after")


async def in_langsmith(target, questions: list[dict], args, setup: dict, dataset: str) -> str:
    from langsmith import Client, aevaluate

    client = Client()
    everything, title = load(dataset), f"apartment-checker-{dataset}"
    if not client.has_dataset(dataset_name=title):
        d = client.create_dataset(title, description=f"{len(everything)} questions, city data of 2026-12-27")
        client.create_examples(dataset_id=d.id, examples=[
            {"inputs": {"id": q["id"], "question": q["question"]}, "outputs": q,
             "metadata": {"type": q["type"]}} for q in everything])
    wanted = {q["id"]: q for q in questions}
    examples = [e for e in client.list_examples(dataset_name=title) if e.inputs["id"] in wanted]
    stale = [e.inputs["id"] for e in examples if e.outputs != wanted[e.inputs["id"]]]
    assert not stale, f"The LangSmith copy differs from the file for {stale}; make a new dataset version."
    result = await aevaluate(
        target, data=examples, evaluators=[all_checks], experiment_prefix=args.name,
        num_repetitions=args.repeat, max_concurrency=8, client=client,
        metadata={"version": config.AGENT_VERSION, "model": args.model, "data_date": "2026-12-27", **setup})
    client.flush()
    return result.experiment_name


if __name__ == "__main__":
    asyncio.run(main())
