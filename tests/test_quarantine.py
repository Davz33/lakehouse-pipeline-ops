from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_pipeline_ops.loop import load_csv, run_loop


def test_quarantine_names_column_and_reason(tmp_path: Path) -> None:
    result = run_loop(root=ROOT, output_dir=tmp_path / "out")
    rows = load_csv(tmp_path / "out" / "quarantine.csv")
    by_line = {row["line_number"]: row for row in rows}

    assert by_line["1080"]["column"] == "hub"
    assert by_line["1080"]["reason"] == "required"
    assert by_line["1081"]["column"] == "delay_hours"
    assert by_line["1081"]["reason"] == "not an integer"
    assert by_line["1082"]["column"] == "hub"
    assert by_line["1082"]["reason"] == "unknown hub"
    assert by_line["1083"]["column"] == "shipment_id"
    assert by_line["1083"]["reason"] == "required"
    assert by_line["1084"]["column"] == "event_date"
    assert by_line["1084"]["reason"] == "not a date"
    assert "column=delay_hours reason=not an integer" in result.report
