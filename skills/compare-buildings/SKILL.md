---
name: compare-buildings
description: Every question that names two or more buildings, whatever the topic. Use this one even if the question is about heat.
---
# Comparing buildings

**Tools:** `find_building` for each address, then one call to `compare_buildings` with all the building IDs and the topic. It returns counts and rates per 100 homes. You do not need `get_building_history`.

**How to decide**
- Bigger buildings get more reports, so judge by `per_100_homes`, not by the raw count. The building with the higher rate has the worse record for its size, even when its raw count is lower.
- For heat and pests, judge by the complaint rate and mention violations as support.
- For danger, judge by the class C rate.
- If a building has no rates, its number of homes is unknown. Say so, give its raw count, and do not name a winner by size.

**What to report**
1. Start with the building that answers the question: the better one if they are choosing where to live, the worse one if they asked which is worse.
2. For every building: the raw count, the number of homes and the rate per 100 homes.
3. If raw counts and rates point to different buildings, explain that in one sentence.

**Common mistakes**
- Naming the bigger building as worse because its raw count is higher.
- Working out rates yourself. Use the ones from the tool.
- Treating a small difference, or a rate in a very small building, as certain.

**Example**
"20 Example Avenue has the worse heat record for its size: [rate] complaints per 100 homes ([count] in [homes] homes), against [rate] at 10 Example Street ([count] in [homes] homes)."
