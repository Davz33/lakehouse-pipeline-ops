from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd
from shiny import reactive, render
from shiny.express import input, ui

from lakehouse_pipeline_ops.dashboard_theme import DASHBOARD_CSS
from lakehouse_pipeline_ops.loop import close_line
from lakehouse_pipeline_ops.workbench import filter_hub, hub_choices, ingest_tables
from lakehouse_pipeline_ops.workbench_charts import (
    render_chart_deck,
    render_scope_bar,
)

ui.page_opts(title="Lakehouse ingest console", fillable=False)
ui.tags.style(DASHBOARD_CSS)
ui.tags.style(
    ".shiny-page, .bslib-page-sidebar, .bslib-sidebar-layout { background: var(--canvas); color: var(--text); }"
    "h1, h2, h3, p, label, .form-label { color: var(--text); }"
)

TABLES = ingest_tables()
RESULT = TABLES["result"]
HUBS = ["all", *hub_choices(TABLES)]
EMPTY = {
    "hubs": "No hub rollup rows for this hub filter.",
    "quarantine": "No quarantine rows for this hub filter.",
    "freshness": "No freshness rows for this hub filter.",
    "contracts": "No contract-break rows for this hub filter.",
    "delayed": "No delayed rows for this hub filter.",
}

with ui.layout_sidebar():
    with ui.sidebar(title="Ingest filters"):
        ui.input_select("hub", "Hub", HUBS)
        ui.input_select(
            "view",
            "Table",
            ["hubs", "quarantine", "freshness", "contracts", "delayed"],
        )
        ui.markdown(
            "Lakehouse idea: keep the open files, add a managed table view. "
            "This console reads the local partitions, quarantine, and contract checks."
        )

    ui.h2("Lakehouse ingest console")
    ui.p(
        close_line(RESULT)
        + ". Contract breaks fail the close on purpose. Repair ORD 2026-09-20 and the missing ATL 2026-09-17 partition."
    )
    ui.HTML(
        '<section class="workbench-kpis kpis">'
        f'<article class="kpi ok"><p class="kpi-label">Landed</p><p class="kpi-value">{RESULT.landed}</p></article>'
        f'<article class="kpi ok"><p class="kpi-label">Cleaned</p><p class="kpi-value">{RESULT.cleaned}</p></article>'
        f'<article class="kpi warn"><p class="kpi-label">Delayed</p><p class="kpi-value">{RESULT.delayed}</p></article>'
        f'<article class="kpi bad"><p class="kpi-label">Quarantined</p><p class="kpi-value">{RESULT.quarantined}</p></article>'
        f'<article class="kpi warn"><p class="kpi-label">Stale</p><p class="kpi-value">{RESULT.stale_partitions}</p></article>'
        f'<article class="kpi bad"><p class="kpi-label">Contract breaks</p><p class="kpi-value">{RESULT.contract_breaks}</p></article>'
        "</section>"
    )

    @reactive.calc
    def current_rows() -> list[dict[str, str]]:
        view = input.view()
        rows = list(TABLES.get(view) or [])
        return filter_hub(rows, input.hub())

    @render.ui
    def scope_bar():
        return ui.HTML(render_scope_bar(input.view(), input.hub(), current_rows()))

    @render.ui
    def chart_deck():
        return ui.HTML(render_chart_deck(input.view(), input.hub(), current_rows(), TABLES))

    @render.data_frame
    def main_table():
        rows = current_rows()
        if not rows:
            note = EMPTY.get(input.view(), "No rows for this hub filter.")
            return render.DataGrid(pd.DataFrame({"note": [note]}))
        return render.DataGrid(pd.DataFrame(rows), filters=True, height="480px")
