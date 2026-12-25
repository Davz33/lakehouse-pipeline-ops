from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_pipeline_ops.loop import load_csv, run_loop


def test_late_row_merges_into_older_partition(tmp_path: Path) -> None:
    result = run_loop(root=ROOT, output_dir=tmp_path / "out")
    part = (
        tmp_path
        / "out"
        / "shipments"
        / "event_date=2026-09-18"
        / "hub=ATL"
        / "part-000.csv"
    )
    text = part.read_text(encoding="utf-8")
    delayed = (tmp_path / "out" / "delayed.csv").read_text(encoding="utf-8")

    assert len(text.splitlines()) == 61
    assert "AA1008-DFWATL-0918" in text
    assert "AA1008-DFWATL-0918" not in delayed
    assert result.repaired == 2
    assert "repaired=2" in result.report


def test_bad_late_row_is_quarantined(tmp_path: Path) -> None:
    result = run_loop(root=ROOT, output_dir=tmp_path / "out")
    rows = load_csv(tmp_path / "out" / "quarantine.csv")
    match = [row for row in rows if row["shipment_id"] == "BAD-LATE"]
    assert len(match) == 1
    assert match[0]["source"] == "late_arrivals.csv"
    assert match[0]["column"] == "event_date"
    assert "BAD-LATE" not in result.report.split("delayed shipments:")[1].split("quarantine:")[0]
