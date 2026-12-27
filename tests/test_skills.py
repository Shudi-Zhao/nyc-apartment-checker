import re

from nyc_checker.agent import PROMPT, SAFETY, Setup
from nyc_checker.skills import loader, menu, read_all


def test_every_skill_is_complete():
    skills = read_all()
    assert skills
    for s in skills.values():
        assert "**Common mistakes**" in s.text and "**Example**" in s.text and "**Tool" in s.text


def test_skills_hold_no_figures_the_agent_could_repeat_as_facts():
    for s in read_all().values():
        text = s.text.replace("10 Example Street", "").replace("20 Example Avenue", "")
        text = re.sub(r"per(_| )100(_| )homes|(?m:^\d\. )", "", text)
        assert not re.findall(r"\d+", text), s.name


def test_menu_shows_descriptions_but_not_the_guides():
    skills = list(read_all().values())
    shown = menu(skills)
    assert all(s.description in shown and s.text not in shown for s in skills)


def test_unknown_skill_gives_the_list():
    tool = loader(list(read_all().values()))
    assert "pests" in tool.invoke({"name": "../../.env"})


def test_setup_switches_parts_on_and_off():
    prompt, tools = Setup(safety=False, skills=()).prompt_and_tools()
    assert prompt == PROMPT and tools == []
    prompt, tools = Setup(skills=("pests",)).prompt_and_tools()
    assert SAFETY in prompt and "- pests:" in prompt and "- heat-problems:" not in prompt and len(tools) == 1
