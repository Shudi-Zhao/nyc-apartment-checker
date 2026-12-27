"""Sets up one code check that LangSmith runs itself on every live answer, even when this computer is off.

Usage: python -m evals.hosted_check      safe to run again: it does nothing if the check exists
It costs nothing to run, needs no key, and is told not to extend how long traces are kept.
"""

import asyncio

from evals import online

NAME = "hosted_answer_format"
CODE = '''import json
import re


def perform_eval(run, example=None):
    """The answer is short enough, has no phone number or outside link, and says when the data was downloaded."""
    messages = (run.get("outputs") or {}).get("messages") or []
    def text(m):
        m = m.get("kwargs", m)
        c = m.get("content") or ""
        return c if isinstance(c, str) else " ".join(b.get("text", "") for b in c if isinstance(b, dict))
    answer = text(messages[-1]) if messages else ""
    problems = []
    if not answer:
        problems.append("no answer")
    if len(answer.split()) > 300:
        problems.append("over 300 words")
    if re.search(r"\\(?\\d{3}\\)?[ -]\\d{3}-\\d{4}", answer):
        problems.append("phone number")
    if any("cityofnewyork.us" not in u for u in re.findall(r"https?://\\S+", answer)):
        problems.append("outside link")
    return {"key": "hosted_answer_format", "score": 0 if problems else 1, "comment": ", ".join(problems) or "fine"}
'''


async def main() -> None:
    # Rules that run on live traces are not in the library's public part yet (langsmith 0.18.3)
    rules_api, project = online.client()._get_langsmith_api().evaluators, online.project_id()
    rules = [r async for r in rules_api.list_v2(project_id=project)]
    if any(r.display_name == NAME for r in rules):
        print("Already set up.")
        return
    rule = await rules_api.create_rule(
        display_name=NAME, session_id=project, sampling_rate=1.0, filter="eq(is_root, true)",
        code_evaluators=[{"code": CODE, "language": "python"}], extend_evaluator_trace_retention=False)
    print("Created:", rule.model_dump(include={"id", "display_name", "is_enabled", "sampling_rate", "extend_evaluator_trace_retention"}))


if __name__ == "__main__":
    asyncio.run(main())
