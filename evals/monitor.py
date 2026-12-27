"""Looks at recent live traces: scores finished conversations, checks for trouble, fills the review queue.

Usage: python -m evals.monitor [--hours 24] [--idle 10]      exits with an error if something needs attention

This is the scripted stand-in for LangSmith's alerts, which need Slack, PagerDuty or a webhook.
"""

import argparse
import asyncio
import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from evals import online
from nyc_checker import config
from nyc_checker.budget import Budget

QUEUE = "Apartment checker: answers to review"
STATE = config.LOCAL_DIR / "monitor.json"  # what was already queued or scored
CONVERSATION = "live_conversation"
MAX_CONVERSATIONS = 10  # per run, to cap the cost
RULES = {  # what counts as trouble
    "Failed or unfinished answers, share": ("<=", 0.05),
    "Typical seconds": ("<=", 10),
    "Slowest seconds": ("<=", 30),
    "Dollars per question": ("<=", 0.002),
    "Lowest code check, share passed": (">=", 0.95),
    "Lowest judge score, share passed": (">=", 0.80),
    "Thumbs up, share": (">=", 0.70),
}


def text_of(message: dict) -> tuple[str, str]:
    """Type and text of one message, in either of the two shapes LangSmith returns."""
    m = message.get("kwargs", message)
    content = m.get("content") or ""
    if isinstance(content, list):
        content = " ".join(b.get("text", "") for b in content if isinstance(b, dict))
    return m.get("type") or m.get("role") or "", content


def turn(run) -> tuple[str, str]:
    """The last question and the final answer of one trace."""
    questions = [t for kind, t in map(text_of, (run.inputs or {}).get("messages", [])) if kind in ("human", "user")]
    answers = [t for kind, t in map(text_of, (run.outputs or {}).get("messages", [])) if kind in ("ai", "assistant") and t]
    return questions[-1] if questions else "", answers[-1] if answers else ""


def passed(runs: list) -> dict[str, tuple[int, int]]:
    """For each score: how many passed, out of how many."""
    totals: dict = defaultdict(lambda: [0, 0])
    for r in runs:
        for key, s in (r.feedback_stats or {}).items():
            if s.avg is not None and key != CONVERSATION:  # that one belongs to the thread, not the answer
                totals[key][0] += round(s.avg * s.n)
                totals[key][1] += s.n
    return {k: tuple(v) for k, v in sorted(totals.items())}


def measure(seconds: list[float], failed: int, usd: list[float], scores: dict) -> dict[str, float]:
    share = {k: ok / n for k, (ok, n) in scores.items()}
    judged = [v for k, v in share.items() if "judge_" in k]
    checks = [v for k, v in share.items() if k.startswith(online.LIVE) and "judge_" not in k]
    out = {"Failed or unfinished answers, share": failed / len(seconds),
           "Typical seconds": statistics.median(seconds), "Slowest seconds": max(seconds)}
    if usd:
        out["Dollars per question"] = statistics.mean(usd)
    if checks:
        out["Lowest code check, share passed"] = min(checks)
    if judged:
        out["Lowest judge score, share passed"] = min(judged)
    if "user_thumbs" in share:
        out["Thumbs up, share"] = share["user_thumbs"]
    return out


def trouble(measured: dict[str, float]) -> list[str]:
    ok = {"<=": lambda v, limit: v <= limit, ">=": lambda v, limit: v >= limit}
    return [k for k, v in measured.items() if not ok[RULES[k][0]](v, RULES[k][1])]


async def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--hours", type=float, default=24)
    p.add_argument("--idle", type=float, default=10, help="minutes without a new question before a conversation counts as finished")
    p.add_argument("--version", help="only answers from this version, such as 0.5")
    args = p.parse_args()
    client, project, now = online.client(), online.project_id(), datetime.now(timezone.utc)
    runs = [r async for r in client.runs.query(
        project_ids=[project], is_root=True, include_subtree_usage=True, min_start_time=now - timedelta(hours=args.hours),
        selects=["ID", "NAME", "THREAD_ID", "START_TIME", "END_TIME", "LATENCY_SECONDS", "STATUS", "TAGS", "INPUTS",
                 "OUTPUTS", "FEEDBACK_STATS", "TOTAL_COST"])]
    runs = [r for r in runs if r.name == "apartment-checker" and r.end_time
            and (not args.version or f"version:{args.version}" in (r.tags or []))]
    if not runs:
        print("No live answers in this period.")
        return 0
    state = json.loads(STATE.read_text()) if STATE.exists() else {"queued": [], "conversations": []}

    # Conversations that have gone quiet
    threads = defaultdict(list)
    for r in sorted(runs, key=lambda r: r.start_time):
        threads[r.thread_id].append(r)
    done = [(t, rs) for t, rs in threads.items() if t and len(rs) > 1 and t not in state["conversations"]
            and rs[-1].end_time < now - timedelta(minutes=args.idle)][:MAX_CONVERSATIONS]
    budget = Budget()
    verdicts = await asyncio.gather(*(online.score_conversation([turn(r) for r in rs], budget) for _, rs in done))
    bad_threads = []
    for (thread, rs), v in zip(done, verdicts):
        client.create_feedback(key=CONVERSATION, score=int(v.passed), comment=v.reason, thread_id=thread,
                               session_id=project, feedback_source_type="model", extend_trace_retention=False)
        state["conversations"].append(thread)
        print(f"conversation {'ok  ' if v.passed else 'FAIL'} {len(rs)} turns: {v.reason}")
        bad_threads += [str(rs[-1].id)] if not v.passed else []

    # Anything that failed a score goes to a person
    bad = [str(r.id) for r in runs if any(s.avg is not None and s.avg < 1 for s in (r.feedback_stats or {}).values())]
    new = [i for i in dict.fromkeys(bad + bad_threads) if i not in state["queued"]]
    if new:
        queue = next(client.list_annotation_queues(name=QUEUE), None) or client.create_annotation_queue(
            name=QUEUE, description="Live answers that failed a check, the judge or a visitor's thumbs. A confirmed mistake "
                                    "becomes a new test question.")
        client.add_runs_to_annotation_queue(queue.id, run_ids=new)
        state["queued"] += new
    STATE.write_text(json.dumps(state))

    scores = passed(runs)
    measured = measure([r.latency_seconds for r in runs], sum(r.status != "success" for r in runs),
                       [float(r.total_cost) for r in runs if r.total_cost], scores)
    wrong = trouble(measured)
    simulated = sum("simulated" in (r.tags or []) for r in runs)
    print(f"\n{len(runs)} answers in {len(threads)} conversations, last {args.hours:g} hours ({simulated} simulated)" + (f", version {args.version}" if args.version else ""))
    for k, v in measured.items():
        print(f"{'ALERT' if k in wrong else 'ok   '} {k}: {v:.4g} (limit {RULES[k][0]} {RULES[k][1]})")
    for k, (ok, n) in scores.items():
        print(f"      {k}: {ok} of {n}")
    print(f"{len(new)} answers added to the review queue")
    out = config.LOCAL_DIR / "monitor"
    out.mkdir(exist_ok=True)
    (out / f"{now:%Y-%m-%d-%H%M%S}-{args.version or 'all'}.json").write_text(json.dumps(
        {"at": now.isoformat(), "version": args.version, "answers": len(runs), "simulated": simulated, "conversations": len(threads),
         "measured": measured, "alerts": wrong, "scores": scores, "queued": len(new),
         "conversations_scored": [{"turns": len(rs), "passed": v.passed} for (_, rs), v in zip(done, verdicts)]}, indent=1))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
