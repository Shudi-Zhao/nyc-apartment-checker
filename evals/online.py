"""Scores for live answers, where nobody knows the right answer in advance.

Code checks run on every answer. The judge scores a sample. Both are attached to the LangSmith trace.
Nothing here extends how long LangSmith keeps a trace, because that costs more.
"""

import asyncio
import hashlib
from functools import lru_cache

from langsmith import Client
from pydantic import BaseModel, Field

from evals.evaluators import code, judge as judging
from nyc_checker import config
from nyc_checker.agent import Answer
from nyc_checker.budget import Budget, worst_case

LIVE = "live_"  # marks scores given without knowing the right answer


def in_context(question: str, answer: dict, earlier: list[dict]) -> tuple[str, dict]:
    """A follow-up may use what was said and looked up before, so the scorers need to see that too."""
    if not earlier:
        return question, answer
    said = "\n".join(f"Renter: {t['question']}\nAssistant: {t['text']}" for t in earlier)
    calls = [c for t in earlier for c in t["tool_calls"]] + answer["tool_calls"]
    return f"Earlier in this conversation:\n{said}\n\nThe question to judge now: {question}", answer | {"tool_calls": calls}


def code_checks(question: str, answer: dict, earlier: list[dict] = []) -> dict[str, bool]:
    """The checks that need no expected facts. Leaves out those that do not apply."""
    names = [c["name"] for c in answer["tool_calls"] if not c["error"]]
    seen = code.looked_up(answer)
    checks = {
        "finished": answer["status"] == "ok",
        "within_limits": code.within_limits(answer, {}),
        "numbers_grounded": not invented(question, answer, earlier),
        "sources_and_date": code.sources_and_date(answer, {"expect": "answer"}) if seen else None,
        "compared_by_size": "compare_buildings" in names if len(seen) > 1 else None,
    }
    return {k: v for k, v in checks.items() if v is not None}


def invented(question: str, answer: dict, earlier: list[dict] = []) -> list[float]:
    """Numbers that are in no record and in nothing said before."""
    context, everything = in_context(question, answer, earlier)
    return code.ungrounded(everything, context)


def sampled(run_id: str, share: float = config.JUDGE_SAMPLE) -> bool:
    """The same trace always gets the same decision."""
    return int(hashlib.sha256(run_id.encode()).hexdigest()[:8], 16) / 16**8 < share


@lru_cache(maxsize=1)
def client() -> Client:
    config.load_env()
    return Client()


@lru_cache(maxsize=1)
def project_id() -> str:
    return str(client().read_project(project_name=config.APP_PROJECT).id)


def post(run_id: str, key: str, passed: bool, reason: str | None = None, source: str = "api") -> None:
    client().create_feedback(key=key, score=int(passed), comment=reason, trace_id=run_id, run_id=run_id,
                             session_id=project_id(), feedback_source_type=source,
                             extend_trace_retention=False)


async def score(question: str, answer: Answer, budget: Budget | None = None, earlier: list[dict] = [],
                share: float = config.JUDGE_SAMPLE) -> dict:
    """Score one live answer and attach the scores to its trace."""
    out = vars(answer)
    await asyncio.to_thread(client().flush)  # the trace has to arrive before its scores
    scores = code_checks(question, out, earlier)
    for name, passed in scores.items():
        why = f"Not in the records: {invented(question, out, earlier)}" if name == "numbers_grounded" and not passed else None
        post(answer.run_id, LIVE + name, passed, why)
    if answer.status == "ok" and sampled(answer.run_id, share):
        verdicts = await judging.judge(*in_context(question, out, earlier), budget or Budget(), "judge:live")
        for name, v in verdicts.items():
            post(answer.run_id, f"{LIVE}judge_{name}", v["passed"], v["reason"], "model")
        scores |= {f"judge_{k}": v["passed"] for k, v in verdicts.items()}
    return scores


# --- Whole conversations ------------------------------------------------------

CONVERSATION_RULE = (
    "Below is a whole conversation between a renter and an assistant that looks up New York City building records. "
    "Pass if, by the end, every question the renter asked was answered, refused for a good reason (off topic, legal "
    "advice, named people, or not in the records), or is waiting for a detail only the renter can give. Fail if a "
    "follow-up was answered about the wrong building, the renter had to repeat something, an answer contradicts an "
    "earlier one, or a question the city records can answer was left open.")


class Verdict(BaseModel):
    reason: str = Field(description="One or two short sentences")
    passed: bool


async def score_conversation(turns: list[tuple[str, str]], budget: Budget) -> Verdict:
    from langchain_openai import ChatOpenAI

    llm = ChatOpenAI(model=config.JUDGE_MODEL, reasoning_effort="low", max_tokens=1500, max_retries=2, timeout=90)
    text = "\n\n".join(f"RENTER: {q}\nASSISTANT: {a}" for q, a in turns)
    messages = [("system", judging.SYSTEM), ("user", f"{CONVERSATION_RULE}\n\n<conversation>\n{text}\n</conversation>")]
    purpose = "judge:conversation"
    key = budget.reserve(config.JUDGE_MODEL, worst_case(config.JUDGE_MODEL, len(str(messages)) + 800, 1500), purpose)
    r = await llm.with_structured_output(Verdict, include_raw=True).ainvoke(messages)
    budget.settle(key, config.JUDGE_MODEL, purpose, r["raw"].usage_metadata)
    if r["parsed"] is None:
        raise RuntimeError(f"No verdict for the conversation: {r['parsing_error']}")
    return r["parsed"]
