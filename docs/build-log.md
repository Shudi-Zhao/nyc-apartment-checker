# Build log

What was built, what went wrong and how it was fixed. Newest phase last.

## Phase 1: data, address matching, MCP server (2026-12-27)

No model was used and no credit was spent. Full check output: `evals/results/phase1-checks.txt`.

| Check | Result |
|---|---|
| Rows downloaded | 10,619,723, equal to the city's own counts for all 6 datasets |
| Hand-checked addresses | 72 of 72 (60 of 60 that should match), 0 silent wrong matches |
| 10 buildings against the city API | 10 of 10 the same, 100 of 100 numbers |
| Slowest tool call | under 40 ms (first call 55 ms) |
| Tests | 69 passed, including refused writes |
| Database | 161 MB |

The first run of the address set scored 71 of 72. The miss was a wrong expected value (see 5).
The same person wrote the matcher and that set, so the sample of 5,000 addresses typed by city
marshals is the harder test. There, 83% matched the city's building and 0.6% matched a building
with a different city ID. The rest were not answered with a match: the tool listed candidates or
found nothing.

### What went wrong

1. **The same building has different IDs in different datasets.** About 1,600 buildings have
   violations filed under a `bin` that differs from the building list. Looking up by `bin` alone,
   as planned, would have made some of them look clean. Records are now linked through the housing
   department's own building number, with a table of 1,790 other IDs.
2. **Placeholder IDs.** About 3,000 active buildings share IDs such as `3000000`. They are never
   used for a lookup.
3. **Junk address ranges.** One building claims numbers 0 to 828 on its street. Ranges wider than
   60 are offered only as candidates.
4. **A fifth of violations are paperwork.** 21% are missing forms, notices or signs. They are
   counted separately, so a missing form does not look like a dangerous home.
5. **The answer key was wrong once.** The city's geocoder read "17-24 Himrod Street" as "24-17 24
   Street". The city's complaint records, and the geocoder given "1724 Himrod Street", both point
   to the building the matcher found. The expected value was corrected.
6. **The first heat rule was wrong.** Going by housing code section counted 14,697 "post a sign"
   violations as heat problems and missed some hot water ones. The rule now uses the wording.
7. **Caveats were silently dropped.** The history tool returned an empty `notes` list, because the
   list was copied before the notes were added. Found by reading real output. Now tested.
8. **A second database connection failed.** Security settings were locked after connecting, so
   opening the database twice in one program broke. They are now set while connecting.

### Choices made

- Answers count **complaints**, each once. The number of problems is shown beside it.
- Complaints flagged as duplicates are left out, so many tenants reporting one outage can count
  as one.
- Heat complaints since 2022 are all under `HEAT/HOT WATER`. `HEATING` is not used.
- About 11% of residential evictions cannot be linked to a listed building. Tools say so.
- Court numbers, marshal names and eviction addresses are not in the database.
- Some owners' bedbug filings contain impossible numbers (414,754 homes in a 4-home building).
  The tool warns about them.

### Known limits

- Many one and two family homes are not in the city's building list.
- A corner building is often listed under only one of its streets.
- Violations and complaints change daily, so the city comparison only holds soon after a download.
