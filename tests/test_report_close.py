"""Operator HTML close and delayed-row listing."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_pipeline_ops.loop import run_loop


def test_html_close_and_full_delayed_table(tmp_path: Path) -> None:
    result = run_loop(root=ROOT, output_dir=tmp_path / "out")
    html = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    assert "Operator close" in html
    assert "contract break" in html
    assert "more rows in the CSV output" not in html
    assert html.count("delay_hours") >= 1
    delayed = (tmp_path / "out" / "delayed.csv").read_text(encoding="utf-8").splitlines()
    delayed_n = max(len(delayed) - 1, 0)
    assert delayed_n == result.delayed
    assert f"{delayed_n} rows" in html
    assert html.find("Operator close") < html.find("Delayed shipments")
