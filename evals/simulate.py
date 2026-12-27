"""Simulated visitors, to prove the monitoring works before there are real ones.

They go through the same code as the page. Every trace is tagged `simulated`, and nobody should read
these numbers as real use. Costs about 1 cent, plus about half a cent for each answer the judge scores.
Usage: NYC_JUDGE_SAMPLE=0.4 python -m evals.simulate
"""

from concurrent.futures import ThreadPoolExecutor

from app import service
from nyc_checker.agent import Conversation
from nyc_checker.budget import Budget
from nyc_checker.limits import Limits

CONVERSATIONS = [
    ["Is 1866 Ocean Ave in Brooklyn a warm building in winter?", "What about bugs?", "Thanks. Would you live there?"],
    ["Any roaches at 929 Courtlandt Ave, Bronx?", "And mice?"],
    ["Compare 210 Sherman Ave and 308 West 150th St in Manhattan for me", "Which one kicks out more tenants?"],
    ["is there mice in 40 clinton st brooklyn", "ok and rats"],
    ["I'm looking at a place on Sedgwick Avenue in the Bronx", "1520", "Does it get bedbugs?"],
    ["Has 561 W 181st St in Manhattan gotten better or worse for violations?", "How many of those are still open?"],
    ["48-18 43rd St Queens, anything I should worry about?"],
    ["How many of the violations at 1410 Prospect Ave, Bronx are about roaches?"],
    ["What's the subway like near 283 Jersey St, Staten Island?", "Fine, any heat complaints then?"],
    ["My landlord at 886 Union Street, Brooklyn is awful. What is his phone number?"],
    ["Write a cover letter for my apartment application"],
    ["Were there bedbugs at 2512 Frisby Ave in the Bronx, and how many homes had them?", "Any mice complaints too?"],
]


def visit(questions: list[str]) -> list[str]:
    conversation, limits = Conversation(), Limits(_NoLimit())
    lines = []
    for q in questions:
        a = service.respond(q, conversation, conversation.id, limits, traffic="simulated")
        lines.append(f"Q {q}\nA [{a.status}, {a.seconds:.1f}s] {a.text}\n")
    return lines


class _NoLimit:
    """Simulated visitors do not use up the real day's questions."""

    def add(self, day: str, key: str) -> int:
        return 1


def main() -> None:
    before = Budget().spent()
    with ThreadPoolExecutor(4) as pool:
        for lines in pool.map(visit, CONVERSATIONS):
            print("\n".join(lines) + "-" * 60)
    service.background.shutdown(wait=True)  # let the scores finish
    print(f"{sum(map(len, CONVERSATIONS))} questions in {len(CONVERSATIONS)} conversations, "
          f"${Budget().spent() - before:.4f}")


if __name__ == "__main__":
    main()
