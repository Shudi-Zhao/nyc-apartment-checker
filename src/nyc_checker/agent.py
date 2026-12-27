"""The agent: a LangChain agent that answers from the MCP tools.

Usage: python -m nyc_checker.agent "Has 1785 Townsend Ave, Bronx had heat problems?"
"""

import asyncio
import json
import logging
import sys
import time
import warnings
from dataclasses import dataclass, field

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, ModelCallLimitMiddleware
from langchain_core.messages import AIMessage, ToolMessage
from langchain_openai import ChatOpenAI

from . import config
from .budget import Budget, BudgetExceeded, worst_case
from .mcp_server import server

with warnings.catch_warnings():
    warnings.simplefilter("ignore")  # langchain.mcp is in beta and says so on import
    from langchain.mcp import MCPAdapter

PROMPT = """You help people who are thinking of renting in New York City. You answer questions about \
buildings from public city records, using the tools. Never answer about a building from memory.

Finding the building
- Look up every address with find_building before anything else.
- If it returns candidates or none, stop and ask the user which building they mean, listing the \
candidates. Do not pick one yourself.

Every answer about a building includes
1. A direct answer in the first sentence.
2. The key numbers, saying what each one counts.
3. The dates the records cover and the date the data was downloaded.
4. The sources: the names of the city datasets used.
5. What the records cannot show.

Use only numbers that appear in tool results. Write in plain language and keep it under 200 words."""


class BudgetMiddleware(AgentMiddleware):
    """Reserve money before each model call and log the real cost after it."""

    def __init__(self, budget: Budget, model: str, purpose: str):
        super().__init__()
        self.budget, self.model, self.purpose = budget, model, purpose
        self.usd = 0.0

    async def awrap_model_call(self, request, handler):
        chars = len(str(request.system_message or "")) + sum(len(str(m.content)) + len(
            json.dumps(getattr(m, "tool_calls", None) or [], default=str)) for m in request.messages)
        chars += sum(len(str(getattr(t, "args_schema", t))) + len(getattr(t, "description", "") or "")
                     for t in request.tools)
        key = self.budget.reserve(
            self.model, worst_case(self.model, chars, config.MAX_OUTPUT_TOKENS), self.purpose)
        # If the call fails, the reservation stays in the log as spent: it may have been billed.
        response = await handler(request)
        usage = next((m.usage_metadata for m in response.result
                      if isinstance(m, AIMessage) and m.usage_metadata), None)
        if usage:
            self.usd += self.budget.settle(key, self.model, self.purpose, usage)
        return response


@dataclass
class Answer:
    text: str
    status: str  # ok | too_long | timeout | step_limit | budget | cut_off
    usd: float = 0.0
    seconds: float = 0.0
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    tool_calls: list[dict] = field(default_factory=list)  # name, args, result, error


async def ask(question: str, purpose: str = "manual", model: str = config.AGENT_MODEL,
              tags: list[str] | None = None, budget: Budget | None = None) -> Answer:
    """Answer one question, within the limits in config.py."""
    question = question.strip()
    if not question or len(question) > config.MAX_QUESTION_CHARS:
        return Answer(f"Please ask a question of up to {config.MAX_QUESTION_CHARS} characters.", "too_long")

    config.load_env()
    for noisy in ("mcp", "httpx"):
        logging.getLogger(noisy).setLevel(logging.ERROR)
    money = BudgetMiddleware(budget or Budget(), model, purpose)
    llm = ChatOpenAI(model=model, reasoning_effort=config.REASONING_EFFORT, max_retries=2,
                     max_tokens=config.MAX_OUTPUT_TOKENS, timeout=60)
    started = time.perf_counter()
    messages: list = []
    status = "ok"
    try:
        async with asyncio.timeout(config.ANSWER_TIMEOUT_SECONDS):
            async with MCPAdapter(server) as tools:
                agent = create_agent(
                    llm, await tools.list_tools(), system_prompt=PROMPT,
                    middleware=[ModelCallLimitMiddleware(run_limit=config.MAX_MODEL_CALLS), money])
                run = agent.astream(
                    {"messages": [{"role": "user", "content": question}]}, stream_mode="values",
                    config={"run_name": "apartment-checker",
                            "tags": [f"version:{config.AGENT_VERSION}", f"model:{model}",
                                     f"env:{config.ENVIRONMENT}", *(tags or [])],
                            "metadata": {"version": config.AGENT_VERSION, "model": model,
                                         "environment": config.ENVIRONMENT, "purpose": purpose}})
                async for state in run:
                    messages = state["messages"]
    except TimeoutError:
        status = "timeout"
    except BudgetExceeded as e:
        status = "budget"
        print(e, file=sys.stderr)

    # A step-limit stop adds a final AI message that no model wrote, so it has no usage
    ai = [m for m in messages if isinstance(m, AIMessage) and m.usage_metadata]
    results = {m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)}
    calls = []
    for call in (c for m in ai for c in m.tool_calls):
        r = results.get(call["id"])
        text = "" if r is None else r.text
        calls.append({"name": call["name"], "args": call["args"], "result": text,
                      "error": r is None or r.status == "error"})
    text = ai[-1].text if ai and not ai[-1].tool_calls else ""
    if status == "ok" and ai and ai[-1].tool_calls:
        status = "step_limit"
    if status == "ok" and ai and ai[-1].response_metadata.get("finish_reason") == "length":
        status = "cut_off"
    if not text:
        text = "Sorry, I could not finish this answer. Please try a simpler question."
    return Answer(text, status, money.usd, time.perf_counter() - started, len(ai),
                  sum(m.usage_metadata["input_tokens"] for m in ai),
                  sum(m.usage_metadata["output_tokens"] for m in ai), calls)


async def _main() -> None:
    a = await ask(" ".join(sys.argv[1:]))
    print(a.text)
    print(f"\n[{a.status}, {a.model_calls} model calls, {a.input_tokens:,} in, {a.output_tokens:,} out, "
          f"${a.usd:.5f}, {a.seconds:.1f}s] " + " -> ".join(c["name"] for c in a.tool_calls))


if __name__ == "__main__":
    asyncio.run(_main())
    from langsmith import Client
    Client().flush()
