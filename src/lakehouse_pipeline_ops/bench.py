"""Time Python, C++, and Rattle on the same CSVs."""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEMO_OUT = ROOT / ".demo-output"
DEFAULT_N = 8_000
DATA_DIR = ROOT / "fixtures" / "bench" / "data"
CPP_SRC = ROOT / "cpp" / "src" / "main.cpp"
CPP_BIN = ROOT / "cpp" / "build" / "lakehouse_loop"
RATTLE_SRC = ROOT / "rattle" / "lakehouse_loop" / "src" / "main.rs"
RATTLE_BIN = ROOT / "rattle" / "lakehouse_loop" / "lakehouse_loop"

HUBS = ("HAM", "ZRH", "MXP")
STATUSES = ("in_transit", "delayed", "delivered")
DATES = (
    "2026-12-16",
    "2026-12-17",
    "2026-12-18",
    "2026-12-19",
    "2026-12-20",
)


def write_dataset(folder: Path, n: int) -> dict[str, int]:
    fixtures = folder / "fixtures"
    fixtures.mkdir(parents=True, exist_ok=True)
    (fixtures / "hubs.csv").write_text(
        "hub,city,region\nHAM,Hamburg,North\nZRH,Zurich,Central\nMXP,Milan,South\n",
        encoding="utf-8",
    )
    (fixtures / "schema.json").write_text(
        json.dumps(
            {
                "table": "shipments",
                "columns": [
                    "shipment_id",
                    "hub",
                    "status",
                    "delay_hours",
                    "event_date",
                ],
                "required": [
                    "shipment_id",
                    "hub",
                    "status",
                    "delay_hours",
                    "event_date",
                ],
                "partition_by": ["event_date", "hub"],
                "status_values": list(STATUSES),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (fixtures / "clock.json").write_text(
        '{\n  "as_of": "2026-12-21T12:00:00",\n  "stale_after_hours": 48\n}\n',
        encoding="utf-8",
    )

    counts: dict[tuple[str, str], int] = defaultdict(int)
    delayed = 0
    lines = ["shipment_id,hub,status,delay_hours,event_date"]
    for i in range(n):
        hub = HUBS[i % 3]
        status = STATUSES[i % 3]
        event_date = DATES[i % len(DATES)]
        delay = 4 + (i % 9) if status == "delayed" else 0
        if status == "delayed":
            delayed += 1
        counts[(event_date, hub)] += 1
        lines.append(f"S-{i:05d},{hub},{status},{delay},{event_date}")
    (fixtures / "shipments.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Two late rows land on the oldest date, so they count as repairs.
    late = [
        "shipment_id,hub,status,delay_hours,event_date",
        "L-0001,HAM,in_transit,0,2026-12-16",
        "L-0002,ZRH,delivered,0,2026-12-16",
    ]
    (fixtures / "late_arrivals.csv").write_text("\n".join(late) + "\n", encoding="utf-8")
    counts[("2026-12-16", "HAM")] += 1
    counts[("2026-12-16", "ZRH")] += 1

    contract = ["event_date,hub,expected_rows"]
    for event_date, hub in sorted(counts):
        contract.append(f"{event_date},{hub},{counts[(event_date, hub)]}")
    (fixtures / "partition_contract.csv").write_text(
        "\n".join(contract) + "\n", encoding="utf-8"
    )
    return {
        "rows": n,
        "landed": n + 2,
        "delayed": delayed,
        "repaired": 2,
        "partitions": len(counts),
    }


def public_dataset(folder: Path) -> dict[str, int] | None:
    """Counts for the sample left by scripts/fetch_public_shipments.py."""
    fixtures = folder / "fixtures"
    if not (fixtures / "source.txt").is_file():
        return None
    tables = []
    for name in ("shipments.csv", "late_arrivals.csv"):
        with (fixtures / name).open(newline="", encoding="utf-8") as handle:
            tables.append(list(csv.DictReader(handle)))
    current, late = tables
    with (fixtures / "partition_contract.csv").open(encoding="utf-8") as handle:
        partitions = sum(1 for _ in handle) - 1
    return {
        "rows": len(current) + len(late),
        "landed": len(current) + len(late),
        "delayed": sum(1 for row in current if row["status"] == "delayed"),
        "repaired": len(late),
        "partitions": partitions,
    }


def _compile_cpp() -> Path | None:
    compiler = shutil.which("c++") or shutil.which("clang++") or shutil.which("g++")
    if compiler is None or not CPP_SRC.is_file():
        return None
    CPP_BIN.parent.mkdir(parents=True, exist_ok=True)
    cmd = [compiler, "-O2", "-std=c++17", "-o", str(CPP_BIN), str(CPP_SRC)]
    built = subprocess.run(cmd, capture_output=True, text=True)
    if built.returncode != 0:
        raise RuntimeError(built.stderr or "C++ compile failed")
    return CPP_BIN


def _compile_rattle_host() -> Path | None:
    rustc = shutil.which("rustc")
    if rustc is None or not RATTLE_SRC.is_file():
        return None
    RATTLE_BIN.parent.mkdir(parents=True, exist_ok=True)
    cmd = [rustc, "-C", "opt-level=3", "-o", str(RATTLE_BIN), str(RATTLE_SRC)]
    built = subprocess.run(cmd, capture_output=True, text=True)
    if built.returncode != 0:
        raise RuntimeError(built.stderr or "rustc of Rattle dialect failed")
    return RATTLE_BIN


def _time_command(cmd: list[str], repeats: int) -> tuple[float, str]:
    started = time.perf_counter()
    stdout = ""
    for _ in range(repeats):
        proc = subprocess.run(cmd, capture_output=True, check=False, timeout=180)
        stdout = proc.stdout.decode("utf-8", errors="replace")
        if proc.returncode not in (0, 1):
            err = proc.stderr.decode("utf-8", errors="replace")
            raise RuntimeError(err or f"command failed: {cmd}")
    elapsed = time.perf_counter() - started
    return elapsed / repeats, stdout


def _parse_counts(text: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in text.splitlines():
        if "\t" not in line:
            continue
        name, value = line.split("\t", 1)
        out[name] = int(value)
    return out


def _python_cmd(root: Path) -> list[str]:
    return [
        sys.executable,
        "-m",
        "lakehouse_pipeline_ops",
        "--root",
        str(root),
        "--counts",
    ]


def run_bench(n: int | None = None, repeats: int = 3) -> dict[str, Any]:
    """Time the public sample if present. Passing n generates rows instead."""
    expected = public_dataset(DATA_DIR) if n is None else None
    source = "public sample"
    if expected is None:
        (DATA_DIR / "fixtures" / "source.txt").unlink(missing_ok=True)
        expected = write_dataset(DATA_DIR, DEFAULT_N if n is None else n)
        source = "generated"
    n = expected["rows"]
    py_seconds, py_out = _time_command(_python_cmd(DATA_DIR), repeats)
    runs: list[dict[str, Any]] = [
        {
            "engine": "python",
            "seconds": py_seconds,
            "rows_per_sec": n / py_seconds if py_seconds else None,
            "counts": _parse_counts(py_out),
        }
    ]
    cpp = _compile_cpp()
    if cpp is not None:
        sec, stdout = _time_command([str(cpp), str(DATA_DIR), "--counts"], repeats)
        runs.append(
            {
                "engine": "c++",
                "seconds": sec,
                "rows_per_sec": n / sec if sec else None,
                "counts": _parse_counts(stdout),
            }
        )
    native = _compile_rattle_host()
    if native is not None:
        sec, stdout = _time_command([str(native), str(DATA_DIR), "--counts"], repeats)
        runs.append(
            {
                "engine": "rattle (rustc of dialect source)",
                "seconds": sec,
                "rows_per_sec": n / sec if sec else None,
                "counts": _parse_counts(stdout),
            }
        )
    faster = min(runs, key=lambda run: float(run["seconds"]))
    return {
        "n": n,
        "repeats": repeats,
        "dataset": str(DATA_DIR),
        "source": source,
        "expected": expected,
        "runs": runs,
        "faster": faster["engine"],
        "note": (
            "Same input files for every engine. "
            "Rattle's compiler targets x86-64 Linux; on this laptop the "
            "host Rattle row is rustc of the dialect source."
        ),
    }


def write_json(report: dict[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="lakehouse_pipeline_ops bench")
    parser.add_argument("--n", type=int, default=None)
    parser.add_argument("--repeats", type=int, default=3)
    parsed = parser.parse_args(argv)
    report = run_bench(n=parsed.n, repeats=parsed.repeats)
    DEMO_OUT.mkdir(exist_ok=True)
    write_json(report, DEMO_OUT / "bench.json")
    print(f"n={report['n']} repeats={report['repeats']} source={report['source']}")
    for run in report["runs"]:
        ms = float(run["seconds"]) * 1000
        print(f"{run['engine']}: {ms:.1f} ms  counts={run['counts']}")
    print(f"faster: {report['faster']}")
    print(f"wrote {DEMO_OUT / 'bench.json'}")
    return 0
