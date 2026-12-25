"""Land shipment CSVs, clean rows, write a partitioned table, print a report."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

ALLOWED_STATUS = {"in_transit", "delayed", "delivered"}
SHIPMENT_COLUMNS = ("shipment_id", "hub", "status", "delay_hours", "event_date")


@dataclass(frozen=True)
class QuarantineItem:
    line_number: int
    shipment_id: str
    column: str
    reason: str
    source: str


@dataclass(frozen=True)
class LoopResult:
    landed: int
    dropped: int
    cleaned: int
    delayed: int
    partitions: int
    quarantined: int
    repaired: int
    stale_partitions: int
    contract_breaks: int
    output_dir: Path
    report: str


QUARANTINE_COLUMNS = (
    "source",
    "line_number",
    "shipment_id",
    "column",
    "reason",
    "fingerprint",
)
FRESHNESS_COLUMNS = ("event_date", "hub", "age_hours", "stale")
CONTRACT_COLUMNS = ("event_date", "hub", "expected_rows", "actual_rows", "reason")
SCHEMA_DRIFT_COLUMNS = ("source", "column", "kind")
HUB_ROLLUP_COLUMNS = ("hub", "cleaned_rows", "delayed_rows", "partitions", "partition_bytes")
NULL_STATS_COLUMNS = ("column", "landed", "null_count", "null_rate_pct")


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def read_csv_header(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8") as handle:
        row = next(csv.reader(handle), [])
    return [name.strip() for name in row if name.strip()]


def schema_drift(
    schema: dict, sources: list[tuple[str, Path]]
) -> list[dict[str, str]]:
    expected = [str(name) for name in schema.get("columns") or []]
    required = [str(name) for name in schema.get("required") or expected]
    allowed = set(expected) if expected else set(required)
    found: list[dict[str, str]] = []
    for source, path in sources:
        if not path.is_file():
            continue
        header = read_csv_header(path)
        present = set(header)
        for column in required:
            if column not in present:
                found.append({"source": source, "column": column, "kind": "missing"})
        for column in header:
            if column not in allowed:
                found.append({"source": source, "column": column, "kind": "extra"})
    return found


def load_schema(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_hubs(path: Path) -> set[str]:
    return {row["hub"].strip().upper() for row in load_csv(path) if row.get("hub")}


def _parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _blank(raw: dict[str, str], column: str) -> str:
    return (raw.get(column) or "").strip()


def row_fault(raw: dict[str, str], hubs: set[str]) -> tuple[str, str] | None:
    shipment_id = _blank(raw, "shipment_id")
    hub = _blank(raw, "hub").upper()
    status = _blank(raw, "status").lower()
    delay_text = _blank(raw, "delay_hours")
    event_date = _blank(raw, "event_date")

    if not shipment_id:
        return "shipment_id", "required"
    if not hub:
        return "hub", "required"
    if hub not in hubs:
        return "hub", "unknown hub"
    if not status:
        return "status", "required"
    if status not in ALLOWED_STATUS:
        return "status", "not a status"
    if not event_date:
        return "event_date", "required"
    if _parse_date(event_date) is None:
        return "event_date", "not a date"
    if not delay_text:
        return "delay_hours", "required"
    try:
        int(delay_text)
    except ValueError:
        return "delay_hours", "not an integer"
    if int(delay_text) < 0:
        return "delay_hours", "negative"
    return None


def clean_row(raw: dict[str, str], hubs: set[str]) -> dict[str, str] | None:
    if row_fault(raw, hubs) is not None:
        return None
    return {
        "shipment_id": _blank(raw, "shipment_id"),
        "hub": _blank(raw, "hub").upper(),
        "status": _blank(raw, "status").lower(),
        "delay_hours": str(int(_blank(raw, "delay_hours"))),
        "event_date": _blank(raw, "event_date"),
    }


def split_rows(
    rows: list[dict[str, str]],
    hubs: set[str],
    source: str = "shipments.csv",
    seen: set[str] | None = None,
) -> tuple[list[dict[str, str]], list[QuarantineItem]]:
    cleaned: list[dict[str, str]] = []
    quarantined: list[QuarantineItem] = []
    known = set() if seen is None else seen
    for index, raw in enumerate(rows, start=2):
        fault = row_fault(raw, hubs)
        shipment_id = _blank(raw, "shipment_id")
        if fault is not None:
            column, reason = fault
            quarantined.append(
                QuarantineItem(index, shipment_id, column, reason, source)
            )
            continue
        row = clean_row(raw, hubs)
        assert row is not None
        if row["shipment_id"] in known:
            quarantined.append(
                QuarantineItem(index, row["shipment_id"], "shipment_id", "duplicate", source)
            )
            continue
        known.add(row["shipment_id"])
        cleaned.append(row)
    return cleaned, quarantined


def split_repairs(
    rows: list[dict[str, str]], newest: date | None
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Older event dates are repairs. Same-day or newer rows stay in the open batch."""
    repairs: list[dict[str, str]] = []
    current: list[dict[str, str]] = []
    for row in rows:
        event_date = date.fromisoformat(row["event_date"])
        if newest is not None and event_date < newest:
            repairs.append(row)
        else:
            current.append(row)
    return repairs, current


def clean_rows(rows: list[dict[str, str]], hubs: set[str]) -> list[dict[str, str]]:
    cleaned, _quarantined = split_rows(rows, hubs)
    return cleaned


def load_clock(path: Path) -> tuple[datetime, int]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return datetime.fromisoformat(payload["as_of"]), int(payload["stale_after_hours"])


def partition_age_hours(event_date: str, as_of: datetime) -> int:
    start = datetime.fromisoformat(f"{event_date}T00:00:00")
    return int((as_of - start).total_seconds() // 3600)


def freshness_rows(
    rows: list[dict[str, str]], as_of: datetime, stale_after_hours: int
) -> list[dict[str, str]]:
    keys = sorted({partition_key(row) for row in rows})
    listed: list[dict[str, str]] = []
    for event_date, hub in keys:
        age = partition_age_hours(event_date, as_of)
        listed.append(
            {
                "event_date": event_date,
                "hub": hub,
                "age_hours": str(age),
                "stale": "yes" if age > stale_after_hours else "no",
            }
        )
    return listed


def actual_counts(rows: list[dict[str, str]]) -> dict[tuple[str, str], int]:
    counts: dict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        counts[partition_key(row)] += 1
    return counts


def compare_contract(
    rows: list[dict[str, str]], expected: list[dict[str, str]]
) -> list[dict[str, str]]:
    counts = actual_counts(rows)
    breaks: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in expected:
        key = (item["event_date"].strip(), item["hub"].strip().upper())
        seen.add(key)
        expected_rows = int(item["expected_rows"])
        actual = counts.get(key, 0)
        if key not in counts:
            reason = "missing partition"
        elif actual != expected_rows:
            reason = "count mismatch"
        else:
            continue
        breaks.append(
            {
                "event_date": key[0],
                "hub": key[1],
                "expected_rows": str(expected_rows),
                "actual_rows": str(actual),
                "reason": reason,
            }
        )
    for key, actual in sorted(counts.items()):
        if key in seen:
            continue
        breaks.append(
            {
                "event_date": key[0],
                "hub": key[1],
                "expected_rows": "",
                "actual_rows": str(actual),
                "reason": "unexpected partition",
            }
        )
    return breaks


def delayed_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [row for row in rows if row["status"] == "delayed"]


def schema_columns(schema: dict) -> list[str]:
    columns = schema.get("columns") or []
    if columns:
        return [str(name) for name in columns]
    required = schema.get("required") or []
    if required:
        return [str(name) for name in required]
    return list(SHIPMENT_COLUMNS)


def column_null_stats(
    raw_rows: list[dict[str, str]], columns: list[str]
) -> list[dict[str, str]]:
    landed = len(raw_rows)
    listed: list[dict[str, str]] = []
    for column in columns:
        null_count = sum(1 for row in raw_rows if not _blank(row, column))
        rate = (100.0 * null_count / landed) if landed else 0.0
        listed.append(
            {
                "column": column,
                "landed": str(landed),
                "null_count": str(null_count),
                "null_rate_pct": f"{rate:.1f}",
            }
        )
    return listed


def hub_rollup(
    rows: list[dict[str, str]],
    delayed: list[dict[str, str]],
    partition_bytes: dict[tuple[str, str], int] | None = None,
) -> list[dict[str, str]]:
    cleaned_counts: dict[str, int] = defaultdict(int)
    delayed_counts: dict[str, int] = defaultdict(int)
    partitions: dict[str, set[str]] = defaultdict(set)
    bytes_by_hub: dict[str, int] = defaultdict(int)
    sized: dict[str, set[tuple[str, str]]] = defaultdict(set)
    sizes = partition_bytes if partition_bytes is not None else {}
    for row in rows:
        hub = row["hub"]
        cleaned_counts[hub] += 1
        partitions[hub].add(row["event_date"])
        key = partition_key(row)
        if key in sizes and key not in sized[hub]:
            bytes_by_hub[hub] += sizes[key]
            sized[hub].add(key)
    for row in delayed:
        delayed_counts[row["hub"]] += 1
    listed: list[dict[str, str]] = []
    for hub in sorted(cleaned_counts):
        listed.append(
            {
                "hub": hub,
                "cleaned_rows": str(cleaned_counts[hub]),
                "delayed_rows": str(delayed_counts[hub]),
                "partitions": str(len(partitions[hub])),
                "partition_bytes": str(bytes_by_hub[hub]),
            }
        )
    return listed


def partition_key(row: dict[str, str]) -> tuple[str, str]:
    return row["event_date"], row["hub"]


def write_csv(path: Path, rows: list[dict[str, str]], fieldnames: tuple[str, ...]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_partitions(
    rows: list[dict[str, str]], table_dir: Path
) -> tuple[int, dict[tuple[str, str], int]]:
    groups: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    sizes: dict[tuple[str, str], int] = {}
    for row in rows:
        groups[partition_key(row)].append(row)

    for (event_date, hub), part_rows in sorted(groups.items()):
        part_dir = table_dir / f"event_date={event_date}" / f"hub={hub}"
        part_path = part_dir / "part-000.csv"
        write_csv(part_path, part_rows, SHIPMENT_COLUMNS)
        sizes[(event_date, hub)] = part_path.stat().st_size
    return len(groups), sizes


def quarantine_fingerprint(item: QuarantineItem) -> str:
    key = (
        f"{item.source}|{item.line_number}|{item.column}|"
        f"{item.reason}|{item.shipment_id}"
    )
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]


def ingest_watermark_payload(
    as_of: str, result: LoopResult, table_rows: list[dict[str, str]]
) -> dict[str, object]:
    max_event = max((row["event_date"] for row in table_rows), default="")
    return {
        "as_of": as_of,
        "max_event_date": max_event,
        "landed": result.landed,
        "cleaned": result.cleaned,
        "partitions": result.partitions,
    }


def close_payload(result: LoopResult) -> dict[str, object]:
    return {
        "landed": result.landed,
        "cleaned": result.cleaned,
        "quarantined": result.quarantined,
        "repaired": result.repaired,
        "stale_partitions": result.stale_partitions,
        "contract_breaks": result.contract_breaks,
        "ok": result.contract_breaks == 0,
    }


def close_line(result: LoopResult) -> str:
    return (
        f"close landed={result.landed} cleaned={result.cleaned} "
        f"quarantined={result.quarantined} repaired={result.repaired} "
        f"stale_partitions={result.stale_partitions} "
        f"contract_breaks={result.contract_breaks}"
    )


def exit_code(result: LoopResult) -> int:
    if result.contract_breaks:
        return 1
    return 0


def format_report(
    result: LoopResult,
    delayed: list[dict[str, str]],
    quarantined: list[QuarantineItem],
    freshness: list[dict[str, str]],
    breaks: list[dict[str, str]],
    drift: list[dict[str, str]],
    rollup: list[dict[str, str]],
    null_stats: list[dict[str, str]],
) -> str:
    lines = [
        "operator report",
        f"landed={result.landed}",
        f"dropped={result.dropped}",
        f"cleaned={result.cleaned}",
        f"delayed={result.delayed}",
        f"quarantined={result.quarantined}",
        f"repaired={result.repaired}",
        f"stale_partitions={result.stale_partitions}",
        f"contract_breaks={result.contract_breaks}",
        f"partitions={result.partitions}",
        f"output={result.output_dir}",
        "column null rates:",
    ]
    for row in null_stats:
        if int(row["null_count"]) == 0:
            continue
        lines.append(
            f"  column={row['column']} null_count={row['null_count']} "
            f"null_rate_pct={row['null_rate_pct']}"
        )
    if not any(int(row["null_count"]) > 0 for row in null_stats):
        lines.append("  none")
    lines.append("delayed shipments:")
    for row in delayed:
        lines.append(
            f"  {row['shipment_id']} hub={row['hub']} "
            f"delay_hours={row['delay_hours']} date={row['event_date']}"
        )
    lines.append("stale partitions:")
    for row in freshness:
        if row["stale"] != "yes":
            continue
        lines.append(
            f"  event_date={row['event_date']} hub={row['hub']} age_hours={row['age_hours']}"
        )
    lines.append("contract breaks:")
    for row in breaks:
        lines.append(
            f"  event_date={row['event_date']} hub={row['hub']} "
            f"expected={row['expected_rows'] or '-'} actual={row['actual_rows']} "
            f"reason={row['reason']}"
        )
    lines.append("quarantine:")
    for item in quarantined:
        lines.append(
            f"  source={item.source} line={item.line_number} id={item.shipment_id or '-'} "
            f"column={item.column} reason={item.reason} "
            f"fingerprint={quarantine_fingerprint(item)}"
        )
    lines.append("schema drift:")
    if not drift:
        lines.append("  none")
    for row in drift:
        lines.append(
            f"  source={row['source']} column={row['column']} kind={row['kind']}"
        )
    lines.append("hub rollup:")
    for row in rollup:
        lines.append(
            f"  hub={row['hub']} cleaned_rows={row['cleaned_rows']} "
            f"delayed_rows={row['delayed_rows']} partitions={row['partitions']} "
            f"partition_bytes={row['partition_bytes']}"
        )
    lines.append(close_line(result))
    return "\n".join(lines) + "\n"


def resolve_layout(root: Path) -> tuple[Path, Path]:
    """Repo root holds fixtures/. A fixtures directory holds shipments.csv."""
    if (root / "fixtures" / "shipments.csv").is_file():
        return root / "fixtures", root / ".demo-output"
    if (root / "shipments.csv").is_file():
        parent = root.parent
        out = parent / ".demo-output" if root.name == "fixtures" else root / ".demo-output"
        return root, out
    raise FileNotFoundError(f"no shipments.csv under {root}")


def run_loop(
    root: Path | None = None,
    output_dir: Path | None = None,
) -> LoopResult:
    base = root if root is not None else repo_root()
    fixtures, default_out = resolve_layout(base)
    out = output_dir if output_dir is not None else default_out

    schema = load_schema(fixtures / "schema.json")
    hubs = load_hubs(fixtures / "hubs.csv")
    as_of, stale_after = load_clock(fixtures / "clock.json")
    landed_sources = [("shipments.csv", fixtures / "shipments.csv")]
    late_path = fixtures / "late_arrivals.csv"
    if late_path.is_file():
        landed_sources.append(("late_arrivals.csv", late_path))
    drift = schema_drift(schema, landed_sources)
    landed_rows = load_csv(fixtures / "shipments.csv")
    cleaned, quarantined = split_rows(landed_rows, hubs, source="shipments.csv")
    seen = {row["shipment_id"] for row in cleaned}
    late_rows = load_csv(late_path) if late_path.is_file() else []
    late_clean, late_bad = split_rows(
        late_rows, hubs, source="late_arrivals.csv", seen=seen
    )
    quarantined = quarantined + late_bad
    newest = max((date.fromisoformat(row["event_date"]) for row in cleaned), default=None)
    repairs, late_current = split_repairs(late_clean, newest)
    table_rows = cleaned + repairs + late_current
    late = delayed_rows(cleaned + late_current)
    fresh = freshness_rows(table_rows, as_of, stale_after)
    stale_count = sum(1 for row in fresh if row["stale"] == "yes")
    contract = load_csv(fixtures / "partition_contract.csv")
    breaks = compare_contract(table_rows, contract)
    null_stats = column_null_stats(
        landed_rows + late_rows, schema_columns(schema)
    )

    if out.exists():
        shutil.rmtree(out)
    table_dir = out / schema.get("table", "shipments")
    partitions, partition_sizes = write_partitions(table_rows, table_dir)
    rollup = hub_rollup(table_rows, late, partition_sizes)
    write_csv(out / "delayed.csv", late, SHIPMENT_COLUMNS)
    write_csv(
        out / "quarantine.csv",
        [
            {
                "source": item.source,
                "line_number": str(item.line_number),
                "shipment_id": item.shipment_id,
                "column": item.column,
                "reason": item.reason,
                "fingerprint": quarantine_fingerprint(item),
            }
            for item in quarantined
        ],
        QUARANTINE_COLUMNS,
    )
    write_csv(out / "freshness.csv", fresh, FRESHNESS_COLUMNS)
    write_csv(out / "contract_breaks.csv", breaks, CONTRACT_COLUMNS)
    write_csv(out / "schema_drift.csv", drift, SCHEMA_DRIFT_COLUMNS)
    write_csv(out / "hub_rollup.csv", rollup, HUB_ROLLUP_COLUMNS)
    write_csv(out / "column_null_stats.csv", null_stats, NULL_STATS_COLUMNS)

    landed = len(landed_rows) + len(late_rows)
    result = LoopResult(
        landed=landed,
        dropped=landed - len(table_rows),
        cleaned=len(table_rows),
        delayed=len(late),
        partitions=partitions,
        quarantined=len(quarantined),
        repaired=len(repairs),
        stale_partitions=stale_count,
        contract_breaks=len(breaks),
        output_dir=out,
        report="",
    )
    report = format_report(
        result, late, quarantined, fresh, breaks, drift, rollup, null_stats
    )
    (out / "report.txt").write_text(report, encoding="utf-8")
    (out / "ingest_watermark.json").write_text(
        json.dumps(
            ingest_watermark_payload(as_of.isoformat(), result, table_rows),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (out / "close.json").write_text(
        json.dumps(close_payload(result), indent=2) + "\n", encoding="utf-8"
    )
    from lakehouse_pipeline_ops.report_html import format_html, write_html

    write_html(
        out / "report.html",
        format_html(
            result,
            late,
            quarantined,
            fresh,
            breaks,
            drift,
            rollup,
            null_stats,
            close_line(result),
        ),
    )
    return LoopResult(
        landed=result.landed,
        dropped=result.dropped,
        cleaned=result.cleaned,
        delayed=result.delayed,
        partitions=result.partitions,
        quarantined=result.quarantined,
        repaired=result.repaired,
        stale_partitions=result.stale_partitions,
        contract_breaks=result.contract_breaks,
        output_dir=out,
        report=report,
    )


def print_counts(result: LoopResult) -> None:
    print(f"landed\t{result.landed}")
    print(f"cleaned\t{result.cleaned}")
    print(f"quarantined\t{result.quarantined}")
    print(f"repaired\t{result.repaired}")
    print(f"stale_partitions\t{result.stale_partitions}")
    print(f"contract_breaks\t{result.contract_breaks}")
    print(f"partitions\t{result.partitions}")
    print(f"delayed\t{result.delayed}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lakehouse_pipeline_ops")
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--counts", action="store_true")
    parsed = parser.parse_args(sys.argv[1:] if argv is None else argv)
    result = run_loop(root=parsed.root)
    if parsed.counts:
        print_counts(result)
    else:
        print(result.report, end="")
    return exit_code(result)


if __name__ == "__main__":
    main()
