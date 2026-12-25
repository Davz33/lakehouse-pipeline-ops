"""Ingest console helpers over the local partitioned table."""

from __future__ import annotations

import csv
from pathlib import Path

from lakehouse_pipeline_ops.loop import LoopResult, run_loop


def run_ingest() -> LoopResult:
    return run_loop()


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def ingest_tables(result: LoopResult | None = None) -> dict[str, object]:
    run = result if result is not None else run_ingest()
    out = run.output_dir
    return {
        "result": run,
        "quarantine": read_csv_rows(out / "quarantine.csv"),
        "freshness": read_csv_rows(out / "freshness.csv"),
        "contracts": read_csv_rows(out / "contract_breaks.csv"),
        "hubs": read_csv_rows(out / "hub_rollup.csv"),
        "delayed": read_csv_rows(out / "delayed.csv"),
    }


def filter_hub(rows: list[dict[str, str]], hub: str) -> list[dict[str, str]]:
    if not hub or hub == "all":
        return rows
    key = "hub" if rows and "hub" in rows[0] else None
    if key is None:
        return rows
    return [row for row in rows if row.get(key) == hub]


def hub_choices(tables: dict[str, object]) -> list[str]:
    hubs = tables.get("hubs") or []
    names = sorted({str(row.get("hub", "")) for row in hubs if row.get("hub")})
    return names
