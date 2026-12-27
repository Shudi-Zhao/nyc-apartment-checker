"""What we download: dataset ids, columns and how each is split into chunks."""

from dataclasses import dataclass
from datetime import date

from ..config import START_DATE


@dataclass(frozen=True)
class Source:
    name: str
    dataset_id: str
    title: str
    columns: tuple[str, ...]
    date_column: str | None = None  # split by month (or year) on this column
    split_column: str | None = None  # or split by the values of this column
    split_values: tuple[str, ...] = ()
    split_by: str = "month"


SOURCES = {
    s.name: s
    for s in [
        Source(
            "violations", "wvxf-dwi5", "Housing Maintenance Code Violations",
            ("violationid", "buildingid", "bin", "bbl", "housenumber", "lowhousenumber",
             "highhousenumber", "streetname", "boro", "zip", "apartment", "class",
             "inspectiondate", "novdescription", "currentstatus", "currentstatusdate",
             "violationstatus", "rentimpairing"),
            date_column="inspectiondate",
        ),
        Source(
            "complaints", "ygpa-z7cr", "Housing Maintenance Code Complaints and Problems",
            ("problem_id", "complaint_id", "building_id", "bin", "bbl", "received_date",
             "type", "major_category", "minor_category", "problem_code",
             "complaint_status", "problem_status", "problem_duplicate_flag"),
            date_column="received_date",
        ),
        Source(
            "bedbugs", "wz6d-d3jb", "Bedbug Reporting",
            ("building_id", "bin", "bbl", "of_dwelling_units", "infested_dwelling_unit_count",
             "eradicated_unit_count", "re_infested_dwelling_unit", "filing_date",
             "filing_period_start_date", "filling_period_end_date"),
            date_column="filing_date",
        ),
        Source(
            "evictions", "6z8x-wfk4", "Evictions",
            ("docket_number", "eviction_address", "executed_date",
             "residential_commercial_ind", "borough", "bin", "bbl"),
            date_column="executed_date", split_by="year",
        ),
        Source(
            "buildings", "kj4p-ruqc", "Buildings Subject to HPD Jurisdiction",
            ("buildingid", "boroid", "boro", "housenumber", "lowhousenumber",
             "highhousenumber", "streetname", "zip", "block", "lot", "bin", "legalstories",
             "legalclassa", "legalclassb", "recordstatus"),
            split_column="boroid", split_values=("1", "2", "3", "4", "5"),
        ),
        Source(
            "pluto", "64uk-42ks", "Primary Land Use Tax Lot Output (PLUTO)",
            ("bbl", "address", "borough", "zipcode", "unitsres", "unitstotal", "yearbuilt",
             "numfloors", "bldgclass"),
            split_column="borough", split_values=("MN", "BX", "BK", "QN", "SI"),
        ),
    ]
}


def total_filter(source: Source) -> str:
    """The filter for the whole dataset, used to check the chunks add up."""
    return f"{source.date_column} >= '{START_DATE}'" if source.date_column else "1=1"


def chunks(source: Source, today: date) -> list[tuple[str, str]]:
    """(chunk name, API filter) pairs that together cover total_filter exactly."""
    if source.split_column:
        return [(v, f"{source.split_column} = '{v}'") for v in source.split_values]
    start = date.fromisoformat(START_DATE)
    out = []
    while start <= today:
        if source.split_by == "year":
            end, label = date(start.year + 1, 1, 1), f"{start:%Y}"
        else:
            end = date(start.year + start.month // 12, start.month % 12 + 1, 1)
            label = f"{start:%Y-%m}"
        where = f"{source.date_column} >= '{start}'"
        if end <= today:  # last chunk stays open-ended to catch future-dated rows
            where += f" AND {source.date_column} < '{end}'"
        out.append((label, where))
        start = end
    return out
