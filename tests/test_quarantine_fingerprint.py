from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_pipeline_ops.loop import QuarantineItem, load_csv, quarantine_fingerprint, run_loop


def test_quarantine_csv_has_fingerprint(tmp_path: Path) -> None:
    run_loop(root=ROOT, output_dir=tmp_path / "out")
    rows = load_csv(tmp_path / "out" / "quarantine.csv")
    assert rows and rows[0]["fingerprint"]
    assert len(rows[0]["fingerprint"]) == 8


def test_fingerprint_is_stable() -> None:
    item = QuarantineItem(9, "S-107", "hub", "required", "shipments.csv")
    assert quarantine_fingerprint(item) == quarantine_fingerprint(item)