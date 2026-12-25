import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_pipeline_ops.loop import LoopResult, exit_code


def test_clean_contract_exits_zero() -> None:
    result = LoopResult(
        landed=1,
        dropped=0,
        cleaned=1,
        delayed=0,
        partitions=1,
        quarantined=0,
        repaired=0,
        stale_partitions=0,
        contract_breaks=0,
        output_dir=ROOT,
        report="",
    )
    assert exit_code(result) == 0


def test_fixture_close_exits_nonzero() -> None:
    env = dict(**{key: value for key, value in __import__("os").environ.items()})
    env["PYTHONPATH"] = str(ROOT / "src")
    proc = subprocess.run(
        [sys.executable, "-m", "lakehouse_pipeline_ops"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    last = proc.stdout.strip().splitlines()[-1]
    assert last.startswith("close ")
    assert "contract_breaks=2" in last
