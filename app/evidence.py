"""Turns what the agent looked up into the source panel, and makes answers safe to show."""

import json
import re
from html import escape

TOPICS = {"heat": "Heat and hot water", "pests": "Pests", "violations": "Violations", "bedbugs": "Bedbugs",
          "evictions": "Evictions", "overview": "Everything on record"}
OWN_SITE = "https://data.cityofnewyork.us/"


def history_rows(d: dict) -> list[tuple[str, int]]:
    """The counts of one building that were looked up. Topics that were not looked up are left out."""
    rows = []
    if c := d.get("complaints"):
        rows.append(("Tenant complaints", c["complaints"]))
    if v := d.get("violations"):
        rows += [("Violations", v["violations"]), ("Immediately hazardous (class C)", v["class_c_immediately_hazardous"]),
                 ("Violations still open", v["still_open"])]
    for p in d.get("by_pest") or []:
        if p["complaints"]:
            rows.append((f"Complaints about {p['pest']}", p["complaints"]))
        if p["violations"]:
            rows.append((f"Violations for {p['pest']}", p["violations"]))
    if b := d.get("bedbugs"):
        rows += [("Bedbug reports by the owner", b["filings"]), ("Reports with an infestation", b["filings_with_infestation"])]
    if e := d.get("evictions"):
        rows.append(("Residential evictions", e["residential"]))
    return rows


def building_html(b: dict, d: dict | None = None) -> str:
    """The building as a street sign and, if its records were looked up, the main counts as tiles."""
    facts = ", ".join(filter(None, [f"{b['homes']} homes" if b["homes"] else None,
                                     f"built {b['year_built']}" if b["year_built"] else None]))
    html = (f'<h2 class="sign"><strong>{escape(b["address"].title())}</strong><span>{escape(b["borough"].title())}</span></h2>'
            + (f'<p class="facts">{escape(facts)}</p>' if facts else ""))
    if not d:
        return html
    c, v, bugs, e = d["complaints"], d["violations"], d["bedbugs"], d["evictions"]
    tiles = [("Violations", v["violations"], f"{v['still_open']:,} still open", False),
             ("Immediately hazardous", v["class_c_immediately_hazardous"], "class C violations", True),
             ("Tenant complaints", c["complaints"], "made to the city", False),
             ("Bedbug infestations", bugs["filings_with_infestation"], f"in {bugs['filings']:,} owner reports", False),
             ("Evictions", e["residential"], "residential", False)]
    return html + '<dl class="tiles">' + "".join(
        f'<div{" class=hazard" if hazard and n else ""}><dt>{name}</dt><dd class="n">{n:,}</dd><dd class="note">{note}</dd></div>'
        for name, n, note, hazard in tiles) + "</dl>"


def panel(tool_calls: list[dict]) -> list[dict]:
    """One card per lookup: title, period, a table and the city datasets behind it."""
    cards = []
    for c in tool_calls:
        if c["error"] or c["name"] not in ("get_building_history", "compare_buildings"):
            continue
        d = json.loads(c["result"])
        if c["name"] == "get_building_history":
            title = f"{d['building']['address'].title()}, {d['building']['borough'].title()}"
            table = [{"Record": name, "Count": n} for name, n in history_rows(d)]
        else:
            title = "Side by side"
            keys = list(dict.fromkeys(k for b in d["buildings"] for k in b["counts"]))
            table = [{"Record": k.replace("_", " ").capitalize()} | {
                b["building"]["address"].title():
                    f"{b['counts'].get(k, 0)}" + (f" ({b['per_100_homes'][k]:g} per 100 homes)"
                                                  if k in (b["per_100_homes"] or {}) else "")
                for b in d["buildings"]} for k in keys]
        cards.append({"title": title, "topic": TOPICS.get(d["topic"], d["topic"].title()),
                      "period": f"{d['period_start']} to {d['period_end']}", "table": table, "sources": d["sources"]})
    return cards


def safe(text: str) -> str:
    """Records contain free text, and the model could repeat a link or picture from them. Links stay only
    if they go to the city's data site. Dollar signs would otherwise be shown as formulas."""
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]*)\]\(([^)]*)\)",
                  lambda m: m[0] if m[2].strip().startswith(OWN_SITE) else m[1], text)
    text = re.sub(r"\b(?:https?://|www\.)\S+", lambda m: m[0] if m[0].startswith(OWN_SITE) else "(link removed)", text)
    return text.replace("$", "\\$")
