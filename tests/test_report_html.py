from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_pipeline_ops.loop import run_loop


def test_html_dashboard_from_fixture(tmp_path: Path) -> None:
    result = run_loop(root=ROOT, output_dir=tmp_path / "out")
    html_path = tmp_path / "out" / "report.html"
    text_path = tmp_path / "out" / "report.txt"
    html = html_path.read_text(encoding="utf-8")

    assert html_path.is_file()
    assert text_path.is_file()
    assert "Lakehouse ingest desk" in html
    assert "Public US BTS flight arrivals" in html
    assert "--accent:" in html
    assert "chart-card" in html
    assert ":root {{" not in html
    assert "--teal:" in html
    assert "--amber:" in html
    assert "--red:" in html
    assert "landed" in html
    assert str(result.cleaned) in html
    assert "/Users/dav" not in html
    assert "Georgia" not in html
