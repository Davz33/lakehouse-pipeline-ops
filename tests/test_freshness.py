from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_pipeline_ops.loop import load_csv, run_loop


def test_partition_age_against_fixture_clock(tmp_path: Path) -> None:
    result = run_loop(root=ROOT, output_dir=tmp_path / "out")
    rows = load_csv(tmp_path / "out" / "freshness.csv")
    by_key = {(row["event_date"], row["hub"]): row for row in rows}

    assert by_key[("2026-09-18", "ATL")]["age_hours"] == "84"
    assert by_key[("2026-09-18", "ATL")]["stale"] == "yes"
    assert by_key[("2026-09-19", "DEN")]["age_hours"] == "60"
    assert by_key[("2026-09-20", "ORD")]["age_hours"] == "36"
    assert by_key[("2026-09-20", "ORD")]["stale"] == "no"
    assert result.stale_partitions == 12
    assert "event_date=2026-09-18 hub=ATL age_hours=84" in result.report
    stale_section = result.report.split("stale partitions:")[1].split("contract breaks:")[0]
    assert "event_date=2026-09-20" not in stale_section
