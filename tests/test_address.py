import pytest

from nyc_checker.address import normalize_street, parse_address, parse_house_number


@pytest.mark.parametrize("raw, expected", [
    ("E 7 ST", "EAST 7 STREET"),
    ("W. 107th St.", "WEST 107 STREET"),
    ("St. John's Pl", "SAINT JOHNS PLACE"),
    ("ST MARKS AVE", "SAINT MARKS AVENUE"),
    ("Avenue S", "AVENUE S"),
    ("Park Ave S", "PARK AVENUE SOUTH"),
    ("Ninth Avenue", "9 AVENUE"),
    ("162 ND STREET", "162 STREET"),
    ("Ave of the Americas", "6 AVENUE"),
    ("Mc Kibbin St", "MCKIBBIN STREET"),
    ("Ft Washington Ave", "FORT WASHINGTON AVENUE"),
])
def test_street_names(raw, expected):
    assert normalize_street(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("37-12", (37, 12, "")), ("0045", (0, 45, "")), ("22 1/2", (0, 22, "1/2")),
    ("112-34R", (112, 34, "REAR")), ("19A", (0, 19, "A")),
])
def test_house_numbers(raw, expected):
    h = parse_house_number(raw)
    assert (h.prefix, h.number, h.suffix) == expected


@pytest.mark.parametrize("raw", ["0", "000000", "", None, "FRONT", "22 FRONT"])
def test_unusable_house_numbers(raw):
    assert parse_house_number(raw) is None


@pytest.mark.parametrize("typed, boro, street", [
    ("123 New York Avenue, Brooklyn, New York, NY 11216", 3, "NEW YORK AVENUE"),
    ("2420 Bronx Park E, Bronx", 2, "BRONX PARK EAST"),
    ("50 Manhattan Ave, Brooklyn", 3, "MANHATTAN AVENUE"),
    ("36-12 28th Ave, Astoria, NY", 4, "28 AVENUE"),
    ("100 Broadway", None, "BROADWAY"),
])
def test_borough_is_taken_from_the_end_only(typed, boro, street):
    p = parse_address(typed)
    assert (p.boro, p.street) == (boro, street)


def test_apartment_is_ignored_and_said_so():
    p = parse_address("15 W 107th St Apt 3B, Manhattan")
    assert p.street == "WEST 107 STREET" and any("Apartment" in n for n in p.notes)


def test_borough_and_zip_conflict_is_noticed():
    assert parse_address("385 W 12 St, Brooklyn, NY 10014").boro_conflict
