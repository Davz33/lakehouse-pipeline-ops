from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_pipeline_ops.loop import hub_rollup, load_csv, run_loop


def test_fixture_hub_rollup(tmp_path: Path) -> None:
    result = run_loop(root=ROOT, output_dir=tmp_path / "out")
    rows = load_csv(tmp_path / "out" / "hub_rollup.csv")
    by_hub = {row["hub"]: row for row in rows}

    assert set(by_hub) == {"ATL", "CLT", "DEN", "DFW", "LAX", "ORD"}
    assert sum(int(row["cleaned_rows"]) for row in rows) == 1080
    assert sum(int(row["delayed_rows"]) for row in rows) == 318
    assert sum(int(row["partitions"]) for row in rows) == 18
    assert "hub rollup:" in result.report
    assert "hub=ATL" in result.report
    html = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    assert "Hub rollup" in html
    assert "ATL" in html


def test_hub_rollup_counts_partitions() -> None:
    rows = [
        {
            "shipment_id": "S-1",
            "hub": "HAM",
            "status": "delayed",
            "delay_hours": "3",
            "event_date": "2026-12-18",
        },
        {
            "shipment_id": "S-2",
            "hub": "HAM",
            "status": "delivered",
            "delay_hours": "0",
            "event_date": "2026-12-19",
        },
        {
            "shipment_id": "S-3",
            "hub": "ZRH",
            "status": "in_transit",
            "delay_hours": "0",
            "event_date": "2026-12-19",
        },
    ]
    delayed = [rows[0]]
    assert hub_rollup(rows, delayed) == [
        {
            "hub": "HAM",
            "cleaned_rows": "2",
            "delayed_rows": "1",
            "partitions": "2",
            "partition_bytes": "0",
        },
        {
            "hub": "ZRH",
            "cleaned_rows": "1",
            "delayed_rows": "0",
            "partitions": "1",
            "partition_bytes": "0",
        },
    ]
