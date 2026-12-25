"""Reactive chart aggregations and SVG/HTML pieces for the live workbench."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from html import escape

PALETTE = {
    "ok": "#5eead4",
    "warn": "#f0b429",
    "bad": "#fb7185",
    "accent": "#7dd3fc",
    "muted": "#5b87a8",
    "hot": "#f59e0b",
    "deep": "#e11d48",
}
SERIES_COLORS = [
    PALETTE["bad"],
    PALETTE["warn"],
    PALETTE["accent"],
    PALETTE["ok"],
    PALETTE["muted"],
]
DELAY_BUCKETS = (
    ("1h", 1, 1),
    ("2-3h", 2, 3),
    ("4-6h", 4, 6),
    ("7-12h", 7, 12),
    ("13h+", 13, None),
)
DELAY_COLORS = (
    PALETTE["accent"],
    PALETTE["warn"],
    PALETTE["hot"],
    PALETTE["bad"],
    PALETTE["deep"],
)
VIEW_LABELS = {
    "hubs": "Hub rollup",
    "quarantine": "Quarantine",
    "freshness": "Freshness",
    "contracts": "Contract breaks",
    "delayed": "Delayed rows",
}
STALE_AFTER_HOURS = 48


def _int(value: object, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _hub_label(hub: str) -> str:
    return "All hubs" if not hub or hub == "all" else hub


def delayed_by_hub(hub_rows: list[dict[str, str]]) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for row in hub_rows:
        name = str(row.get("hub", ""))
        cleaned = _int(row.get("cleaned_rows"))
        delayed = _int(row.get("delayed_rows"))
        rate = 100.0 * delayed / cleaned if cleaned else 0.0
        items.append(
            {
                "hub": name,
                "cleaned": cleaned,
                "delayed": delayed,
                "rate": round(rate, 1),
            }
        )
    items.sort(key=lambda item: (-int(item["delayed"]), str(item["hub"])))
    return items


def delay_buckets(rows: list[dict[str, str]]) -> list[dict[str, object]]:
    counts = {label: 0 for label, _, _ in DELAY_BUCKETS}
    for row in rows:
        hours = _int(row.get("delay_hours"))
        for label, low, high in DELAY_BUCKETS:
            if hours >= low and (high is None or hours <= high):
                counts[label] += 1
                break
    return [
        {"label": label, "count": counts[label], "color": DELAY_COLORS[index]}
        for index, (label, _, _) in enumerate(DELAY_BUCKETS)
    ]


def quarantine_reasons(rows: list[dict[str, str]]) -> list[dict[str, object]]:
    counts = Counter(str(row.get("reason") or "unspecified") for row in rows)
    ordered = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    return [
        {"reason": reason, "count": count, "color": SERIES_COLORS[index % len(SERIES_COLORS)]}
        for index, (reason, count) in enumerate(ordered)
    ]


def freshness_by_date(rows: list[dict[str, str]]) -> list[dict[str, object]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get("event_date", ""))].append(row)
    items: list[dict[str, object]] = []
    for event_date in sorted(grouped):
        group = grouped[event_date]
        ages = [_int(row.get("age_hours")) for row in group]
        stale = sum(1 for row in group if str(row.get("stale", "")).lower() == "yes")
        items.append(
            {
                "event_date": event_date,
                "short": event_date[5:] if len(event_date) >= 10 else event_date,
                "partitions": len(group),
                "stale": stale,
                "age_hours": max(ages) if ages else 0,
            }
        )
    return items


def contract_compare(rows: list[dict[str, str]]) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for row in rows:
        event_date = str(row.get("event_date", ""))
        hub = str(row.get("hub", ""))
        expected = _int(row.get("expected_rows"))
        actual = _int(row.get("actual_rows"))
        items.append(
            {
                "event_date": event_date,
                "hub": hub,
                "label": f"{hub} {event_date[5:]}" if len(event_date) >= 10 else f"{hub} {event_date}",
                "expected": expected,
                "actual": actual,
                "gap": expected - actual,
                "reason": str(row.get("reason", "")),
            }
        )
    return items


def hub_ledger(rows: list[dict[str, str]]) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for row in rows:
        items.append(
            {
                "hub": str(row.get("hub", "")),
                "cleaned": _int(row.get("cleaned_rows")),
                "delayed": _int(row.get("delayed_rows")),
            }
        )
    return items


def view_metrics(
    view: str, hub: str, rows: list[dict[str, str]]
) -> list[dict[str, str]]:
    if view == "quarantine":
        reasons = quarantine_reasons(rows)
        columns = {str(row.get("column", "")) for row in rows if row.get("column")}
        sources = {str(row.get("source", "")) for row in rows if row.get("source")}
        return [
            {"label": "Quarantined", "value": str(len(rows)), "tone": "bad"},
            {"label": "Reasons", "value": str(len(reasons)), "tone": "warn"},
            {"label": "Columns", "value": str(len(columns)), "tone": "accent"},
            {"label": "Sources", "value": str(len(sources)), "tone": "muted"},
        ]
    if view == "freshness":
        partitions = len(rows)
        stale = sum(1 for row in rows if str(row.get("stale", "")).lower() == "yes")
        ages = [_int(row.get("age_hours")) for row in rows]
        return [
            {"label": "Partitions", "value": str(partitions), "tone": "accent"},
            {"label": "Stale", "value": str(stale), "tone": "bad" if stale else "ok"},
            {"label": "Fresh", "value": str(partitions - stale), "tone": "ok"},
            {"label": "Oldest", "value": f"{max(ages)}h" if ages else "-", "tone": "warn"},
        ]
    if view == "contracts":
        breaks = contract_compare(rows)
        missing = sum(1 for item in breaks if item["reason"] == "missing partition")
        mismatch = sum(1 for item in breaks if item["reason"] == "count mismatch")
        gap = sum(max(int(item["gap"]), 0) for item in breaks)
        return [
            {"label": "Breaks", "value": str(len(breaks)), "tone": "bad" if breaks else "ok"},
            {"label": "Missing", "value": str(missing), "tone": "bad" if missing else "ok"},
            {"label": "Short", "value": str(mismatch), "tone": "warn" if mismatch else "ok"},
            {"label": "Row gap", "value": str(gap), "tone": "warn" if gap else "ok"},
        ]
    if view == "delayed":
        delays = [_int(row.get("delay_hours")) for row in rows]
        average = sum(delays) / len(delays) if delays else 0.0
        over_six = sum(1 for value in delays if value > 6)
        return [
            {"label": "Delayed", "value": str(len(rows)), "tone": "warn" if rows else "ok"},
            {"label": "Mean delay", "value": f"{average:.1f}h" if delays else "-", "tone": "accent"},
            {"label": "Longest", "value": f"{max(delays)}h" if delays else "-", "tone": "warn"},
            {"label": "Over 6h", "value": str(over_six), "tone": "bad" if over_six else "ok"},
        ]
    cleaned = sum(_int(row.get("cleaned_rows")) for row in rows)
    delayed = sum(_int(row.get("delayed_rows")) for row in rows)
    rate = 100.0 * delayed / cleaned if cleaned else 0.0
    return [
        {"label": "Hubs", "value": str(len(rows)), "tone": "accent"},
        {"label": "Cleaned", "value": f"{cleaned:,}", "tone": "ok"},
        {"label": "Delayed", "value": f"{delayed:,}", "tone": "warn" if delayed else "ok"},
        {"label": "Delay rate", "value": f"{rate:.1f}%", "tone": "warn" if rate else "ok"},
    ]


def _nice_max(value: float) -> float:
    if value <= 0:
        return 1.0
    base = 10.0 ** math.floor(math.log10(value))
    for step in (1.0, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0):
        if value <= step * base:
            return step * base
    return 10.0 * base


def _clip(text: str, limit: int = 12) -> str:
    clean = str(text)
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1] + "…"


def column_svg(
    items: list[dict[str, object]],
    *,
    aria_label: str,
    threshold: float | None = None,
    threshold_label: str = "",
    width: int = 540,
    height: int = 166,
) -> str:
    if not items:
        return '<p class="chart-empty">No rows for this view.</p>'
    left, right, top, bottom = 34.0, 12.0, 20.0, 34.0
    plot_w = width - left - right
    plot_h = height - top - bottom
    baseline = height - bottom
    peak = _nice_max(max(float(item["value"]) for item in items))
    slot = plot_w / len(items)
    bar_w = min(72.0, max(14.0, slot * 0.46))
    parts: list[str] = []
    for fraction in (0.0, 0.5, 1.0):
        value = peak * fraction
        y = baseline - plot_h * fraction
        parts.append(
            f'<line class="axis-grid" x1="{left:.1f}" x2="{width - right:.1f}" '
            f'y1="{y:.1f}" y2="{y:.1f}"></line>'
        )
        parts.append(
            f'<text class="axis-label" x="{left - 6:.1f}" y="{y + 3:.1f}" '
            f'text-anchor="end">{value:,.0f}</text>'
        )
    for index, item in enumerate(items):
        value = max(float(item["value"]), 0.0)
        bar_h = plot_h * value / peak
        x = left + slot * (index + 0.5) - bar_w / 2
        y = baseline - bar_h
        color = str(item.get("color") or PALETTE["accent"])
        label = str(item.get("label", ""))
        shown = str(item.get("display", f"{value:,.0f}"))
        parts.append(
            f'<g class="bar"><title>{escape(label)}: {escape(shown)}</title>'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" '
            f'height="{max(bar_h, 0.0):.1f}" fill="{escape(color)}"></rect>'
            f'<text class="bar-value" x="{x + bar_w / 2:.1f}" y="{y - 5:.1f}" '
            f'text-anchor="middle">{escape(shown)}</text>'
            f'<text class="bar-label" x="{x + bar_w / 2:.1f}" y="{baseline + 15:.1f}" '
            f'text-anchor="middle">{escape(_clip(label))}</text></g>'
        )
    if threshold is not None and threshold > 0:
        y = baseline - plot_h * min(threshold / peak, 1.0)
        parts.append(
            f'<line class="threshold-line" x1="{left:.1f}" x2="{width - right:.1f}" '
            f'y1="{y:.1f}" y2="{y:.1f}"></line>'
        )
        if threshold_label:
            parts.append(
                f'<text class="threshold-label" x="{width - right:.1f}" '
                f'y="{y - 5:.1f}" text-anchor="end">{escape(threshold_label)}</text>'
            )
    parts.append(
        f'<line class="axis-line" x1="{left:.1f}" x2="{width - right:.1f}" '
        f'y1="{baseline:.1f}" y2="{baseline:.1f}"></line>'
    )
    return (
        f'<svg class="chart-svg" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{escape(aria_label)}">' + "".join(parts) + "</svg>"
    )


def grouped_column_svg(
    groups: list[dict[str, object]],
    series: list[dict[str, str]],
    *,
    aria_label: str,
    width: int = 540,
    height: int = 172,
) -> str:
    if not groups:
        return '<p class="chart-empty">No rows for this view.</p>'
    left, right, top, bottom = 34.0, 12.0, 20.0, 34.0
    plot_w = width - left - right
    plot_h = height - top - bottom
    baseline = height - bottom
    peak_value = 0.0
    for group in groups:
        peak_value = max(peak_value, max(float(v) for v in group["values"]))
    peak = _nice_max(peak_value)
    slot = plot_w / len(groups)
    group_w = min(slot * 0.62, 190.0)
    gap = 4.0
    bar_w = max(10.0, (group_w - gap * (len(series) - 1)) / len(series))
    parts: list[str] = []
    for fraction in (0.0, 0.5, 1.0):
        value = peak * fraction
        y = baseline - plot_h * fraction
        parts.append(
            f'<line class="axis-grid" x1="{left:.1f}" x2="{width - right:.1f}" '
            f'y1="{y:.1f}" y2="{y:.1f}"></line>'
        )
        parts.append(
            f'<text class="axis-label" x="{left - 6:.1f}" y="{y + 3:.1f}" '
            f'text-anchor="end">{value:,.0f}</text>'
        )
    for index, group in enumerate(groups):
        values = [max(float(v), 0.0) for v in group["values"]]
        displays = [str(v) for v in group.get("displays", values)]
        start = left + slot * (index + 0.5) - group_w / 2
        label = str(group.get("label", ""))
        for offset, value in enumerate(values):
            x = start + offset * (bar_w + gap)
            bar_h = plot_h * value / peak
            y = baseline - bar_h
            color = series[offset]["color"]
            shown = displays[offset] if offset < len(displays) else f"{value:,.0f}"
            parts.append(
                f'<g class="bar"><title>{escape(label)} {escape(series[offset]["name"])}: '
                f'{escape(shown)}</title>'
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" '
                f'height="{max(bar_h, 0.0):.1f}" fill="{escape(color)}"></rect>'
                f'<text class="bar-value" x="{x + bar_w / 2:.1f}" y="{y - 5:.1f}" '
                f'text-anchor="middle">{escape(shown)}</text></g>'
            )
        parts.append(
            f'<text class="bar-label" x="{start + group_w / 2:.1f}" '
            f'y="{baseline + 15:.1f}" text-anchor="middle">{escape(_clip(label))}</text>'
        )
    parts.append(
        f'<line class="axis-line" x1="{left:.1f}" x2="{width - right:.1f}" '
        f'y1="{baseline:.1f}" y2="{baseline:.1f}"></line>'
    )
    return (
        f'<svg class="chart-svg" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{escape(aria_label)}">' + "".join(parts) + "</svg>"
    )


def _legend_html(series: list[dict[str, str]]) -> str:
    bits = [
        f'<span><i style="background:{escape(item["color"])}"></i>{escape(item["name"])}</span>'
        for item in series
    ]
    return f'<span class="chart-legend">{"".join(bits)}</span>'


def _card(
    *,
    title: str,
    tag: str,
    sub: str,
    body: str,
    data_chart: str,
    hub: str,
    view: str,
    focus: bool = False,
    legend: str = "",
) -> str:
    classes = "chart-card live-card live-card--focus" if focus else "chart-card live-card"
    return (
        f'<article class="{classes}" data-chart="{escape(data_chart)}" '
        f'data-hub="{escape(hub)}" data-view="{escape(view)}">'
        '<header class="live-card-head">'
        f'<h3>{escape(title)}</h3><span class="live-card-tag">{escape(tag)}</span>'
        "</header>"
        f'<p class="live-card-sub">{escape(sub)}</p>'
        f'<div class="live-card-body">{body}</div>'
        f"{legend}</article>"
    )


def _donut_svg(items: list[dict[str, object]]) -> str:
    total = sum(int(item["count"]) for item in items) or 1
    offset = 25.0
    rings: list[str] = [
        '<circle cx="21" cy="21" r="15.915" fill="transparent" '
        'stroke="#082038" stroke-width="5"></circle>'
    ]
    for item in items:
        pct = 100.0 * int(item["count"]) / total
        rings.append(
            f'<circle cx="21" cy="21" r="15.915" fill="transparent" '
            f'stroke="{escape(str(item["color"]))}" stroke-width="5" '
            f'stroke-dasharray="{pct:.2f} {100.0 - pct:.2f}" '
            f'stroke-dashoffset="{offset:.2f}"></circle>'
        )
        offset -= pct
    return (
        '<svg class="live-donut" viewBox="0 0 42 42" role="img" '
        f'aria-label="Quarantine reasons, {total} rows">'
        + "".join(rings)
        + f'<text class="donut-total" x="21" y="21.8" text-anchor="middle">{total}</text>'
        '<text class="donut-sub" x="21" y="26" text-anchor="middle">rows</text>'
        "</svg>"
    )


def _bar_rows(
    items: list[dict[str, object]],
    *,
    selected: str = "all",
) -> str:
    peak = max((float(item["value"]) for item in items), default=0.0) or 1.0
    rows: list[str] = []
    for item in items:
        label = str(item["label"])
        value = float(item["value"])
        width = 100.0 * max(value, 0.0) / peak
        classes = "live-bar-row"
        color = str(item.get("color") or PALETTE["accent"])
        if selected and selected != "all":
            if label == selected:
                classes += " is-selected"
            else:
                classes += " is-dim"
                color = PALETTE["muted"]
        rows.append(
            f'<div class="{classes}"><span class="live-bar-label">{escape(label)}</span>'
            f'<div class="live-track"><i style="width:{width:.1f}%;background:{escape(color)}"></i></div>'
            f'<b>{escape(str(item.get("display", f"{value:,.0f}")))}</b></div>'
        )
    return f'<div class="live-bars">{"".join(rows)}</div>'


def _freshness_bars(items: list[dict[str, object]], selected: str = "all") -> str:
    if not items:
        return '<p class="chart-empty">No freshness rows for this hub filter.</p>'
    peak = max((int(item["age_hours"]) for item in items), default=0) or 1
    cut = 100.0 * STALE_AFTER_HOURS / peak
    rows: list[str] = []
    for item in items:
        age = int(item["age_hours"])
        stale = int(item["stale"])
        width = min(100.0, 100.0 * age / peak)
        color = PALETTE["bad"] if stale else PALETTE["ok"]
        classes = "live-bar-row"
        if selected and selected != "all":
            classes += " is-selected"
        rows.append(
            f'<div class="{classes}"><span class="live-bar-label">{escape(str(item["short"]))}</span>'
            '<div class="live-track has-cut" style="--cut:'
            f'{cut:.1f}%"><i style="width:{width:.1f}%;background:{escape(color)}"></i></div>'
            f'<b>{age}h</b></div>'
        )
    return f'<div class="live-bars">{"".join(rows)}</div>'


def _compare_bars(items: list[dict[str, object]]) -> str:
    if not items:
        return '<p class="chart-empty">No contract breaks for this hub filter.</p>'
    peak = max(
        (max(int(item["expected"]), int(item["actual"])) for item in items),
        default=0,
    ) or 1
    rows: list[str] = []
    for item in items:
        expected, actual = int(item["expected"]), int(item["actual"])
        exp_w = 100.0 * expected / peak
        act_w = 100.0 * actual / peak
        actual_color = PALETTE["bad"] if actual != expected else PALETTE["ok"]
        rows.append(
            '<div class="compare-group">'
            f'<div class="compare-head"><span>{escape(str(item["hub"]))} · '
            f'{escape(str(item["event_date"]))}</span>'
            f'<em>{escape(str(item["reason"]))}</em></div>'
            '<div class="compare-line"><span>exp</span>'
            f'<div class="live-track"><i style="width:{exp_w:.1f}%;background:{PALETTE["accent"]}"></i></div>'
            f'<b>{expected}</b></div>'
            '<div class="compare-line"><span>act</span>'
            f'<div class="live-track"><i style="width:{act_w:.1f}%;background:{actual_color}"></i></div>'
            f'<b>{actual}</b></div></div>'
        )
    return f'<div class="compare-list">{"".join(rows)}</div>'


def _focus_chart(
    view: str, hub: str, rows: list[dict[str, str]]
) -> tuple[str, str, str, str, str]:
    if view == "quarantine":
        reasons = quarantine_reasons(rows)
        total = len(rows)
        items = [
            {
                "label": str(item["reason"]),
                "value": item["count"],
                "display": str(item["count"]),
                "color": item["color"],
            }
            for item in reasons
        ]
        note = (
            "Quarantine rows carry no hub field, so the hub filter leaves this list whole."
            if hub != "all"
            else "Rows set aside by required, type, hub, and date checks."
        )
        return (
            "Quarantine reasons",
            "focus",
            f"{total} rows across {len(reasons)} reasons. {note}",
            column_svg(items, aria_label="Quarantine rows by reason"),
            "",
        )
    if view == "freshness":
        facts = freshness_by_date(rows)
        items = [
            {
                "label": str(item["short"]),
                "value": item["age_hours"],
                "display": f"{item['age_hours']}h",
                "color": PALETTE["bad"] if item["stale"] else PALETTE["ok"],
            }
            for item in facts
        ]
        partitions = sum(int(item["partitions"]) for item in facts)
        stale = sum(int(item["stale"]) for item in facts)
        sub = (
            f"{partitions} partitions in scope, {stale} older than {STALE_AFTER_HOURS}h."
            if facts
            else f"No freshness rows for {_hub_label(hub)}."
        )
        return (
            "Partition age",
            "focus",
            sub,
            column_svg(
                items,
                aria_label="Partition age in hours by event date",
                threshold=STALE_AFTER_HOURS,
                threshold_label=f"{STALE_AFTER_HOURS}h stale cut",
            ),
            "",
        )
    if view == "contracts":
        breaks = contract_compare(rows)
        groups = [
            {
                "label": str(item["label"]),
                "values": [item["expected"], item["actual"]],
                "displays": [str(item["expected"]), str(item["actual"])],
            }
            for item in breaks
        ]
        series = [
            {"name": "Expected", "color": PALETTE["accent"]},
            {"name": "Actual", "color": PALETTE["bad"]},
        ]
        sub = (
            f"{len(breaks)} break(s) against the partition contract."
            if breaks
            else f"No contract breaks for {_hub_label(hub)}."
        )
        return (
            "Expected vs actual rows",
            "focus",
            sub,
            grouped_column_svg(groups, series, aria_label="Expected and actual rows per contract break"),
            _legend_html(series),
        )
    if view == "delayed":
        buckets = delay_buckets(rows)
        delays = [_int(row.get("delay_hours")) for row in rows]
        average = sum(delays) / len(delays) if delays else 0.0
        longest = max(delays) if delays else 0
        items = [
            {
                "label": str(item["label"]),
                "value": item["count"],
                "display": str(item["count"]),
                "color": item["color"],
            }
            for item in buckets
        ]
        return (
            "Delay hours spread",
            "focus",
            f"{len(rows)} delayed rows, mean {average:.1f}h, longest {longest}h.",
            column_svg(items, aria_label="Delayed rows by delay-hour bucket"),
            "",
        )
    ledger = hub_ledger(rows)
    groups = [
        {
            "label": str(item["hub"]),
            "values": [item["cleaned"], item["delayed"]],
            "displays": [str(item["cleaned"]), str(item["delayed"])],
        }
        for item in ledger
    ]
    series = [
        {"name": "Cleaned", "color": PALETTE["ok"]},
        {"name": "Delayed", "color": PALETTE["warn"]},
    ]
    return (
        "Hub ledger",
        "focus",
        f"Cleaned and delayed rows for {_hub_label(hub)}.",
        grouped_column_svg(groups, series, aria_label="Cleaned and delayed rows by hub"),
        _legend_html(series),
    )


def render_scope_bar(
    view: str, hub: str, rows: list[dict[str, str]]
) -> str:
    labels = VIEW_LABELS.get(view, view)
    metrics = view_metrics(view, hub, rows)
    cards = "".join(
        f'<div class="scope-metric" data-tone="{escape(item["tone"])}">'
        f'<span>{escape(item["label"])}</span><b>{escape(item["value"])}</b></div>'
        for item in metrics
    )
    return (
        f'<section class="scope-bar" data-view="{escape(view)}" data-hub="{escape(hub)}" '
        f'data-rows="{len(rows)}" aria-live="polite">'
        '<div class="scope-head">'
        '<span class="scope-live"><i></i>Live view</span>'
        f'<span class="scope-chip">Hub <b>{escape(_hub_label(hub))}</b></span>'
        f'<span class="scope-chip">View <b>{escape(labels)}</b></span>'
        f'<span class="scope-chip">Rows <b>{len(rows)}</b></span>'
        "</div>"
        f'<div class="scope-metrics">{cards}</div>'
        "</section>"
    )


def render_chart_deck(
    view: str,
    hub: str,
    rows: list[dict[str, str]],
    tables: dict[str, object],
) -> str:
    focus_title, focus_tag, focus_sub, focus_body, focus_legend = _focus_chart(
        view, hub, rows
    )
    focus_card = _card(
        title=focus_title,
        tag=focus_tag,
        sub=focus_sub,
        body=focus_body,
        data_chart="focus",
        hub=hub,
        view=view,
        focus=True,
        legend=focus_legend,
    )

    hub_rows = [dict(row) for row in (tables.get("hubs") or [])]
    hub_items = delayed_by_hub(hub_rows)
    hub_peak = hub_items[0] if hub_items else None
    if hub == "all" and hub_peak is not None:
        hub_sub = (
            f"{hub_peak['hub']} leads with {hub_peak['delayed']} delayed "
            f"({hub_peak['rate']}% of {hub_peak['cleaned']} cleaned)."
        )
    elif hub_items:
        match = next((item for item in hub_items if item["hub"] == hub), None)
        hub_sub = (
            f"{hub}: {match['delayed']} delayed of {match['cleaned']} cleaned "
            f"({match['rate']}%). Other hubs dimmed for comparison."
            if match
            else f"No hub rollup row for {_hub_label(hub)}."
        )
    else:
        hub_sub = "No hub rollup rows."
    hub_body = _bar_rows(
        [
            {
                "label": item["hub"],
                "value": item["delayed"],
                "display": str(item["delayed"]),
                "color": PALETTE["warn"],
            }
            for item in hub_items
        ],
        selected=hub,
    )
    delayed_card = _card(
        title="Delayed rows by hub",
        tag="overview",
        sub=hub_sub,
        body=hub_body,
        data_chart="delayed-by-hub",
        hub=hub,
        view=view,
    )

    quarantine_rows = [dict(row) for row in (tables.get("quarantine") or [])]
    reasons = quarantine_reasons(quarantine_rows)
    donut_legend = "".join(
        f'<li><span class="legend-swatch" style="background:{escape(str(item["color"]))}"></span>'
        f'<span class="legend-name">{escape(str(item["reason"]))}</span>'
        f'<b>{item["count"]}</b></li>'
        for item in reasons
    )
    quarantine_sub = (
        f"{len(quarantine_rows)} rows; no hub column, so this stays at all hubs."
        if hub != "all"
        else f"{len(quarantine_rows)} rows set aside across {len(reasons)} reasons."
    )
    quarantine_body = (
        f'<div class="live-donut-wrap">{_donut_svg(reasons)}'
        f'<ul class="live-legend">{donut_legend}</ul></div>'
    )
    quarantine_card = _card(
        title="Quarantine mix",
        tag="all hubs",
        sub=quarantine_sub,
        body=quarantine_body,
        data_chart="quarantine-reasons",
        hub=hub,
        view=view,
    )

    freshness_rows = [
        row
        for row in (tables.get("freshness") or [])
        if hub == "all" or row.get("hub") == hub
    ]
    freshness_facts = freshness_by_date(freshness_rows)
    fresh_parts = sum(int(item["partitions"]) for item in freshness_facts)
    stale_parts = sum(int(item["stale"]) for item in freshness_facts)
    freshness_sub = (
        f"{fresh_parts} partitions, {stale_parts} older than {STALE_AFTER_HOURS}h; amber cut marks the clock."
        if freshness_facts
        else f"No freshness rows for {_hub_label(hub)}."
    )
    freshness_card = _card(
        title="Partition age",
        tag=f">{STALE_AFTER_HOURS}h",
        sub=freshness_sub,
        body=_freshness_bars(freshness_facts, selected="all"),
        data_chart="freshness-age",
        hub=hub,
        view=view,
    )

    contract_rows = [
        row
        for row in (tables.get("contracts") or [])
        if hub == "all" or row.get("hub") == hub
    ]
    contract_items = contract_compare(contract_rows)
    if contract_items:
        contract_sub = (
            f"{len(contract_items)} break(s): "
            + ", ".join(
                f"{item['hub']} {item['event_date']} ({item['reason']})"
                for item in contract_items
            )
        )
    else:
        contract_sub = f"No contract breaks for {_hub_label(hub)}."
    contract_card = _card(
        title="Contract check",
        tag="expected / actual",
        sub=contract_sub,
        body=_compare_bars(contract_items),
        data_chart="contract-breaks",
        hub=hub,
        view=view,
    )

    return (
        f'<section class="live-deck" data-view="{escape(view)}" data-hub="{escape(hub)}">'
        f"{focus_card}{delayed_card}{quarantine_card}{freshness_card}{contract_card}"
        "</section>"
    )
