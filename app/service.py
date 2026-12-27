"""Answering for the app: limits first, then the agent, then scores in the background.

The page and the simulated traffic both go through respond(), so both are measured the same way.
"""

import asyncio
import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from evals import online
from nyc_checker import config
from nyc_checker.agent import Answer, Conversation, ask
from nyc_checker.limits import CounterUnavailable, Limits

LIMIT_TEXT = {
    "visit": f"That was the last of the {config.QUESTIONS_PER_VISIT} questions for one visit. The address box and the "
             "saved examples still work.",
    "invite": f"That was the last of the {config.QUESTIONS_PER_INVITE} questions for this invite code today. The address "
              "box and the saved examples still work.",
    "counter": "Questions are not available at the moment. The address box and the saved examples still work.",
    "day": "Today's questions are used up for everyone. The address box and the saved examples still work, and "
           "questions start again tomorrow.",
}
THUMBS = "user_thumbs"
background = ThreadPoolExecutor(max_workers=2, thread_name_prefix="scores")

# One event loop for the whole app. The OpenAI library keeps connections open between questions, and a
# connection stops working when the loop it was opened in is closed.
_loop = asyncio.new_event_loop()
threading.Thread(target=_loop.run_forever, daemon=True, name="agent").start()


def run(coroutine):
    return asyncio.run_coroutine_threadsafe(coroutine, _loop).result()


def _score(question: str, answer: Answer, earlier: list[dict]) -> None:
    try:
        run(online.score(question, answer, earlier=earlier))
    except Exception:  # a failed score must never reach the visitor, but must not vanish either
        logging.getLogger(__name__).exception("Scoring failed for trace %s", answer.run_id)


def respond(question: str, conversation: Conversation, visit: str, limits: Callable[[], Limits] | Limits,
            traffic: str = config.TRAFFIC, code: str | None = None) -> Answer:
    try:
        reached = (limits if isinstance(limits, Limits) else limits()).take(visit, code)
    except CounterUnavailable as e:
        logging.getLogger(__name__).error("The question counter cannot be used: %s", e)
        reached = "counter"
    if reached:
        return Answer(LIMIT_TEXT[reached], f"limit_{reached}")
    earlier = list(conversation.turns)
    answer = run(ask(question, purpose=f"app:{traffic}", conversation=conversation, tags=[traffic],
                     project=config.APP_PROJECT))
    if answer.run_id:
        background.submit(_score, question, answer, earlier)
    return answer


def thumbs(run_id: str, up: bool, traffic: str = config.TRAFFIC) -> None:
    """A click on the thumbs. Sent in the background so the page does not wait."""
    background.submit(online.post, run_id, THUMBS, up, "simulated click" if traffic == "simulated" else None)
