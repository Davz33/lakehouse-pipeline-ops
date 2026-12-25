#!/usr/bin/env python3
"""Build the demo and bench fixtures from US BTS on-time performance data.

One flight arriving at a hub becomes one shipment row. The download is a
single month (about 27 MB zipped). See fixtures/SOURCES.md for the mapping.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import shutil
import sys
import urllib.request
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
BENCH_FIXTURES = FIXTURES / "bench" / "data" / "fixtures"
CACHE = ROOT / ".cache"

ZIP_NAME = (
    "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2026_9.zip"
)
URL = f"https://transtats.bts.gov/PREZIP/{ZIP_NAME}"
ZIP_SHA256 = "df860a15cf6fa004db86f9449bd17650492b10f0e3854a55acfcb517186f87b0"

COLUMNS = ("shipment_id", "hub", "status", "delay_hours", "event_date")
HUBS = {
    "ATL": ("Atlanta", "South"),
    "CLT": ("Charlotte", "South"),
    "DEN": ("Denver", "West"),
    "DFW": ("Dallas", "South"),
    "LAX": ("Los Angeles", "West"),
    "ORD": ("Chicago", "Midwest"),
}
DEMO_DATES = ("2026-09-18", "2026-09-19", "2026-09-20")
DEMO_PER_PARTITION = 60

Row = dict[str, str]


def download(target: Path) -> Path:
    if not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        print(f"downloading {URL}")
        partial = target.with_suffix(".part")
        with urllib.request.urlopen(URL, timeout=600) as response:
            with partial.open("wb") as handle:
                shutil.copyfileobj(response, handle)
        partial.replace(target)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    if digest != ZIP_SHA256:
        print(
            f"warning: {target.name} sha256 is {digest}. BTS may have revised "
            "the month, so the golden counts in tests/ can differ.",
            file=sys.stderr,
        )
    return target


def map_flight(flight: dict[str, str]) -> Row | None:
    """Return a shipment row, or None for flights outside the hubs."""
    hub = flight["Dest"]
    if hub not in HUBS or float(flight["Cancelled"] or 0):
        return None
    if float(flight["Diverted"] or 0):
        status, delay_hours = "in_transit", 0
    elif float(flight["ArrDel15"] or 0):
        minutes = int(float(flight["ArrDelayMinutes"]))
        status, delay_hours = "delayed", -(-minutes // 60)
    else:
        status, delay_hours = "delivered", 0
    day = flight["FlightDate"]
    shipment_id = (
        f"{flight['Reporting_Airline']}{flight['Flight_Number_Reporting_Airline']}"
        f"-{flight['Origin']}{hub}-{day[5:7]}{day[8:10]}"
    )
    return {
        "shipment_id": shipment_id,
        "hub": hub,
        "status": status,
        "delay_hours": str(delay_hours),
        "event_date": day,
    }


def read_shipments(archive: Path) -> list[Row]:
    rows: dict[str, Row] = {}
    with zipfile.ZipFile(archive) as bundle:
        name = next(n for n in bundle.namelist() if n.endswith(".csv"))
        with bundle.open(name) as raw:
            text = io.TextIOWrapper(raw, encoding="latin-1", newline="")
            for flight in csv.DictReader(text):
                row = map_flight(flight)
                if row is not None:
                    rows.setdefault(row["shipment_id"], row)
    return sorted(
        rows.values(),
        key=lambda r: (r["event_date"], r["hub"], r["shipment_id"]),
    )


def by_partition(rows: list[Row]) -> dict[tuple[str, str], list[Row]]:
    groups: dict[tuple[str, str], list[Row]] = defaultdict(list)
    for row in rows:
        groups[(row["event_date"], row["hub"])].append(row)
    return groups


def spread(rows: list[Row], size: int) -> list[Row]:
    """Evenly spaced pick, so the delay share stays close to the source."""
    if len(rows) <= size:
        return list(rows)
    return [rows[i * len(rows) // size] for i in range(size)]


def write_rows(path: Path, rows: list[Row]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_contract(path: Path, counts: dict[tuple[str, str], int]) -> None:
    lines = ["event_date,hub,expected_rows"]
    lines += [f"{day},{hub},{counts[(day, hub)]}" for day, hub in sorted(counts)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_reference_files(folder: Path, as_of: str) -> None:
    lines = ["hub,city,region"]
    lines += [f"{hub},{city},{region}" for hub, (city, region) in HUBS.items()]
    (folder / "hubs.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    clock = {"as_of": as_of, "stale_after_hours": 48}
    (folder / "clock.json").write_text(
        json.dumps(clock, indent=2) + "\n", encoding="utf-8"
    )


def hold_back(rows: list[Row], day: str) -> tuple[list[Row], list[Row]]:
    """Move the first row of two hubs on one day into the late file."""
    late: list[Row] = []
    for hub in ("ATL", "ORD"):
        late.append(
            next(r for r in rows if r["event_date"] == day and r["hub"] == hub)
        )
    return [r for r in rows if r not in late], late


def defect_rows() -> list[Row]:
    """Hand-made bad rows so the quarantine path has something to do."""
    day = DEMO_DATES[-1]
    values = (
        ("BAD-HUB-BLANK", "", "in_transit", "0", day),
        ("BAD-DELAY", "ATL", "delayed", "xx", day),
        ("BAD-HUB-UNKNOWN", "XXX", "in_transit", "0", day),
        ("", "DEN", "in_transit", "0", day),
        ("BAD-DATE", "ORD", "in_transit", "0", "not-a-date"),
    )
    return [dict(zip(COLUMNS, item)) for item in values]


def write_demo(rows: list[Row], folder: Path) -> None:
    groups = by_partition([r for r in rows if r["event_date"] in DEMO_DATES])
    sample: list[Row] = []
    for key in sorted(groups):
        sample += spread(groups[key], DEMO_PER_PARTITION)
    counts = {key: len(found) for key, found in by_partition(sample).items()}

    current, late = hold_back(sample, DEMO_DATES[0])
    write_rows(folder / "shipments.csv", current + defect_rows())
    bad_late = dict(zip(COLUMNS, ("BAD-LATE", "DFW", "delayed", "3", "not-a-date")))
    write_rows(folder / "late_arrivals.csv", late + [bad_late])

    # Two deliberate contract breaks: one short partition, one that never came.
    counts[(DEMO_DATES[-1], "ORD")] += 1
    counts[("2026-09-17", "ATL")] = DEMO_PER_PARTITION
    write_contract(folder / "partition_contract.csv", counts)
    write_reference_files(folder, "2026-09-21T12:00:00")
    print(f"demo: {len(sample)} shipment rows under {folder}")


def write_bench(rows: list[Row], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    counts = Counter((r["event_date"], r["hub"]) for r in rows)
    current, late = hold_back(rows, rows[0]["event_date"])
    write_rows(folder / "shipments.csv", current)
    write_rows(folder / "late_arrivals.csv", late)
    write_contract(folder / "partition_contract.csv", counts)
    write_reference_files(folder, "2026-10-01T12:00:00")
    shutil.copyfile(FIXTURES / "schema.json", folder / "schema.json")
    (folder / "source.txt").write_text(f"{URL}\n", encoding="utf-8")
    print(f"bench: {len(rows)} shipment rows under {folder}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, help="use an already downloaded month")
    args = parser.parse_args(argv)
    archive = download(args.zip or CACHE / ZIP_NAME)
    rows = read_shipments(archive)
    write_demo(rows, FIXTURES)
    write_bench(rows, BENCH_FIXTURES)
    return 0


if __name__ == "__main__":
    sys.exit(main())
