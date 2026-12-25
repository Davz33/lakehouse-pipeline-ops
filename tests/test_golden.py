from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_pipeline_ops.loop import run_loop


def test_golden_fixture_counts(tmp_path: Path) -> None:
    result = run_loop(root=ROOT, output_dir=tmp_path / "out")

    assert result.landed == 1086
    assert result.dropped == 6
    assert result.cleaned == 1080
    assert result.delayed == 318
    assert result.partitions == 18
    assert result.quarantined == 6
    assert result.repaired == 2
    assert result.stale_partitions == 12
    assert result.contract_breaks == 2

    delayed_path = tmp_path / "out" / "delayed.csv"
    report_path = tmp_path / "out" / "report.txt"
    html_path = tmp_path / "out" / "report.html"
    drift_path = tmp_path / "out" / "schema_drift.csv"
    rollup_path = tmp_path / "out" / "hub_rollup.csv"
    part = (
        tmp_path
        / "out"
        / "shipments"
        / "event_date=2026-09-18"
        / "hub=ATL"
        / "part-000.csv"
    )

    assert delayed_path.is_file()
    assert report_path.is_file()
    assert html_path.is_file()
    assert drift_path.is_file()
    assert rollup_path.is_file()
    assert part.is_file()
    assert "AA3114-ORDATL-0918" in delayed_path.read_text(encoding="utf-8")
    report = report_path.read_text(encoding="utf-8")
    assert "landed=1086" in report
    assert report.strip().splitlines()[-1] == (
        "close landed=1086 cleaned=1080 quarantined=6 repaired=2 "
        "stale_partitions=12 contract_breaks=2"
    )
