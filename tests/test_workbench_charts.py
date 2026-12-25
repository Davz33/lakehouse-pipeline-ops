"""Chart aggregation helpers for the live ingest workbench."""

from lakehouse_pipeline_ops.workbench import filter_hub, ingest_tables
from lakehouse_pipeline_ops.workbench_charts import (
    contract_compare,
    delay_buckets,
    delayed_by_hub,
    freshness_by_date,
    hub_ledger,
    quarantine_reasons,
    render_chart_deck,
    render_scope_bar,
    view_metrics,
)


def _tables():
    return ingest_tables()


def test_delayed_by_hub_sorted_by_delayed_desc() -> None:
    items = delayed_by_hub(_tables()["hubs"])
    assert [row["hub"] for row in items][0] == "ORD"
    assert items[0]["delayed"] == 106
    assert items[0]["rate"] == 58.9
    assert sum(int(row["delayed"]) for row in items) == 318
    assert items == sorted(items, key=lambda row: (-row["delayed"], row["hub"]))


def test_delay_buckets_total_matches_rows() -> None:
    empty = delay_buckets([])
    assert sum(item["count"] for item in empty) == 0
    delayed = _tables()["delayed"]
    buckets = delay_buckets(delayed)
    assert sum(item["count"] for item in buckets) == len(delayed)
    assert [item["label"] for item in buckets] == ["1h", "2-3h", "4-6h", "7-12h", "13h+"]
    assert buckets[0]["count"] > buckets[1]["count"] > 0
    assert [item["count"] for item in empty] == [0, 0, 0, 0, 0]


def test_quarantine_reasons_counts() -> None:
    rows = _tables()["quarantine"]
    reasons = quarantine_reasons(rows)
    assert sum(item["count"] for item in reasons) == len(rows)
    assert reasons == sorted(reasons, key=lambda item: (-item["count"], item["reason"]))
    assert {item["reason"] for item in reasons} >= {"required", "not a date"}
    assert quarantine_reasons([]) == []


def test_freshness_by_date_aggregates_partitions() -> None:
    facts = freshness_by_date(_tables()["freshness"])
    assert [item["event_date"] for item in facts] == [
        "2026-09-18",
        "2026-09-19",
        "2026-09-20",
    ]
    assert [item["partitions"] for item in facts] == [6, 6, 6]
    assert [item["stale"] for item in facts] == [6, 6, 0]
    assert [item["age_hours"] for item in facts] == [84, 60, 36]
    assert facts[0]["short"] == "09-18"


def test_contract_compare_expected_actual_gap() -> None:
    items = contract_compare(_tables()["contracts"])
    assert [(item["hub"], item["expected"], item["actual"]) for item in items] == [
        ("ATL", 60, 0),
        ("ORD", 61, 60),
    ]
    assert [item["gap"] for item in items] == [60, 1]
    assert items[0]["label"] == "ATL 09-17"


def test_view_metrics_follow_hub_filter() -> None:
    tables = _tables()
    delayed_ord = filter_hub(tables["delayed"], "ORD")
    metrics = {item["label"]: item["value"] for item in view_metrics("delayed", "ORD", delayed_ord)}
    assert metrics["Delayed"] == "106"
    assert metrics["Longest"].endswith("h")
    hubs_ord = filter_hub(tables["hubs"], "ORD")
    hub_metrics = {item["label"]: item["value"] for item in view_metrics("hubs", "ORD", hubs_ord)}
    assert hub_metrics == {"Hubs": "1", "Cleaned": "180", "Delayed": "106", "Delay rate": "58.9%"}
    empty = view_metrics("freshness", "ORD", [])
    assert {item["label"]: item["value"] for item in empty}["Partitions"] == "0"


def test_hub_ledger_and_render_react_to_hub_and_view() -> None:
    tables = _tables()
    ledger = hub_ledger(tables["hubs"])
    assert len(ledger) == 6
    assert all(int(item["cleaned"]) == 180 for item in ledger)

    rows = filter_hub(tables["delayed"], "ORD")
    deck = render_chart_deck("delayed", "ORD", rows, tables)
    scope = render_scope_bar("delayed", "ORD", rows)
    assert 'data-chart="focus"' in deck
    assert deck.count("data-chart=") == 5
    assert 'data-view="delayed"' in deck and 'data-hub="ORD"' in deck
    assert "Delay hours spread" in deck
    assert 'data-rows="106"' in scope
    assert "ORD" in scope

    contracts = filter_hub(tables["contracts"], "ORD")
    contracts_deck = render_chart_deck("contracts", "ORD", contracts, tables)
    assert "ORD 09-20" in contracts_deck
    assert "ATL 09-17" not in contracts_deck

    empty_deck = render_chart_deck("freshness", "ORD", [], tables)
    assert "No freshness rows for ORD" in empty_deck
