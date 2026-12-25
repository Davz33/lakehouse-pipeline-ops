from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_pipeline_ops.loop import compare_contract, load_csv, run_loop


def test_fixture_contract_breaks(tmp_path: Path) -> None:
    result = run_loop(root=ROOT, output_dir=tmp_path / "out")
    rows = load_csv(tmp_path / "out" / "contract_breaks.csv")
    by_key = {(row["event_date"], row["hub"]): row for row in rows}

    assert result.contract_breaks == 2
    assert by_key[("2026-09-20", "ORD")]["reason"] == "count mismatch"
    assert by_key[("2026-09-20", "ORD")]["expected_rows"] == "61"
    assert by_key[("2026-09-20", "ORD")]["actual_rows"] == "60"
    assert by_key[("2026-09-17", "ATL")]["reason"] == "missing partition"
    assert by_key[("2026-09-17", "ATL")]["actual_rows"] == "0"
    assert "reason=count mismatch" in result.report


def test_unexpected_partition_is_a_break() -> None:
    rows = [
        {
            "shipment_id": "S-1",
            "hub": "HAM",
            "status": "delivered",
            "delay_hours": "0",
            "event_date": "2026-12-20",
        }
    ]
    breaks = compare_contract(rows, [])
    assert breaks == [
        {
            "event_date": "2026-12-20",
            "hub": "HAM",
            "expected_rows": "",
            "actual_rows": "1",
            "reason": "unexpected partition",
        }
    ]
