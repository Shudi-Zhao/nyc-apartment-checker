"""Address matching: turn what a renter types into one building, or say we can't.

Rule: never guess silently. `match` is returned only when the typed number and
street point to exactly one building in the city's list. Anything that needed a
guess (spelling, missing direction, missing borough, doubtful range) comes back
as `candidates` for the user to choose from.
"""

import re
from dataclasses import dataclass, field

BOROUGHS = {1: "MANHATTAN", 2: "BRONX", 3: "BROOKLYN", 4: "QUEENS", 5: "STATEN ISLAND"}

_BORO_WORDS = {
    "MANHATTAN": 1, "MN": 1, "THE BRONX": 2, "BRONX": 2, "BX": 2,
    "BROOKLYN": 3, "BKLYN": 3, "BK": 3, "BKN": 3, "KINGS COUNTY": 3,
    "QUEENS": 4, "QNS": 4, "QN": 4, "STATEN ISLAND": 5, "SI": 5, "STATEN IS": 5,
    # Postal and neighborhood names that belong to one borough
    "ASTORIA": 4, "LONG ISLAND CITY": 4, "LIC": 4, "FLUSHING": 4, "JAMAICA": 4,
    "FOREST HILLS": 4, "ELMHURST": 4, "JACKSON HEIGHTS": 4, "CORONA": 4,
    "REGO PARK": 4, "SUNNYSIDE": 4, "WOODSIDE": 4, "FAR ROCKAWAY": 4, "BAYSIDE": 4,
    "KEW GARDENS": 4, "RIDGEWOOD": 4, "RICHMOND HILL": 4, "OZONE PARK": 4,
    "HARLEM": 1, "WASHINGTON HEIGHTS": 1, "INWOOD": 1, "WILLIAMSBURG": 3,
    "BUSHWICK": 3, "CROWN HEIGHTS": 3, "FLATBUSH": 3, "BAY RIDGE": 3,
    "BEDFORD STUYVESANT": 3, "BED STUY": 3, "PARK SLOPE": 3, "GREENPOINT": 3,
}

_ORDINAL_WORDS = {
    w: str(i) for i, w in enumerate(
        "FIRST SECOND THIRD FOURTH FIFTH SIXTH SEVENTH EIGHTH NINTH TENTH ELEVENTH "
        "TWELFTH THIRTEENTH FOURTEENTH FIFTEENTH SIXTEENTH SEVENTEENTH EIGHTEENTH "
        "NINETEENTH TWENTIETH".split(), 1)
}

_ABBREV = {
    "AVE": "AVENUE", "AV": "AVENUE", "AVEN": "AVENUE", "AVENU": "AVENUE",
    "STR": "STREET", "RD": "ROAD", "BLVD": "BOULEVARD", "BL": "BOULEVARD",
    "BVLD": "BOULEVARD", "BOULEV": "BOULEVARD", "PL": "PLACE", "DR": "DRIVE",
    "CT": "COURT", "LN": "LANE", "PKWY": "PARKWAY", "PKY": "PARKWAY", "PWY": "PARKWAY",
    "TER": "TERRACE", "TERR": "TERRACE", "HWY": "HIGHWAY", "EXPY": "EXPRESSWAY",
    "EXPWY": "EXPRESSWAY", "EXPWAY": "EXPRESSWAY", "SQ": "SQUARE", "PLZ": "PLAZA",
    "CRES": "CRESCENT", "CIR": "CIRCLE", "TPKE": "TURNPIKE", "BWAY": "BROADWAY",
    "BDWY": "BROADWAY", "CONC": "CONCOURSE", "HTS": "HEIGHTS", "EXT": "EXTENSION",
    "JUNIOR": "JR",
}
_DIRECTIONS = {"N": "NORTH", "S": "SOUTH", "E": "EAST", "W": "WEST"}
_TYPES = set(_ABBREV.values()) | {"STREET", "LOOP", "WALK", "WAY", "PARK", "ALLEY", "MEWS"}


def normalize_street(raw: str) -> str:
    """One spelling per street. Used on the city's names and on the user's text."""
    s = raw.upper().replace("'", "").replace("’", "").replace("(REAR)", " ")
    s = re.sub(r"[^A-Z0-9]+", " ", s)
    s = re.sub(r"\bMC ([A-Z]{3,})", r"MC\1", s)  # "MC KIBBIN" and "McKibbin"
    s = re.sub(r"\b(\d+) (ST|ND|RD|TH)(?= [A-Z])", r"\1", s)  # "162 ND STREET"
    s = re.sub(r"\b0*(\d+)(ST|ND|RD|TH)\b", r"\1", s)  # "162ND STREET"
    t = [_ORDINAL_WORDS.get(w, w) for w in s.split()]
    out: list[str] = []
    for i, w in enumerate(t):
        last = i == len(t) - 1
        if w == "ST":
            # "ST MARKS AVE" is Saint, "E 7 ST" and "MAIN ST S" are Street
            rest = t[i + 1:]
            is_type = i > 0 and (not rest or all(r in _DIRECTIONS or r in _DIRECTIONS.values()
                                                 for r in rest))
            w = "STREET" if is_type else "SAINT"
        elif w == "FT" and i == 0:
            w = "FORT"
        elif w == "FR" and i == 0 and not last:
            w = "FATHER"
        elif w == "MT" and i == 0:
            w = "MOUNT"
        elif w == "DR" and i == 0 and not last:
            w = "DR"  # Doctor
        elif w in _DIRECTIONS:
            # "AVENUE S" is a letter, "PARK AVENUE S" and "E 7 STREET" are directions
            letter_avenue = i == 1 and out[0] == "AVENUE"
            if not letter_avenue and (i == 0 or last) and len(t) > 1:
                w = _DIRECTIONS[w]
        else:
            w = _ABBREV.get(w, w)
        out.append(w)
    if out[:1] == ["THE"] and len(out) > 1:
        out = out[1:]
    return _same_street(" ".join(out))


def _same_street(s: str) -> str:
    """Streets that have two official names."""
    if re.fullmatch(r"AVENUE OF (THE )?AMERICAS", s):
        return "6 AVENUE"
    if re.fullmatch(r"(ADAM (C |CLAYTON ?)?|A C )POWELL (JR )?BOULEVARD", s):
        return "ADAM C POWELL BOULEVARD"
    if re.fullmatch(r"(DR )?(MARTIN L|M L|MLK|MARTIN LUTHER) ?(KING)? ?(JR )?BOULEVARD", s):
        return "MARTIN L KING BOULEVARD"
    if s == "GRAND BOULEVARD AND CONCOURSE":
        return "GRAND CONCOURSE"
    return s


def street_names(street: str, boro: int | None) -> list[str]:
    """The street plus any other official name it has in that borough."""
    names = [street]
    if boro in (1, None):
        for group in (("LENOX AVENUE", "MALCOLM X BOULEVARD"),
                      ("7 AVENUE", "ADAM C POWELL BOULEVARD"),
                      ("8 AVENUE", "FREDERICK DOUGLASS BOULEVARD")):
            if street in group and boro == 1:
                names += [g for g in group if g != street]
    return names


@dataclass(frozen=True)
class HouseNumber:
    prefix: int  # 37 in Queens-style 37-12, otherwise 0
    number: int
    suffix: str  # "A", "1/2", "REAR", or ""

    def __str__(self) -> str:
        n = f"{self.prefix}-{self.number:02d}" if self.prefix else str(self.number)
        return n + (self.suffix if len(self.suffix) == 1 else f" {self.suffix}" if self.suffix else "")


def parse_house_number(raw: str | None) -> HouseNumber | None:
    s = (raw or "").upper().strip()
    m = re.fullmatch(r"0*(\d+)(?:\s*-\s*(\d+))?\s*-?\s*(1/2|REAR|R|[A-Z]|GARAGE)?", s)
    if not m:
        return None
    prefix, number = (int(m[1]), int(m[2])) if m[2] else (0, int(m[1]))
    if number == 0 and prefix == 0 or max(prefix, number) > 99999:
        return None
    suffix = m[3] or ""
    return HouseNumber(prefix, number, "REAR" if suffix == "R" else suffix)


# --- What the user typed ----------------------------------------------------

@dataclass
class ParsedAddress:
    house: HouseNumber | None
    street: str
    boro: int | None
    zip: str | None = None
    range_end: int | None = None  # "579-585 West 204 Street"
    alternatives: list[tuple[HouseNumber, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    boro_conflict: bool = False


def parse_borough(text: str | None) -> int | None:
    if not text:
        return None
    t = re.sub(r"[^A-Z0-9]+", " ", text.upper()).strip()
    if t in {"NEW YORK", "NYC", "NY"}:
        return 1
    if t in {"1", "2", "3", "4", "5"}:
        return int(t)
    return _BORO_WORDS.get(t)


def zip_borough(z: str) -> int | None:
    p = int(z[:3])
    if z == "11004" or z == "11005":
        return 4
    return {100: 1, 101: 1, 102: 1, 103: 5, 104: 2, 112: 3, 110: 4, 111: 4,
            113: 4, 114: 4, 116: 4}.get(p)


_APT = re.compile(
    r"[\s,]+(?:(?:UNIT/)?(?:APT|APARTMENT|UNIT|SUITE|STE|RM|ROOM|PH|PENTHOUSE)\b\.?\s*(?:NO\.?|#)?\s*[A-Z0-9-]*"
    r"|#\s*[A-Z0-9-]+"
    r"|(?:\d+(?:ST|ND|RD|TH)|FIRST|SECOND|THIRD|GROUND|TOP)\s+(?:FLOOR|FLR|FL)\b"
    r"|(?:FLOOR|FL|FLR)\s*\d+|BASEMENT)(?=[\s,]|$)")


def parse_address(address: str, borough: str | None = None) -> ParsedAddress:
    text = re.sub(r"\s+", " ", address.upper().replace("’", "'").replace("–", "-")).strip(" ,.")
    notes: list[str] = []
    boro_arg = parse_borough(borough)
    if borough and boro_arg is None:
        notes.append(f"Borough '{borough}' was not recognized and was ignored.")

    m = re.search(r"\s+A\s?/?\s?K\s?/?\s?A\.?\W", text)
    if m:
        text = text[:m.start()]
        notes.append("Only the first address was used; the 'also known as' part was ignored.")

    stripped = _APT.sub(" ", text)
    if stripped != text:
        notes.append("Apartment or floor was ignored: records are matched by building.")
        text = re.sub(r"\s+", " ", stripped).strip(" ,.")

    zip_code = None
    m = re.search(r"[\s,]+(1[01]\d{3})(?:-\d{4})?$", text)
    if m:
        zip_code, text = m[1], text[:m.start()].strip(" ,.")
    text = re.sub(r"[\s,]+(USA|UNITED STATES)$", "", text).strip(" ,.")

    # Take borough, state and city off the end. "NEW YORK, NY" is only a hint,
    # because people write it for all five boroughs.
    boro_text = None
    said_new_york = False
    for _ in range(3):  # "Brooklyn, New York, NY"
        text = re.sub(r"(?<=[\s,])N\.?Y\.?C?\.?$", "", text).strip(" ,.")
        shorter = re.sub(r"[\s,]+NEW YORK( CITY)?$", "", text).strip(" ,.")
        said_new_york |= shorter != text
        text = shorter
        for name in sorted(_BORO_WORDS, key=len, reverse=True):
            m = re.search(rf"[\s,]+{name.replace(' ', r'[ -]+')}$", text)
            if m and boro_text is None:
                boro_text, text = _BORO_WORDS[name], text[:m.start()].strip(" ,.")
                break
    if said_new_york and not (boro_text or boro_arg or zip_code):
        notes.append("'New York' was not taken as a borough; name one to narrow the search.")
    if "," in text:
        text, extra = (p.strip() for p in text.split(",", 1))
        notes.append(f"Ignored this part of the address: '{extra.title()}'.")

    boro = boro_arg or boro_text or (zip_borough(zip_code) if zip_code else None)
    given = {b for b in (boro_arg, boro_text, zip_borough(zip_code) if zip_code else None) if b}
    conflict = len(given) > 1
    if conflict:
        notes.append("The borough and ZIP code given do not agree with each other.")

    m = re.match(r"(\d+(?:\s*-\s*\d+)?(?:\s+1/2|\s*-?[A-Z](?=\s)|\s+REAR)?)\s+(.+)$", text)
    # "123 E 7 ST": the E is a direction, not a house-number suffix
    if m and re.fullmatch(r"\d+(?:\s*-\s*\d+)?\s+[A-Z]", m[1]):
        head, letter = m[1].rsplit(" ", 1)
        house_raw, street_raw = head, f"{letter} {m[2]}"
    elif m:
        house_raw, street_raw = m[1], m[2]
    else:
        return ParsedAddress(None, normalize_street(text), boro, zip_code, notes=notes,
                             boro_conflict=conflict)

    house = parse_house_number(house_raw)
    street = normalize_street(street_raw)
    parsed = ParsedAddress(house, street, boro, zip_code, notes=notes, boro_conflict=conflict)
    if house is None:
        return parsed
    # "579-585 W 204 ST" is a range everywhere except Queens
    if house.prefix and boro != 4 and house.number > house.prefix:
        parsed.range_end = house.number
        parsed.alternatives.append((HouseNumber(0, house.prefix, house.suffix), street))
    if boro in (4, None) and not house.prefix:
        if house.number >= 100:  # "3712 80 ST" for 37-12
            parsed.alternatives.append(
                (HouseNumber(house.number // 100, house.number % 100, house.suffix), street))
        m = re.match(r"(\d{2}) (\S+ .+)$", street)  # "37 12 80 ST"
        if m:
            parsed.alternatives.append((HouseNumber(house.number, int(m[1]), ""), m[2]))
    return parsed


# --- Looking it up ----------------------------------------------------------

# A real building rarely spans more numbers than this. The city list has ranges
# such as 0 to 828, which would swallow a whole street.
MAX_RANGE = 60
FUZZY_MIN = 0.88
MAX_CANDIDATES = 8

_LOOKUP = """
SELECT boro, street, street_shown, house, prefix, lo, hi, main, suffix, bin, bbl,
       zip, source, main = ? OR lo = ? OR hi = ? AS exact
FROM addresses
WHERE street IN (SELECT unnest(?)) AND prefix = ? AND lo <= ? AND hi >= ?
  AND (? IS NULL OR boro = ?)
"""


def _lookup(con, house: HouseNumber, streets: list[str], boro: int | None) -> list[dict]:
    n = house.number
    cur = con.execute(_LOOKUP, [n, n, n, streets, house.prefix, n, n, boro, boro])
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    return [r for r in rows if r["exact"] or _right_side(r, n)]


def _right_side(r: dict, n: int) -> bool:
    """Odd and even numbers are on opposite sides of the street, unless a range covers both."""
    return r["lo"] % 2 != r["hi"] % 2 or (n - r["lo"]) % 2 == 0


def _key(r: dict):
    return ("bin", r["bin"]) if r["bin"] else ("lot", r["bbl"], r["house"])


def _dedupe(rows: list[dict]) -> list[dict]:
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: (r["source"] != "hpd", not r["exact"])):
        if _key(r) not in seen:
            seen.add(_key(r))
            out.append(r)
    return out


@dataclass
class Result:
    status: str  # match | candidates | none
    rows: list[dict]
    reason: str
    notes: list[str]


def find(con, address: str, borough: str | None = None) -> Result:
    p = parse_address(address, borough)
    notes = p.notes
    if p.house is None:
        return Result("none", [], "No house number was found. Give a number and a street.", notes)
    if not p.street:
        return Result("none", [], "No street name was found.", notes)

    readings = [(p.house, p.street), *p.alternatives]
    hits: list[dict] = []
    for i, (house, street) in enumerate(readings):
        for r in _lookup(con, house, street_names(street, p.boro), p.boro):
            # The hyphen-less reading only makes sense in Queens
            if i and house.prefix and r["boro"] != 4:
                continue
            if p.range_end and i and not (r["hi"] >= p.range_end or r["main"] == house.number):
                continue
            hits.append(r | {"typed_suffix": house.suffix, "reading": i})

    city = [r for r in hits if r["source"] == "hpd"]
    lots = [r for r in hits if r["source"] == "pluto"]
    right_suffix = [r for r in city if r["suffix"] == r["typed_suffix"]]
    exact = _dedupe([r for r in right_suffix if r["exact"]])
    narrow = _dedupe([r for r in right_suffix if not r["exact"] and r["hi"] - r["lo"] <= MAX_RANGE])
    if any(r["main"] == p.house.number for r in exact):
        # A range covering both sides of the street does not outweigh an exact number
        narrow = [r for r in narrow if r["lo"] % 2 == r["hi"] % 2]
    exact_keys = {_key(r) for r in exact}
    found = exact + [r for r in narrow if _key(r) not in exact_keys]

    if len(found) == 1:
        r = found[0]
        problem = None
        # The tax map may put this same address on a different lot or borough.
        other = [x for x in lots if x["suffix"] == r["typed_suffix"]
                 and (x["boro"] != r["boro"] or x["zip"] and r["zip"] and x["zip"] != r["zip"])
                 and x["bbl"] != r["bbl"]]
        if other:
            problem = "The same street address exists in more than one place."
            found += _dedupe(other)
        elif not r["exact"] and any(x["bbl"] != r["bbl"] for x in lots):
            problem = "The city's building list and tax map disagree about this address."
            found += _dedupe([x for x in lots if x["bbl"] != r["bbl"]])
        elif p.zip and r["zip"] and p.zip != r["zip"]:
            problem = f"The building found is in ZIP {r['zip']}, not {p.zip}."
        elif p.boro_conflict:
            problem = "The borough and ZIP code given do not agree."
        elif not r["bin"]:
            problem = ("The address is in the city's building list, but without a usable building "
                       "ID, so its records cannot be looked up safely.")
        if problem is None:
            if r["reading"] and r["prefix"]:
                notes.append(f"Read the house number as {r['prefix']}-{r['main']:02d}."
                             if r["exact"] and r["main"] else "Read as a hyphenated Queens number.")
            if not r["exact"]:
                notes.append(f"This number is inside the building's address range "
                             f"({r['lo']} to {r['hi']}).")
            return Result("match", [r], "One building has this address.", notes)
        return Result("candidates", found[:MAX_CANDIDATES], problem, notes)
    if len(found) > 1:
        return Result("candidates", found[:MAX_CANDIDATES],
                      "More than one building fits this address.", notes)

    # Nothing certain. Offer possibilities, always as candidates.
    maybe = _dedupe([r for r in city])
    if maybe:
        return Result("candidates", maybe[:MAX_CANDIDATES],
                      "No exact match. These are close: the letter after the number differs, or "
                      "the city lists an unusually wide address range.", notes)
    if lots:
        rows = _on_same_lot(con, lots) or _dedupe(lots)
        return Result("candidates", rows[:MAX_CANDIDATES],
                      "This address is on the city's tax map but not in the housing department's "
                      "building list. It may be a one or two family home, a non-residential "
                      "building, or another entrance of a building listed here.", notes)
    close = _similar_streets(con, readings, p.boro)
    if close:
        return Result("candidates", close, "No exact match. These street names are similar.", notes)
    return Result("none", [], "No building with this address was found in the city's list. "
                  "Corner buildings are often listed under their other street.", notes)


def _on_same_lot(con, lots: list[dict]) -> list[dict]:
    cur = con.execute(
        "SELECT boro, street, street_shown, house, prefix, lo, hi, main, suffix, bin, bbl, zip, "
        "source, FALSE AS exact FROM addresses WHERE source = 'hpd' AND bin IS NOT NULL "
        "AND bbl IN (SELECT unnest(?)) ORDER BY bin LIMIT 20", [[r["bbl"] for r in lots]])
    cols = [d[0] for d in cur.description]
    return _dedupe([dict(zip(cols, r)) for r in cur.fetchall()])


def _similar_streets(con, readings, boro: int | None) -> list[dict]:
    """Same house number on a street spelled nearly the same, or missing a word."""
    rows: list[dict] = []
    for house, street in readings:
        words = [w for w in street.split() if w not in _TYPES and w not in _DIRECTIONS.values()]
        if not words:
            continue
        cur = con.execute(
            """
            WITH near AS (
              SELECT *, jaro_winkler_similarity(street, ?) AS sim,
                     list_has_all(string_split(street, ' '), ?) AS has_words
              FROM addresses
              WHERE source = 'hpd' AND prefix = ? AND lo <= ? AND hi >= ? AND hi - lo <= ?
                AND suffix = ? AND (? IS NULL OR boro = ?) AND bin IS NOT NULL)
            SELECT boro, street, street_shown, house, prefix, lo, hi, main, suffix, bin, bbl, zip,
                   source, FALSE AS exact, sim, has_words
            FROM near WHERE has_words OR sim >= ?
            ORDER BY has_words DESC, sim DESC LIMIT 30
            """,
            [street, words, house.prefix, house.number, house.number, MAX_RANGE, house.suffix,
             boro, boro, FUZZY_MIN])
        cols = [d[0] for d in cur.description]
        digits = re.findall(r"\d+", street)
        for r in (dict(zip(cols, x)) for x in cur.fetchall()):
            # 72 STREET is not a typo of 73 STREET
            if re.findall(r"\d+", r["street"]) == digits and _right_side(r, house.number):
                rows.append(r)
    rows.sort(key=lambda r: (-r["sim"]))
    return _dedupe(rows)[:MAX_CANDIDATES]
