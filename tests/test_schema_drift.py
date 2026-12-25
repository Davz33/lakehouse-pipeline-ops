import shutil
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lakehouse_pipeline_ops.loop import load_csv, run_loop, schema_drift


def _copy_repo(tmp_path: Path) -> Path:
    dest = tmp_path / "repo"
    shutil.copytree(ROOT / "fixtures", dest / "fixtures")
    return dest


def test_fixture_headers_match_schema(tmp_path: Path) -> None:
    result = run_loop(root=ROOT, output_dir=tmp_path / "out")
    rows = load_csv(tmp_path / "out" / "schema_drift.csv")
    html = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")

    assert rows == []
    assert "schema drift:" in result.report
    assert "  none" in result.report
    assert "Headers match schema.json." in html


def test_drifted_header_is_reported(tmp_path: Path) -> None:
    repo = _copy_repo(tmp_path)
    shipments = repo / "fixtures" / "shipments.csv"
    text = shipments.read_text(encoding="utf-8")
    drifted = text.replace(
        "shipment_id,hub,status,delay_hours,event_date",
        "shipment_id,hub,status,event_date,notes",
        1,
    )
    shipments.write_text(drifted, encoding="utf-8")

    result = run_loop(root=repo, output_dir=tmp_path / "out")
    rows = load_csv(tmp_path / "out" / "schema_drift.csv")
    kinds = {(row["column"], row["kind"]) for row in rows}

    assert ("delay_hours", "missing") in kinds
    assert ("notes", "extra") in kinds
    assert "column=delay_hours kind=missing" in result.report
    assert "column=notes kind=extra" in result.report
    html = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    assert "delay_hours" in html
    assert "notes" in html


def test_schema_drift_helper_flags_extra_column(tmp_path: Path) -> None:
    path = tmp_path / "shipments.csv"
    path.write_text(
        "shipment_id,hub,status,delay_hours,event_date,lane\n",
        encoding="utf-8",
    )
    schema = {
        "columns": ["shipment_id", "hub", "status", "delay_hours", "event_date"],
        "required": ["shipment_id", "hub", "status", "delay_hours", "event_date"],
    }
    rows = schema_drift(schema, [("shipments.csv", path)])
    assert rows == [{"source": "shipments.csv", "column": "lane", "kind": "extra"}]
