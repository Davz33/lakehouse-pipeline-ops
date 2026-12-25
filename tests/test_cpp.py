from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "cpp" / "src" / "main.cpp"
BINARY = ROOT / "cpp" / "build" / "lakehouse_loop"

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


def _compiler() -> str | None:
    return shutil.which("c++") or shutil.which("clang++") or shutil.which("g++")


@pytest.fixture(scope="module")
def cpp_bin() -> Path:
    compiler = _compiler()
    if compiler is None:
        pytest.skip("no C++ compiler")
    BINARY.parent.mkdir(parents=True, exist_ok=True)
    built = subprocess.run(
        [compiler, "-O2", "-std=c++17", "-o", str(BINARY), str(SRC)],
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


def test_cpp_golden_counts_and_exit(cpp_bin: Path) -> None:
    proc = subprocess.run(
        [str(cpp_bin), str(ROOT), "--counts"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert _parse_counts(proc.stdout) == GOLDEN
