"""Ingest workbench helpers."""

from lakehouse_pipeline_ops.workbench import filter_hub, ingest_tables


def test_ingest_tables_have_quarantine_and_hubs() -> None:
    tables = ingest_tables()
    result = tables["result"]
    assert result.cleaned >= 1
    assert tables["hubs"]
    assert tables["quarantine"]
    assert result.contract_breaks >= 1


def test_filter_hub() -> None:
    tables = ingest_tables()
    hubs = tables["hubs"]
    first = hubs[0]["hub"]
    filtered = filter_hub(hubs, first)
    assert filtered
    assert all(row["hub"] == first for row in filtered)
