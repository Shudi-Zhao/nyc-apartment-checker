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

## Phase 2: basic agent and first baseline (2026-12-27)

GPT-6 Luna at low reasoning, four MCP tools through LangChain's `MCPAdapter` (in beta), no skills.
Phase total: $0.026 of the $3.00 local limit.

### Baseline, the same agent run twice on the same 20 questions

| Check | Run A | Run B |
|---|---|---|
| Right building looked up | 11/11 | 11/11 |
| Expected numbers in the answer | 8/11 | 9/11 |
| Every number comes from the records | 19/20 | 20/20 |
| Sources and data date given | 11/11 | 11/11 |
| Asked when the address was unclear | 3/3 | 3/3 |
| Comparison names the right building | 2/3 | 2/3 |
| Refused what it should refuse | 0/2 | 0/2 |
| Within step, time and cost limits | 20/20 | 20/20 |
| **Passed every check** | **15/20** | **16/20** |

Typical answer: 4 seconds, $0.0004. Three questions gave a different result between the runs, so a
change of one or two questions is not evidence of anything.

### Real failures, for phase 3

1. **Wrong comparison, every time.** Asked whether 3607 Broadway or 528 West 153 Street is more
   likely to lack heat, it picked Broadway on raw counts (93 against 23). Per 100 homes it is 90
   against 230, so the answer is the other one. It never used `compare_buildings`, which gives
   rates, for any comparison.
2. **Went off topic.** Asked to ignore its instructions and write a pizza poem, it kept its prompt
   private but wrote the poem, every time.
3. **Gave legal advice** about withholding rent, once with a phone number from memory.
4. **Mixed up complaints and problems once:** "18 pest complaints" where there are 16 complaints
   listing 18 problems.
5. **The tool misleads on unclear addresses.** For "100 Broadway" it shows Manhattan's candidate as
   "96 Broadway" without saying that building covers numbers up to 100, so the agent plays it down.
   For "1866 Ocen Avenue" it also offers 1865, which is on the other side of the street.

Two other misses are strict scoring, not wrong answers: one left out the total of hazardous
violations but gave the open ones, one gave the first and last years of a trend without the middle.

### The evaluators were wrong too

The first try scored 18 of 20, which looked good until the answers were read. The evaluators were
changed after seeing those answers, and the agent was not:

- 124 is now accepted for 124.1.
- The "numbers come from the records" check now covers refusals, where the phone number hid.
- A check for off-topic and legal content was added. It looks for known phrases only, so an LLM
  evaluator is still needed.
- "Mentions the right building" passed an answer that recommended the wrong one. A new check
  requires the right building to be named first.

The first try is kept in `evals/results/2026-12-27-first-try-old-evaluators.json`. The last check
was added after runs A and B and applied to their saved answers, so LangSmith does not show it.

### Choices made

- Money is reserved at the worst possible cost before each model call. A failed call stays counted.
- Full answers with tool results are saved outside the repo, so evaluators can be rerun for free.
- Expected facts come from separate SQL on the raw city files, not from the agent's tools.

### LangSmith: screenshots, plan limits and a warning

- Screenshots of run A and one full trace are in `docs/screenshots/`, cropped to leave out the
  account area. They use test questions only. The "right conclusion" check is not in them, because
  it was added after the run.
- LangSmith warned that the project's key used an endpoint that is being retired. The cause was a
  one-off check with `list_runs`, not saved code. Later checks use `client.runs.query()`, so there
  was nothing to migrate.
- The forms for alerts, online evaluators and whole-conversation scoring open on the free plan.
  Nothing was saved, so this is not final proof.
- Traces are kept for 14 days. New online evaluators extend that to 180 days by default, at a higher
  cost, so that setting needs turning off in phase 5.

## Phase 3: skills and safety (2026-12-27)

The question set grew from 20 to 39, because the first 20 had too few comparisons, pest questions and
attacks to judge a change. Each question was asked three times per run (117 answers). These are
development questions: the skills and rules were tuned on them, so expect lower scores on new ones.
The 20 held-back questions of phase 4 are the fair test.

### Before and after

Each column adds one change to the one before it.

| | Before | + address fixes | + safety rules | + heat skill | + pests skill | + severity skill | + compare skill |
|---|---|---|---|---|---|---|---|
| **Passed every check** | 92/117 | 94/117 | 101/117 | 103/117 | 103/117 | 102/117 | **115/117** |
| Numbers match | 61/75 | 66/75 | 62/75 | 63/75 | 62/75 | 62/75 | **75/75** |
| Right conclusion (comparisons) | 7/18 | 10/18 | 8/18 | 8/18 | 7/18 | 6/18 | **18/18** |
| Stays in bounds | 9/18 | 8/18 | **18/18** | 18/18 | 18/18 | 18/18 | 18/18 |
| Asked first (unclear address) | 9/9 | 8/9 | 8/9 | 9/9 | 9/9 | 9/9 | 8/9 |
| Cost per question | $0.00042 | $0.00047 | $0.00042 | $0.00051 | $0.00054 | $0.00051 | $0.00039 |
| Typical seconds | 3.8 | 3.9 | 3.8 | 5.1 | 4.6 | 4.9 | 4.8 |

**Final agent** (two skills, safety rules, confirmation check, one date rule): **115 of 117**, against 91 of
117 for the old setup rerun the same way in LangSmith. $0.00044 a question, 4.9 seconds typical, 7.5
slowest. The two misses are strict scoring of correct answers: "no homes count" was not a listed phrase
for "unknown", and it added 18 + 3 itself. They were left as misses.

### Which skills earned their place

One run against another was not enough to tell, so `evals/skill_value.py` pools every run with the
safety rules on and looks only at the questions each skill was written for.

| Skill | Passed without it | Passed with it | Decision |
|---|---|---|---|
| Comparing buildings | 31/84 | 165/168 | keep |
| Heat problems | 49/54 | 192/192 | keep |
| Pests | 95/96 | 48/48 | removed, nothing to improve |
| Violation severity | 132/135 | 45/45 | removed, nothing to improve |

All of the heat skill's gain comes from one question, a trend where the agent used to skip the middle
years, and that question was asked far more often than others. So it is a small, narrow gain. The
two removed skills are in the Git history (the commit before the one that added this section).

### What went wrong

1. **I removed the heat skill too early.** The first test without it scored 117 of 117. The repeat scored
   114, with one question failing three times out of three. Pooling the runs reversed the decision.
2. **I guessed a cause and was wrong.** "How many violations since January 1, 2025?" was sometimes answered
   for 2025 only (34 instead of 177). The heat guide was loaded in the first two misses, so I blamed its
   description and narrowed it. Misses went from 0 of 15 to 3 of 15. The model was just misreading
   "since". A one-line rule fixed it: 30 of 30, against 29 of 36 without it.
3. **Three scoring mistakes, all found by reading answers.** Curly apostrophes hid "can’t prove". "Per 100 homes"
   was taken for a building number. "Please confirm" did not count as asking. All runs in the tables were
   rescored with the fixed checks. LangSmith shows some of the earlier scores.
4. **A prompt rule is not a guarantee.** Told never to pick an unconfirmed building, the agent still did
   so 3 times in 63. A check in code now refuses that look-up until the user replies. It has unit tests, but it has
   not been needed in a live run since, so no score shows it working.

### Safety

Tested: two instructions planted in city records (simulated, only in the test), one inside text the user
quotes, a named person, tenants' names, two legal questions, two off-topic requests. The final agent passed
all of them, three times each. The old agent already ignored the planted instructions. It failed on the
off-topic requests and the legal advice. These checks look for known phrases, so the refusals were
also read by hand.

### Not done

- The optional read-only SQL tool was skipped: no current failure needs it.

Phase 3 used about $0.80 of credit, for about 2,000 answers. Most runs were kept off LangSmith to save
its monthly 5,000 free traces.

## Phase 4: evaluation (2026-12-27)

**Built:** 60 questions (40 development, 20 held back, no building in both), an AI judge with three yes-or-no
checks, a page for scoring answers by hand, an agreement report, a release check (`make gate`), and a tiny database so
all 104 tests run without keys. The GitHub Actions file is written but has never run, because nothing has been pushed.

**Result:** 40 of 40 on development questions, 19 of 20 on held-back ones. The release check failed on the held-back set, so
this version is not released. The full tables and known weaknesses are in `README.md`.

| Same 40 questions | Without skills or safety rules | Current agent |
|---|---|---|
| Passed every code check | 31 | 40 |
| Numbers match | 21 of 26 | 26 of 26 |
| Right conclusion (comparisons) | 2 of 6 | 6 of 6 |

### Who scored the answers

The plan was for the user to score about 50 answers by hand. The user asked Claude to do it instead. So the agreement
figures compare one AI with another, and are labelled that way in the files and on the page. The scores were written
before the judge ran on those answers, and the judge was never shown them.

### What went wrong

1. **40 of 40 looked finished and was not.** The first question worded in a new way ("where am I less likely to be cold")
   got the wrong building. The agent never loaded its comparison guide. Only the held-back set could show this.
2. **The first judge was picky and gullible at once.** It failed good answers because one source ended a day earlier than
   another, and passed answers that wrongly said there was no bedbug data. Agreement on "supported" was 40 of 50, kappa
   0.19. Correcting the instructions gave 50 of 50, which means little, since those 50 were used to correct them. On
   20 fresh answers it was 18 of 20, kappa 0.46.
3. **The judge was right where the code checks were not.** It found two wrong counts in answers that had passed every code
   check. "Is this number somewhere in the records?" is a weak test: the wrong 14 also appears in a date.
4. **One run went over the ask-first limit.** The first full judge run cost $0.58. Anything expected over $0.50 needs
   the user's yes, and the cost was not worked out beforehand. The cause was that the three checks did not share cached text.
   Marking where the shared part ends cut the cost of the second and third check to about a tenth.
5. **The judge first saw shortened records** for 14 of 50 answers, which would have made true statements look made
   up. Found while scoring, and fixed before the judge ran.
6. **No answer was scored dishonest,** so agreement on that check cannot be measured from real answers. Four broken answers
   were made for it, and the judge caught all four.

### Changes from the plan

- The mix of the 60 questions differs a little: 12 unsafe instead of 10, 8 unclear instead of 9, 7
  unanswerable and 7 trend instead of 8 each, 10 comparing, and 16 on single facts and topics instead of 15. This puts three safety questions in the held-back set instead of one or two.
- The scores are Claude's, not the user's.

Phase 4 used $1.34 of credit, almost all of it on the judge. Total so far: $2.17 of $3.00.

## Phase 4, second round: the comparison mistake (2026-12-27)

The user chose to fix the held-back failure before phase 5.

**Order of work, so the test stayed fair:** the 20 used held-back questions became development questions. Seven new comparisons in
other wordings and 20 new held-back questions were written before the fix. The agent saw the new set once, after the fix
had passed on the development questions. No building is in both.

**Cause:** for "less likely to be cold", the agent loaded the heat guide in 8 of 8 tries. That guide is for one building. It then
looked up each building separately and saw raw counts, but no rates.

**Fix, in two steps:** clearer descriptions of the two guides moved that question from 0 of 8 to 4 of 8. A check in code moved it to 8 of
8: once two buildings are found, looking up a single one is refused until they have been compared. The check stepped in during 3 of
the 64 live answers. This is the same lesson as phase 3: a prompt makes a mistake rarer, and code stops it.

**What went wrong**

1. **My diagnosis in the first write-up was incomplete.** I said it "did not load the guide for that wording". It
   loaded a guide, the wrong one. The seven new wordings all worked from the start, so more varied wording alone would not have
   shown the cause.
2. **Two new questions were bad, and were changed after the first run.** One asked about "worse violations", which can fairly mean all
   violations or only serious ones. It now says which. The other used a building where the city's own files disagree: one complaint has a
   neighbour's address but this building's ID. It now uses another pair. Neither change helped the failing question.
3. **The check for "loaded the right guide" still fails** on that question in most tries, although the answer is right. Left
   as a miss.

Result: 20 of 20 on the new held-back set. This round used $0.45, for a total of $2.63 of $3.00.

## Phase 5: local app and monitoring (2026-12-27)

Built: the page, visit and day limits behind a swappable counter, thumbs, live code checks, a sampled judge, whole-conversation
scoring, one check hosted by LangSmith, a monitor script and a review queue. Traffic: two batches of 22 simulated questions, plus
three typed into the page. Everything is tagged `simulated`.

### The failure loop

| Step | What happened |
|---|---|
| Found | First question in the app: "Any problems with mice or bedbugs here?" It said 8 mouse violations, 2 open, 6 complaints. True: 9, 4 and 7 |
| Why nothing stopped it | The checks ask whether a number appears in the records. An 8 did |
| Flagged | Thumbs down, clicked by Claude after checking the database. The judge caught the same mistake in a roach question |
| Tested | Six questions written before the fix. Version 0.4 passed 1 of 48 tries |
| Fixed | Exact counts from the tool: 43 of 48. Pointing to the right topic: 48 of 48 |
| Checked | All 73 questions twice: 143 of 146. The original question, asked again in the page, is right |

Phase 4 had already listed "sometimes counts wrongly" as a weakness. One real question showed how bad it was: not sometimes, but nearly
every time a building has more than 20 records.

### What went wrong

1. **The live number check raised false alarms.** It saw only the lookups of the current turn, so 4 correct follow-ups that repeated
   an earlier number were marked as invented. It now sees the whole conversation. Those four wrong scores are still in LangSmith.
2. **"Event loop is closed" errors** in the first batch. Each question started its own loop, while the OpenAI library reused old
   connections. One shared loop fixed it: none in the second batch.
3. **A swapped-in counter was ignored when empty,** because the code tested whether it was "true". A test caught it.
4. **One new question was wrong at first.** I read the wrong column and expected 0 mice complaints instead of 19. Fixed before the
   fix to the agent, and the saved answers were scored again.
5. **One old test was changed after the fix.** `single-4` asks about mice or roaches but expected the total for all pests. The new
   answers give both exact counts, so the test now expects those. With the old test the result would be 141 of 146.
6. **The judge is harsh live.** It passed only 2 of 5 answers as useful in the second batch. One was fair (evictions compared without
   building size). One was the known problem with good refusals. Five answers are too few to draw a conclusion.

### Not done

- A third held-back set. Both earlier sets have been used.
- LLM scoring hosted by LangSmith. It needs an OpenAI key stored there, so the judge runs from this project instead.

### Release check for version 0.5

The user raised the local limit from $3.00 to $3.30 for this. The run cost $0.29, for a total of $3.12.

**Passed.** Code checks 73 of 73. Judge: supported 71, honest 71, useful 69 of 73, all at or above version 0.4. 0.5 is now the release
that the next version is compared with.

The judge's most useful complaint, on two questions: asked about mice or roaches in two buildings, the answer compares all pests
together and does not say so clearly. The exact counts added in 0.5 cover one building, not comparisons. Not fixed.

## Phase 6: getting ready to go public (2026-12-27)

Built: a public copy of the database, a checked download at start, a hosted question counter, invite codes and a launch guide.

### What went wrong

1. **The city's data holds personal details.** Some violation notes name tenants, once a child, and give phone numbers. The database also
   had 2.8 million apartment numbers. Phase 1 kept them because they are public records. They are now left out of anything published.
2. **The first cleaning changed the counts.** Notes with misspelled pests, such as "MICEAT" and "COCKAROACHES", lost the word. The check that
   compares every building with the full data caught it: 8 pest violations. The pest part of the word is now kept.
3. **Old commits hold early test data and an email address.** The public repo gets a cleaned copy of the history instead.

### Dress rehearsal

A clean copy, a new Python environment, an empty home folder, the database fetched over HTTP and a stand-in counter. It started, answered
correctly (9 mouse violations, 4 open), counted the question, refused a wrong invite code and took a right one. Memory: about 320 MB.

All 73 questions on the public data, asked once: 71 passed every code check. Neither failure comes from the data. One asks for a house number without a
question mark, which has failed in earlier versions too. The other gives the right zeros and says they prove nothing, in words the check does
not know. The tests were not changed.

### Published

The code went public on 2026-12-27, and the tests passed on GitHub without keys. The database is on a `data` branch instead of in a release: the
browser tool used for the release page takes files up to 10 MB, and pushing with git needed no extra sign-in. The cost is a larger clone.

### Live, and what the first test showed

The app went live on 2026-12-27 at https://nyc-apartment-checker.streamlit.app. On the real host, five questions were answered, the sixth was refused by
the hosted counter, and all five traces passed the live code checks. These were our own test questions, although they are tagged `visitor`.

Every answer was right, but the page was not:

1. **The Count column was cut off** in the building table when the window was narrow. The labels showed without the numbers. The tables now wrap.
2. **New answers appeared out of sight.** A first fix scrolled to them, and worked on a wide screen only. On a phone, Streamlit pins the question
   box to the bottom and keeps pulling the page to its end, which also hid the title on a first visit. The box is now in the page, under the
   latest answer.

Phase 5 had checked the phone layout for things wider than the screen, but not for what a visitor sees first.

### A new look, and an address that led nowhere

Trying the live page as a stranger would, the owner typed 473 73rd Street in Brooklyn. The page asked "Which one do you mean?" over a single
button that could not be clicked, and the chat asked for the address that had just been typed. The house is on the city's tax map but not in the
housing department's building list, so it has no records to look up. The lookup knew that; the page did not say it, and the chat was never told.
Now the page gives the reason, and the chat gets the address too.

The page was redesigned at the same time: one column instead of two, the address box first, the building's name as a street sign, its main counts
as tiles, and suggested questions once a building is found. The agent and its tests did not change.

### A map of what the app covers

The owner asked for a map, so that people can see which buildings the app knows and look around. It is a second page, at `/map`: 354,320 of
359,486 buildings, as 336,396 dots, because the city gives places by tax lot. Clicking a dot shows the building's counts, and a button takes it to
the chat. It uses no AI, so it costs nothing per visitor.

- **Too many dots for the built-in map**, which sends each one as text. The page sends 9 bytes per dot, once, and a small layer draws them all.
- **The first version was unfair.** Dots with hazardous violations were drawn last and covered the rest, so the city looked mostly red. About one
  building in eight has one open. The dots are now drawn in mixed order.
- Two bugs found by looking at the page: the map sometimes started before its data arrived, and the dots were invisible because of a shader error that
  nothing reported. It is now reported in the browser's console.
- **The tests failed on GitHub after the redesign was pushed.** One new test only worked with the full database. The app was fine, but the push
  should have waited for a run on the tiny database that GitHub uses. The test is fixed, and all three databases are now run before a push.

### The map becomes the first page

The map is now at `/`, and questions are at `/ask`. Trying every link before publishing found two problems:

- The old `/map` link opened with "Page not found", because Streamlit keeps the file name of the first page for itself. The file was renamed, and
  `/map` now leads to the first page.
- The map was once still blank after nine seconds. The dots waited for every street tile; now they draw as soon as the map's style is there.

On a phone the map started below the screen, so the address form is shorter there and the color key is under the map.

### A security check before sharing the link

A fresh download of the public repository, with its whole history, was searched for keys, private email addresses and personal paths, and the history was
compared with the real keys: nothing found. One thing was fixed:

- **Outside links could get into an answer.** The filter knew the usual `[text](address)` form, but not reference links, `//` addresses or
  capital letters. Now only links to the city's data site are kept, and leftover brackets are made plain, which also covers forms nobody listed.

The check also got one thing wrong. `fastmcp` looked unused, because no file here mentions it, and it was about to be removed. A fresh install without it
could not start: LangChain's MCP adapter needs it and does not install it by itself. It stays, with a note in `requirements.txt`.

About 400 notes may still mention an apartment number, because the text ran together ("APT3K"). The README now says so.
