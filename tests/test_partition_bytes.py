from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_pipeline_ops.loop import load_csv, run_loop


def test_hub_rollup_partition_bytes(tmp_path: Path) -> None:
    run_loop(root=ROOT, output_dir=tmp_path / "out")
    rows = load_csv(tmp_path / "out" / "hub_rollup.csv")
    total_bytes = sum(int(row["partition_bytes"]) for row in rows)
    assert total_bytes > 0
    assert "partition_bytes=" in (tmp_path / "out" / "report.txt").read_text()