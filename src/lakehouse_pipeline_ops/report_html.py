"""Write a blueprint operator dashboard from one ingest run."""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any

from lakehouse_pipeline_ops.dashboard_theme import DASHBOARD_CSS
from lakehouse_pipeline_ops.desk_charts import PALETTE, bars, chart_row, donut


def _css_block(extra: str) -> str:
    # Interpolated into an f-string; braces in the value stay literal.
    return DASHBOARD_CSS + extra


def _pill(label: str, kind: str) -> str:
    return f'<span class="pill {kind}">{escape(label)}</span>'


def _kpi(label: str, value: int, kind: str) -> str:
    return (
        f'<article class="kpi {kind}">'
        f'<p class="kpi-label">{escape(label)}</p>'
        f'<p class="kpi-value">{value}</p>'
        f"</article>"
    )


def _table(
    headers: tuple[str, ...],
    rows: list[tuple[str, ...]],
    empty: str,
    scroll: bool = False,
) -> str:
    head = "".join(f"<th>{escape(name)}</th>" for name in headers)
    if not rows:
        body = f'<tr><td colspan="{len(headers)}" class="empty">{escape(empty)}</td></tr>'
    else:
        body = "".join(
            "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>"
            for row in rows
        )
    table = f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
    if scroll and rows:
        note = (
            f'<p class="table-note">{len(rows)} rows. Scroll the table; '
            "the CSV holds the same list.</p>"
        )
        return f'<div class="table-scroll">{table}</div>{note}'
    return table


def operator_close_html(result: Any, breaks: list[dict[str, str]], close: str) -> str:
    if result.contract_breaks:
        named = ", ".join(
            f"{row['hub']} {row['event_date']} ({row['reason']})" for row in breaks
        ) or "see contract_breaks.csv"
        verdict = (
            f"Close failed. {result.contract_breaks} contract break(s), "
            f"{result.quarantined} quarantined, {result.stale_partitions} stale partitions."
        )
        next_line = (
            f"A human should repair {named}. "
            "The process exits 1 on this fixture on purpose."
        )
        tone = "needs-human"
    else:
        verdict = (
            f"Contracts held. Landed {result.landed}, cleaned {result.cleaned}, "
            f"quarantined {result.quarantined}."
        )
        next_line = "Next: file the partitions. No contract repair on this run."
        tone = ""
    return (
        f'<section class="operator-close {tone}">'
        "<h2>Operator close</h2>"
        f'<p class="verdict">{escape(verdict)}</p>'
        f'<p class="next">{escape(next_line)}</p>'
        "</section>"
    )


def format_html(
    result: Any,
    delayed: list[dict[str, str]],
    quarantined: list[Any],
    freshness: list[dict[str, str]],
    breaks: list[dict[str, str]],
    drift: list[dict[str, str]],
    rollup: list[dict[str, str]],
    null_stats: list[dict[str, str]],
    close: str,
) -> str:
    status = "breaks" if result.contract_breaks else "clear"
    status_kind = "bad" if result.contract_breaks else "ok"
    drift_kind = "bad" if drift else "ok"
    stale_kind = "warn" if result.stale_partitions else "ok"
    delayed_kind = "warn" if result.delayed else "ok"

    drift_rows = [(row["source"], row["column"], row["kind"]) for row in drift]
    null_rows = [
        (row["column"], row["null_count"], row["null_rate_pct"])
        for row in null_stats
        if int(row["null_count"]) > 0
    ]
    rollup_rows = [
        (
            row["hub"],
            row["cleaned_rows"],
            row["delayed_rows"],
            row["partitions"],
            row["partition_bytes"],
        )
        for row in rollup
    ]
    delayed_rows = [
        (row["shipment_id"], row["hub"], row["delay_hours"], row["event_date"])
        for row in delayed
    ]
    stale_rows = [
        (row["event_date"], row["hub"], row["age_hours"])
        for row in freshness
        if row["stale"] == "yes"
    ]
    break_rows = [
        (
            row["event_date"],
            row["hub"],
            row["expected_rows"] or "-",
            row["actual_rows"],
            row["reason"],
        )
        for row in breaks
    ]
    from lakehouse_pipeline_ops.loop import quarantine_fingerprint

    quarantine_rows = [
        (
            item.source,
            str(item.line_number),
            item.shipment_id or "-",
            item.column,
            item.reason,
            quarantine_fingerprint(item),
        )
        for item in quarantined
    ]

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Lakehouse ingest desk</title>
  <style>
{_css_block("""
    main {
      max-width: 1120px;
      margin: 0 auto;
      padding: 28px 24px 40px;
    }
    header {
      display: flex;
      justify-content: space-between;
      gap: 16px;
      align-items: flex-start;
      margin-bottom: 22px;
      flex-wrap: wrap;
    }
    .pills { display: flex; gap: 8px; flex-wrap: wrap; }
    .empty { color: var(--muted); }
    section {
      padding: 14px 14px 8px;
      margin-bottom: 12px;
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 0;
    }
""")}
  </style>
</head>
<body>
  <main>
    <header class="topbar">
      <div>
        <div class="brand">Lakehouse ingest · operator desk</div>
        <h1>Lakehouse ingest desk</h1>
        <p class="note">Public US BTS flight arrivals, Sep 2026, mapped to shipment rows. Bad rows are injected.</p>
      </div>
      <div class="pills">
        {_pill(status, status_kind)}
        {_pill("schema " + ("drift" if drift else "ok"), drift_kind)}
        {_pill(f"stale {result.stale_partitions}", stale_kind)}
      </div>
    </header>
    {operator_close_html(result, breaks, close)}
    <div class="kpis">
      {_kpi("landed", result.landed, "ok")}
      {_kpi("cleaned", result.cleaned, "ok")}
      {_kpi("delayed", result.delayed, delayed_kind)}
      {_kpi("quarantined", result.quarantined, "bad" if result.quarantined else "ok")}
      {_kpi("repaired", result.repaired, "ok")}
      {_kpi("partitions", result.partitions, "ok")}
      {_kpi("stale", result.stale_partitions, stale_kind)}
      {_kpi("contract breaks", result.contract_breaks, "bad" if result.contract_breaks else "ok")}
    </div>
    {chart_row(
        donut("Row fate", [
            ("Cleaned", result.cleaned, PALETTE["ok"]),
            ("Quarantined", result.quarantined, PALETTE["bad"]),
            ("Dropped", result.dropped, PALETTE["muted"]),
        ]),
        bars("Hub delayed rows", [
            (row["hub"], float(row["delayed_rows"]), PALETTE["warn"])
            for row in rollup
        ]),
    )}
    <section>
      <h2>Contract breaks</h2>
      {_table(("event_date", "hub", "expected", "actual", "reason"), break_rows, "No contract breaks on this run.")}
    </section>
    <section>
      <h2>Quarantine</h2>
      {_table(("source", "line", "id", "column", "reason", "fingerprint"), quarantine_rows, "No rows failed the ingest checks.")}
    </section>
    <section>
      <h2>Hub rollup</h2>
      {_table(("hub", "cleaned_rows", "delayed_rows", "partitions", "partition_bytes"), rollup_rows, "No cleaned rows landed.")}
    </section>
    <section>
      <h2>Delayed shipments</h2>
      {_table(("shipment_id", "hub", "delay_hours", "event_date"), delayed_rows, "No delayed shipments on this run.", scroll=True)}
    </section>
    <section>
      <h2>Stale partitions</h2>
      {_table(("event_date", "hub", "age_hours"), stale_rows, "No stale partitions against the fixture clock.", scroll=True)}
    </section>
    <section>
      <h2>Column null rates</h2>
      {_table(("column", "null_count", "null_rate_pct"), null_rows, "No blank fields on landed rows.")}
    </section>
    <section>
      <h2>Schema drift</h2>
      {_table(("source", "column", "kind"), drift_rows, "Headers match schema.json.")}
    </section>
    <footer>{escape(close)}</footer>
  </main>
</body>
</html>
"""


def write_html(path: Path, html: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
