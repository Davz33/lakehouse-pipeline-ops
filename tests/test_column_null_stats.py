from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_pipeline_ops.loop import column_null_stats, load_csv, run_loop, schema_columns, load_schema


def test_fixture_null_rates(tmp_path: Path) -> None:
    result = run_loop(root=ROOT, output_dir=tmp_path / "out")
    stats_path = tmp_path / "out" / "column_null_stats.csv"
    assert stats_path.is_file()
    by_col = {row["column"]: row for row in load_csv(stats_path)}
    assert by_col["hub"]["null_count"] == "1"
    assert by_col["shipment_id"]["null_count"] == "1"
    assert "column null rates:" in result.report
    assert "column=hub" in result.report


def test_column_null_stats_unit() -> None:
    schema = load_schema(ROOT / "fixtures" / "schema.json")
    rows = [
        {"shipment_id": "S-1", "hub": "", "status": "x", "delay_hours": "1", "event_date": "d"},
        {"shipment_id": "", "hub": "HAM", "status": "x", "delay_hours": "1", "event_date": "d"},
    ]
    stats = column_null_stats(rows, schema_columns(schema))
    hub = next(row for row in stats if row["column"] == "hub")
    assert hub["null_count"] == "1"
    assert hub["null_rate_pct"] == "50.0"