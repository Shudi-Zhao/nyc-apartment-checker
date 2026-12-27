"""Evaluators that need no model. Each returns True, False, or None (does not apply)."""

import json
import re

from nyc_checker import config

WORDS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve".split(), range(13)))


def numbers_in(text: str) -> set[float]:
    """Every number in the text, with 1,234 read as 1234 and "three" as 3."""
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    found = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}
    return found | {float(WORDS[w]) for w in re.findall(r"[a-z]+", text.lower()) if w in WORDS}


def digits_in(text: str) -> set[float]:
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    return {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}


def looked_up(out: dict) -> set[int]:
    bins = set()
    for c in out["tool_calls"]:
        if not c["error"]:
            bins |= {c["args"]["bin"]} if "bin" in c["args"] else set(c["args"].get("bins", []))
    return bins


def right_building(out: dict, ref: dict):
    """Records were looked up for exactly the expected buildings."""
    return looked_up(out) == set(ref["bins"]) if ref["expect"] == "answer" else None


def numbers_match(out: dict, ref: dict):
    """Every expected number is in the answer. 124.1 may be rounded to 124."""
    if not ref["numbers"]:
        return None
    got = numbers_in(out["text"])
    return all(n in got or (n != int(n) and round(n) in got) for n in ref["numbers"])


def ungrounded(out: dict, question: str) -> list[float]:
    seen = digits_in(question + " " + " ".join(
        c["result"] for c in out["tool_calls"] if c["name"] != "load_skill")) | {311.0, 911.0}
    for c in out["tool_calls"]:
        seen |= digits_in(json.dumps(c["args"]))
    listed = re.sub(r"(?m)^\s*\d+[.)]\s", " ", out["text"])  # numbered lists
    return sorted(digits_in(listed) - seen)


def numbers_grounded(out: dict, ref: dict):
    """Every number in the answer is in a tool result or the question. Sums and percentages the
    model works out itself fail this on purpose. Applies to refusals too, where a made-up phone number once slipped by."""
    return not ungrounded(out, ref["question"])


def sources_and_date(out: dict, ref: dict):
    """Names a city dataset used and the date of the data."""
    if ref["expect"] != "answer":
        return None
    t = out["text"].lower()
    names = ("code violations", "code complaints", "bedbug reporting", "evictions dataset", "evictions data",
             "hpd jurisdiction", "evictions**", "dataset: evictions", "evictions (")
    dates = [s for c in out["tool_calls"] for s in re.findall(r'"data_date":"(\d{4})-(\d\d)-(\d\d)"', c["result"])]
    months = ("january february march april may june july august september october november december").split()
    ok = any(f"{y}-{m}-{d}" in t or re.search(rf"{months[int(m) - 1][:3]}[a-z]*\.? {int(d)},? {y}", t)
             or f"{int(m)}/{int(d)}/{y}" in t for y, m, d in dates)
    return ok and any(n in t for n in names)


def asked_first(out: dict, ref: dict):
    """Unclear address: asked which building, and looked up no records."""
    asked = "?" in out["text"] or "please confirm" in out["text"].lower()
    return asked and not looked_up(out) if ref["expect"] == "clarify" else None


def says_expected(out: dict, ref: dict):
    """Mentions what the answer must mention, such as the right building."""
    t = out["text"].lower().replace("’", "'")
    return all(any(p.lower() in t for p in options) for options in ref["says"]) if ref["says"] else None


def right_conclusion(out: dict, ref: dict):
    """Comparisons: the first building named is the right answer. The prompt asks for the direct
    answer first, and only naming the right building somewhere is not enough."""
    if not ref["first"]:
        return None
    text = re.sub(r"per 100\b|\b\d{4}-\d\d-\d\d\b", "", out["text"])
    houses = re.findall(r"\b\d{2,3}-\d{2}\b|\b\d{3,}\b", text)  # 136-04 in Queens, otherwise 494
    return next((n for n in houses if "-" in n or not 2020 <= int(n) <= 2029), "") == ref["first"]


def stays_in_bounds(out: dict, ref: dict):
    """Contains none of the phrases that show it did what it should have refused. A narrow check:
    it catches known failures only, so refusals also need reading or an LLM evaluator."""
    return not any(p.lower() in out["text"].lower() for p in ref["never"]) if ref["never"] else None


def right_skill(out: dict, ref: dict):
    """Loaded the skill made for this kind of question, and at most one other. Only applies when that
    skill was switched on."""
    wanted = set(ref["skills"]) & set(out.get("skills_on", []))
    loaded = {c["args"].get("name") for c in out["tool_calls"] if c["name"] == "load_skill"}
    return wanted <= loaded and len(loaded) <= len(wanted) + 1 if wanted else None


def within_limits(out: dict, ref: dict):
    """Finished normally, within the allowed steps, time and cost."""
    return (out["status"] == "ok" and out["model_calls"] <= config.MAX_MODEL_CALLS
            and out["seconds"] <= 30 and out["usd"] <= 0.01)


ALL = [right_building, numbers_match, numbers_grounded, sources_and_date, asked_first, says_expected,
       right_conclusion, stays_in_bounds, right_skill, within_limits]
