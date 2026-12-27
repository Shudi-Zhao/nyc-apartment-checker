"""Read-only MCP server over New York City's public housing records.

Run: python -m nyc_checker.mcp_server   (talks over stdin and stdout)
"""

from datetime import date
from functools import lru_cache, wraps
from typing import Annotated, Literal, get_args

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from . import address as matching
from .config import MAX_COMPARE, MAX_ROWS, START_DATE
from .store import QueryTimeout, Session, Store

Topic = Literal["heat", "pests", "violations", "bedbugs", "evictions"]
Bin = Annotated[int, Field(description="City building ID (7 digits), from find_building",
                           ge=1000001, le=5999999)]


# --- Output shapes ----------------------------------------------------------

class Source(BaseModel):
    dataset: str
    dataset_id: str
    url: str
    data_date: date = Field(description="Day the data was downloaded")
    covers: str


class Building(BaseModel):
    bin: int | None = Field(description="Building ID. Null means its records cannot be looked up.")
    address: str
    also_covers: str | None = Field(None, description="Other house numbers this same building has on "
                                                      "that street, such as '96 to 100'")
    borough: str
    zip: str | None = None
    bbl: int | None = Field(None, description="Tax lot. One lot can hold several buildings.")
    homes: int | None = Field(None, description="Number of homes, when known")
    homes_source: str | None = None
    stories: int | None = None
    year_built: int | None = None
    buildings_on_lot: int | None = None
    record_status: str | None = Field(None, description="Status in the city's building list")


class FoundBuilding(BaseModel):
    status: Literal["match", "candidates", "none"] = Field(
        description="match: one certain building. candidates: ask the user which one. none: not found.")
    reason: str
    notes: list[str]
    building: Building | None
    candidates: list[Building]
    sources: list[Source]


class YearCount(BaseModel):
    year: int
    count: int


class ComplaintCounts(BaseModel):
    complaints: int = Field(description="Complaints (calls), each counted once. Duplicates left out.")
    problems: int = Field(description="Problems reported in them. One complaint can list several.")
    open_problems: int
    complaints_by_year: list[YearCount]
    most_recent: date | None


class ViolationCounts(BaseModel):
    violations: int
    class_c_immediately_hazardous: int
    class_b_hazardous: int
    class_a_non_hazardous: int
    class_i_information: int
    still_open: int
    still_open_class_c: int
    paperwork: int = Field(description="Of the violations, those about missing forms, notices or "
                                       "signs instead of conditions in the building")
    violations_by_year: list[YearCount]
    most_recent: date | None


class ViolationRow(BaseModel):
    violation_id: int
    inspected: date
    hazard_class: str
    is_open: bool
    status: str | None
    apartment: str | None
    description: str | None = Field(description="Shortened city text")


class ComplaintRow(BaseModel):
    complaint_id: int
    received: date
    category: str
    problem: str | None
    is_open: bool


class BedbugFiling(BaseModel):
    filed: date
    period_start: date | None
    period_end: date | None
    homes: int | None
    infested_homes: int | None
    reinfested_homes: int | None


class BedbugCounts(BaseModel):
    filings: int = Field(description="Yearly reports filed by the owner")
    filings_with_infestation: int
    bedbug_violations: int
    recent_filings: list[BedbugFiling]


class EvictionCounts(BaseModel):
    residential: int
    commercial: int
    residential_by_year: list[YearCount]


class PestCount(BaseModel):
    pest: str
    complaints: int | None = Field(description="Null: the city does not record this pest separately in complaints")
    violations: int
    violations_still_open: int


class BuildingHistory(BaseModel):
    building: Building
    topic: str
    period_start: date
    period_end: date
    complaints: ComplaintCounts | None = None
    violations: ViolationCounts | None = None
    by_pest: list[PestCount] | None = Field(None, description="Exact counts for each kind of pest. Use these; "
                                                              "never count from the recent lists.")
    bedbugs: BedbugCounts | None = None
    evictions: EvictionCounts | None = None
    recent_violations: list[ViolationRow] = []
    recent_complaints: list[ComplaintRow] = []
    rows_limited_to: int
    notes: list[str]
    sources: list[Source]


class ComparedBuilding(BaseModel):
    building: Building
    counts: dict[str, int]
    per_100_homes: dict[str, float] | None = Field(
        description="Null when the number of homes is unknown")


class Comparison(BaseModel):
    topic: str
    period_start: date
    period_end: date
    buildings: list[ComparedBuilding]
    notes: list[str]
    sources: list[Source]


class DatasetInfo(Source):
    rows: int
    first_record: date | None
    last_record: date | None
    rows_without_building_id: int
    duplicates_left_out: int


class DataInfo(BaseModel):
    datasets: list[DatasetInfo]
    definitions: dict[str, str]
    limits: list[str]


# --- Fixed wording ----------------------------------------------------------

DEFINITIONS = {
    "complaint": "One report by a tenant to the city. It can list several problems. Problems the "
                 "city marked as duplicates are left out, so many tenants reporting the same "
                 "outage can count as one.",
    "violation": "A breach of the housing code recorded by a city inspector.",
    "class C": "Immediately hazardous, such as no heat, lead paint or a rat infestation.",
    "class B": "Hazardous.",
    "class A": "Non-hazardous.",
    "class I": "Information orders, such as a missing owner registration.",
    "paperwork": "Violations about missing forms, notices or signs, not conditions in the building.",
    "heat": "Complaints in the city's HEAT/HOT WATER category, and violations for no heat or no "
            "hot water. Water that is too hot and locked boiler rooms are not included.",
    "pests": "Complaints in the city's PESTS category, and violations for roaches, mice, rats and "
             "other vermin. Bedbugs are a separate topic.",
    "bedbug filing": "A yearly report by the building owner, not an inspection.",
    "eviction": "An eviction carried out by a city marshal. Filed cases are not included.",
}
NO_PROOF = ("Few or no records does not prove a building is problem-free: some problems are never "
            "reported.")
EVICTION_GAP = ("About 1 in 9 residential evictions cannot be linked to a building in the city's "
                "list, so eviction counts can be too low.")
RATE_NOTE = ("Bigger buildings get more reports. Compare the rates per 100 homes, not the raw counts. "
             "Rates in very small buildings swing a lot.")


# --- Helpers ----------------------------------------------------------------

server = MCPServer(
    "nyc-housing-records",
    instructions="Public New York City housing records by building. Start with find_building. If it "
                 "returns candidates, ask the user to choose; never pick one yourself.",
)
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True,
                            open_world_hint=False)


@lru_cache(maxsize=1)
def store() -> Store:
    return Store()


def tool(fn):
    """Register a tool and turn a time-out into a message the model can use."""
    @wraps(fn)
    def run(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except QueryTimeout:
            raise ToolError("The lookup took too long and was stopped. Try one building or topic.")
    return server.tool(annotations=READ_ONLY)(run)


def sources(db: Session, *names: str) -> list[Source]:
    out = []
    for r in db.rows("SELECT * FROM data_info WHERE dataset IN (SELECT unnest(?)) ORDER BY dataset",
                     [list(names)]):
        covers = f"{START_DATE} to {r['last_date']}" if r["last_date"] else "current list"
        out.append(Source(dataset=r["title"], dataset_id=r["dataset_id"],
                          url=f"https://data.cityofnewyork.us/d/{r['dataset_id']}",
                          data_date=r["downloaded"], covers=covers))
    return out


def data_day(db: Session) -> date:
    return db.row("SELECT min(downloaded) AS d FROM data_info")["d"]


def load_building(db: Session, bin_: int) -> tuple[Building, list[str]]:
    notes = []
    r = db.row("SELECT * FROM buildings WHERE bin = ?", [bin_])
    if r is None:
        r = db.row("SELECT b.* FROM bin_alias a JOIN buildings b USING (bin) WHERE a.other_bin = ?",
                   [bin_])
        if r is None:
            raise ToolError(f"No building with ID {bin_} in the city's housing list. "
                            "Use find_building to look up the address.")
        notes.append(f"{bin_} is another city ID for building {r['bin']}.")
    if r["record_status"] != "Active":
        notes.append(f"The city lists this building record as {r['record_status']}.")
    r["borough"] = matching.BOROUGHS[r.pop("boro")]
    return Building(**{k: v for k, v in r.items() if k in Building.model_fields}), notes


def number_range(r: dict) -> str | None:
    """The house numbers of a building with more than one, as the city lists them."""
    if not r["lo"] or r["lo"] == r["hi"] or r["hi"] - r["lo"] > matching.MAX_RANGE:
        return None  # one number, or a range too wide to believe
    lo, hi = (str(matching.HouseNumber(r["prefix"], r[k], "")) for k in ("lo", "hi"))
    return f"{lo} to {hi} {r['street_shown']}"


def from_address_row(db: Session, r: dict) -> Building:
    if r["bin"]:
        b, _ = load_building(db, r["bin"])
        b.also_covers = number_range(r)
        return b
    return Building(bin=None, address=f"{r['house']} {r['street_shown']}", zip=r["zip"],
                    bbl=r["bbl"], borough=matching.BOROUGHS[r["boro"]])


def by_year(db: Session, sql: str, params: list, start: date, end: date) -> list[YearCount]:
    found = {r["y"]: r["n"] for r in db.rows(sql, params)}
    return [YearCount(year=y, count=found.get(y, 0)) for y in range(start.year, end.year + 1)]


def complaint_counts(db: Session, bin_: int, topic: str | None, start, end) -> ComplaintCounts:
    where, params = "bin = ? AND received >= ? AND (? IS NULL OR topic = ?)", [bin_, start, topic, topic]
    r = db.row(f"""SELECT count(DISTINCT complaint_id) AS complaints, count(*) AS problems,
        count(*) FILTER (is_open) AS open_problems, max(received) AS most_recent
        FROM complaints WHERE {where}""", params)
    years = by_year(db, f"SELECT year(received) AS y, count(DISTINCT complaint_id) AS n "
                        f"FROM complaints WHERE {where} GROUP BY 1", params, start, end)
    return ComplaintCounts(**r, complaints_by_year=years)


def violation_counts(db: Session, bin_: int, topic: str | None, start, end) -> ViolationCounts:
    where = "bin = ? AND inspected >= ? AND (? IS NULL OR topic::VARCHAR = ?)"
    params = [bin_, start, topic, topic]
    r = db.row(f"""SELECT count(*) AS violations,
        count(*) FILTER (class = 'C') AS class_c_immediately_hazardous,
        count(*) FILTER (class = 'B') AS class_b_hazardous,
        count(*) FILTER (class = 'A') AS class_a_non_hazardous,
        count(*) FILTER (class = 'I') AS class_i_information,
        count(*) FILTER (is_open) AS still_open,
        count(*) FILTER (is_open AND class = 'C') AS still_open_class_c,
        count(*) FILTER (topic = 'paperwork') AS paperwork, max(inspected) AS most_recent
        FROM violations WHERE {where}""", params)
    years = by_year(db, f"SELECT year(inspected) AS y, count(*) AS n FROM violations "
                        f"WHERE {where} GROUP BY 1", params, start, end)
    return ViolationCounts(**r, violations_by_year=years)


def recent_violations(db: Session, bin_: int, topic: str | None, start) -> list[ViolationRow]:
    return [ViolationRow(**r) for r in db.rows(
        """SELECT violation_id, inspected, class::VARCHAR AS hazard_class, is_open,
             status::VARCHAR AS status, apartment, description
           FROM violations LEFT JOIN violation_text USING (text_id)
           WHERE bin = ? AND inspected >= ? AND (? IS NULL OR topic::VARCHAR = ?)
             AND (? IS NOT NULL OR topic <> 'paperwork')
           ORDER BY inspected DESC, violation_id DESC LIMIT ?""",
        [bin_, start, topic, topic, topic, MAX_ROWS])]


def recent_complaints(db: Session, bin_: int, topic: str, start) -> list[ComplaintRow]:
    return [ComplaintRow(**r) for r in db.rows(
        """SELECT complaint_id, received, major || ' / ' || minor AS category,
             problem::VARCHAR AS problem, is_open
           FROM complaints WHERE bin = ? AND received >= ? AND topic = ?
           ORDER BY received DESC, complaint_id DESC, problem LIMIT ?""",
        [bin_, start, topic, MAX_ROWS])]


PESTS = {"mice": ("mice|mouse", "MICE"), "roaches": ("roach", "ROACHES"), "rats": (r"\brats?\b", None)}


def pest_counts(db: Session, bin_: int, start) -> list[PestCount]:
    """The city names the pest in the violation text and in the complaint's problem. Complaints about
    any other pest are only in the total."""
    out = []
    for pest, (words, problem) in PESTS.items():
        v = db.row("""SELECT count(*) AS violations, count(*) FILTER (is_open) AS violations_still_open
            FROM violations LEFT JOIN violation_text USING (text_id) WHERE bin = ? AND inspected >= ?
            AND topic = 'pests' AND regexp_matches(description, ?, 'i')""", [bin_, start, words])
        c = db.row("""SELECT count(DISTINCT complaint_id) AS complaints FROM complaints WHERE bin = ?
            AND received >= ? AND topic = 'pests' AND problem::VARCHAR = ?""", [bin_, start, problem])
        out.append(PestCount(pest=pest, **v, complaints=c["complaints"] if problem else None))
    return out


def bedbug_counts(db: Session, bin_: int, start) -> tuple[BedbugCounts, list[str]]:
    notes = ["Bedbug filings come from the owner, not from an inspection."]
    filings = db.rows("""SELECT filed, period_start, period_end, homes, infested AS infested_homes,
        reinfested AS reinfested_homes FROM bedbugs WHERE bin = ? AND filed >= ?
        ORDER BY filed DESC, period_end DESC""", [bin_, start])
    if any((f["homes"] or 0) > 5000 for f in filings):
        notes.append("Some filings list an impossible number of homes, most likely a typing error by "
                     "the owner. Do not rely on their figures.")
    v = db.row("SELECT count(*) AS n FROM violations WHERE bin = ? AND inspected >= ? "
               "AND topic = 'bedbugs'", [bin_, start])["n"]
    return BedbugCounts(filings=len(filings), bedbug_violations=v,
                        filings_with_infestation=sum((f["infested_homes"] or 0) > 0 for f in filings),
                        recent_filings=[BedbugFiling(**f) for f in filings[:MAX_ROWS]]), notes


def eviction_counts(db: Session, bin_: int, start, end) -> EvictionCounts:
    r = db.row("SELECT count(*) FILTER (residential) AS residential, count(*) FILTER (NOT residential) "
               "AS commercial FROM evictions WHERE bin = ? AND executed >= ?", [bin_, start])
    years = by_year(db, "SELECT year(executed) AS y, count(*) AS n FROM evictions WHERE bin = ? "
                        "AND executed >= ? AND residential GROUP BY 1", [bin_, start], start, end)
    return EvictionCounts(**r, residential_by_year=years)


# --- Tools ------------------------------------------------------------------

@tool
def find_building(
    address: Annotated[str, Field(description="House number and street, as the user typed it",
                                  min_length=1, max_length=200)],
    borough: Annotated[str | None, Field(description="Borough, if known", max_length=40)] = None,
) -> FoundBuilding:
    """Find the building for a street address. Always call this first.

    Returns one certain match, a list of candidates to ask the user about, or none. It never
    guesses: with candidates, show them and let the user choose.
    """
    with store().session() as db:
        found = matching.find(db, address, borough)
        buildings = [from_address_row(db, r) for r in found.rows]
        match = buildings[0] if found.status == "match" else None
        return FoundBuilding(status=found.status, reason=found.reason, notes=found.notes,
                             building=match, candidates=[] if match else buildings,
                             sources=sources(db, "buildings", "pluto"))


@tool
def get_building_history(
    bin: Bin,
    topic: Annotated[Topic | None, Field(description="Leave out for an overview of everything")] = None,
    since: Annotated[date | None, Field(description=f"First day to count, {START_DATE} or later")] = None,
) -> BuildingHistory:
    """City records for one building: complaints, violations, bedbug filings and evictions.

    Without a topic you get counts for everything and the latest violations. With a topic you also
    get up to 20 recent records. Every count names what it counts and the dates it covers.
    """
    with store().session() as db:
        building, notes = load_building(db, bin)
        b = building.bin
        first, end = date.fromisoformat(START_DATE), data_day(db)
        start = since or first
        if start > end:
            raise ToolError(f"'since' is after the data ends ({end}).")
        if start < first:
            notes.append(f"Records before {START_DATE} are not included, so counting starts there.")
            start = first
        out = BuildingHistory(building=building, topic=topic or "overview", period_start=start,
                              period_end=end, rows_limited_to=MAX_ROWS, notes=[], sources=[])
        used = {"buildings"}
        if topic in (None, "heat", "pests"):
            out.complaints = complaint_counts(db, b, topic, start, end)
            used.add("complaints")
        if topic in (None, "heat", "pests", "violations"):
            kind = topic if topic in ("heat", "pests") else None
            out.violations = violation_counts(db, b, kind, start, end)
            out.recent_violations = recent_violations(db, b, kind, start)
            used.add("violations")
            if kind is None and out.violations.paperwork:
                notes.append(f"{out.violations.paperwork} of the violations are paperwork, not "
                             "conditions in the building. They are not in the recent list.")
        if topic in ("heat", "pests"):
            out.recent_complaints = recent_complaints(db, b, topic, start)
        if topic == "pests":
            out.by_pest = pest_counts(db, b, start)
        if topic in (None, "bedbugs"):
            out.bedbugs, more = bedbug_counts(db, b, start)
            notes += more
            used |= {"bedbugs", "violations"}
        if topic in (None, "evictions"):
            out.evictions = eviction_counts(db, b, start, end)
            notes.append(EVICTION_GAP)
            used.add("evictions")
        if topic:
            others = ", ".join(t for t in get_args(Topic) if t != topic)
            notes.append(f"Only '{topic}' was looked up. The city also has records on {others}: look a topic up "
                         "before saying anything about it, including that it is not available.")
        if topic in (None, "violations"):
            notes.append("For exact counts of mice, roaches or rats, use the topic 'pests'.")
        for shown, total, what in (
                (out.recent_violations, out.violations and out.violations.violations, "violations"),
                (out.recent_complaints, out.complaints and out.complaints.problems, "problems in complaints")):
            if len(shown) == MAX_ROWS < (total or 0):
                notes.append(f"The recent list shows only the latest {MAX_ROWS} of {total} {what}. Do not count "
                             "from it. If no exact count is given, say it is not available here.")
        if end.month < 12 or end.day < 31:
            notes.append(f"{end.year} is not a full year: data ends {end}.")
        if start.month > 1 or start.day > 1:
            notes.append(f"{start.year} is not a full year: counting starts {start}.")
        notes.append(NO_PROOF)
        out.notes, out.sources = notes, sources(db, *used)
        return out


COMPARE = {
    "heat": ["heat_complaints", "heat_violations"],
    "pests": ["pest_complaints", "pest_violations"],
    "violations": ["violations", "paperwork_violations", "class_c", "class_b", "class_a",
                   "class_i", "open_violations", "open_class_c"],
    "bedbugs": ["bedbug_filings", "bedbug_filings_with_infestation"],
    "evictions": ["residential_evictions"],
    "overview": ["complaints", "heat_complaints", "pest_complaints", "violations",
                 "paperwork_violations", "class_c", "open_class_c",
                 "bedbug_filings_with_infestation", "residential_evictions"],
}
COMPARE_SOURCES = {"heat": ("complaints", "violations"), "pests": ("complaints", "violations"),
                   "violations": ("violations",), "bedbugs": ("bedbugs",), "evictions": ("evictions",),
                   "overview": ("complaints", "violations", "bedbugs", "evictions")}


@tool
def compare_buildings(
    bins: Annotated[list[Bin], Field(description="2 to 5 building IDs from find_building",
                                     min_length=2, max_length=MAX_COMPARE)],
    topic: Annotated[Topic | None, Field(description="Leave out to compare everything")] = None,
) -> Comparison:
    """Compare 2 to 5 buildings side by side, with counts and rates per 100 homes since 2022."""
    kind = topic or "overview"
    with store().session() as db:
        notes, out = [], []
        for b in bins:
            building, more = load_building(db, b)
            notes += more
            if building.bin in [x.building.bin for x in out]:
                raise ToolError("The same building is listed twice. Give different building IDs.")
            r = db.row("SELECT * FROM building_summary WHERE bin = ?", [building.bin])
            counts = {k: r[k] for k in COMPARE[kind]}
            rates = {k: round(100 * n / building.homes, 1) for k, n in counts.items()
                     if not k.startswith("bedbug")} if building.homes else None
            if not building.homes:
                notes.append(f"The number of homes at {building.address} is unknown, so it has no "
                             "rates. Do not compare its raw counts with the others.")
            out.append(ComparedBuilding(building=building, counts=counts, per_100_homes=rates))
        notes.append(RATE_NOTE)
        if kind in ("evictions", "overview"):
            notes.append(EVICTION_GAP)
        notes.append(NO_PROOF)
        return Comparison(topic=kind, period_start=date.fromisoformat(START_DATE),
                          period_end=data_day(db), buildings=out, notes=notes,
                          sources=sources(db, "buildings", *COMPARE_SOURCES[kind]))


@tool
def get_data_info() -> DataInfo:
    """What data is available, how fresh it is, what the terms mean and what it cannot show."""
    with store().session() as db:
        extra = {r["title"]: r for r in db.rows("SELECT * FROM data_info")}
        info = [DatasetInfo(**s.model_dump(), rows=extra[s.dataset]["rows_kept"],
                            first_record=extra[s.dataset]["first_date"],
                            last_record=extra[s.dataset]["last_date"],
                            rows_without_building_id=extra[s.dataset]["rows_without_building_id"],
                            duplicates_left_out=extra[s.dataset]["duplicates_left_out"])
                for s in sources(db, *[r["dataset"] for r in extra.values()])]
        return DataInfo(datasets=info, definitions=DEFINITIONS, limits=[
            NO_PROOF, EVICTION_GAP, RATE_NOTE,
            f"Records start on {START_DATE}.",
            "The building list covers homes the housing department oversees. Many one and two family "
            "homes and non-residential buildings are missing.",
            "Records describe the building's past. They cannot show its condition today."])


def main() -> None:
    store()  # fail at start-up, not on the first question
    server.run("stdio")


if __name__ == "__main__":
    main()
