from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "rattle" / "lakehouse_loop" / "src" / "main.rs"
BINARY = ROOT / "rattle" / "lakehouse_loop" / "lakehouse_loop"

GOLDEN = {
    "landed": 1086,
    "cleaned": 1080,
    "quarantined": 6,
    "repaired": 2,
    "stale_partitions": 12,
    "contract_breaks": 2,
    "partitions": 18,
    "delayed": 318,
}


@pytest.fixture(scope="module")
def rattle_bin() -> Path:
    rustc = shutil.which("rustc")
    if rustc is None:
        pytest.skip("no rustc for the Rattle dialect host build")
    BINARY.parent.mkdir(parents=True, exist_ok=True)
    built = subprocess.run(
        [rustc, "-C", "opt-level=3", "-o", str(BINARY), str(SRC)],
        capture_output=True,
        text=True,
    )
    assert built.returncode == 0, built.stderr
    return BINARY


def _parse_counts(text: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in text.splitlines():
        if "\t" not in line:
            continue
        name, value = line.split("\t", 1)
        out[name] = int(value)
    return out


def test_rattle_golden_counts_and_exit(rattle_bin: Path) -> None:
    proc = subprocess.run(
        [str(rattle_bin), str(ROOT), "--counts"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert _parse_counts(proc.stdout) == GOLDEN
