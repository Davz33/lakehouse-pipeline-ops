import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_pipeline_ops.loop import run_loop


def test_ingest_watermark_and_close_json(tmp_path: Path) -> None:
    run_loop(root=ROOT, output_dir=tmp_path / "out")
    watermark = json.loads((tmp_path / "out" / "ingest_watermark.json").read_text())
    close = json.loads((tmp_path / "out" / "close.json").read_text())
    assert watermark["landed"] == 1086
    assert watermark["cleaned"] == 1080
    assert watermark["max_event_date"] == "2026-09-20"
    assert watermark["as_of"] == "2026-09-21T12:00:00"
    assert close["ok"] is False
    assert close["contract_breaks"] == 2