"""Skills: short guides the agent loads only when a question needs them.

Each one is skills/<name>/SKILL.md, with a name and a description at the top. The agent always sees
the descriptions; load_skill gives it the rest.
"""

import re
from dataclasses import dataclass

from langchain_core.tools import StructuredTool

from .config import SKILLS_DIR


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    text: str


def read_all() -> dict[str, Skill]:
    out = {}
    for path in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        m = re.fullmatch(r"---\nname: (\S+)\ndescription: (.+)\n---\n+(.+)", path.read_text().strip(), re.S)
        if not m or m[1] != path.parent.name or "\n" in m[2]:
            raise ValueError(f"{path} needs a name that matches its folder and a one-line description")
        out[m[1]] = Skill(m[1], m[2], m[3])
    return out


def menu(skills: list[Skill]) -> str:
    """The part of the prompt that says which skills exist."""
    lines = "\n".join(f"- {s.name}: {s.description}" for s in skills)
    return ("Skills\nBefore looking up records, load the skill that fits the question with load_skill. "
            f"Load one only if it fits.\n{lines}")


def loader(skills: list[Skill]) -> StructuredTool:
    by_name = {s.name: s for s in skills}

    def load_skill(name: str) -> str:
        """Load the guide for one kind of question."""
        s = by_name.get(name)
        return s.text if s else f"There is no skill called {name}. Skills: {', '.join(by_name)}."

    return StructuredTool.from_function(load_skill)
