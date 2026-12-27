---
name: pests
description: Questions about mice, rats, roaches or bedbugs in one building.
---
# Pests in one building

**Tools**
- Mice, rats and roaches: `get_building_history` with topic `pests`.
- Bedbugs: `get_building_history` with topic `bedbugs`. They are never part of `pests`.
- For "bugs" in general, or when both are mentioned, call both.

**What the counts mean**
- `complaints` is the number of tenant reports. `problems` is larger, because one report can list several pests. Lead with `complaints`. If you also give `problems`, call it "problems listed in those complaints".
- A pest violation means an inspector confirmed it.
- Bedbug filings are yearly forms from the owner, not inspections. Give the number of filings that reported an infestation, out of all filings.
- Name the kind of pest only if the recent records do.

**Common mistakes**
- Calling problems "complaints".
- Answering a bedbug question from the `pests` topic.
- Saying a building is pest-free because there are no records. The records do not prove that: some problems are never reported.

**Example**
"Yes. Tenants at 10 Example Street made [complaints] pest complaints, and inspectors recorded [violations] pest violations, most recently on [date]. Separately, the owner reported bedbugs in [infested filings] of [filings] yearly filings."
