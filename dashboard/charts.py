"""Altair chart builders and styling for the dashboard. Presentation only: no business logic here."""

from __future__ import annotations

import math

import altair as alt
import pandas as pd

# Design tokens (dark mode). Accent = categorical slot 1 of a CVD-validated palette, dark step.
ACCENT = "#338ced"
ACCENT_SOFT = "#1b3a63"
TEXT = "#efefef"
TEXT_MUTED = "#9c9c9c"
GRID = "#2b2b2b"
SURFACE = "#141414"
FONT = "Inter, 'Segoe UI', system-ui, sans-serif"

FUNNEL = ["page_view", "add_to_cart", "checkout", "purchase"]
FUNNEL_LABELS = {"page_view": "Page view", "add_to_cart": "Add to cart", "checkout": "Checkout", "purchase": "Purchase"}

HEIGHT = 280
LABEL_ROOM = 1.18  # extra x-range so end-of-bar labels never clip


def integer_ticks(max_value: int, max_ticks: int = 7) -> list[int]:
    """Whole-number tick values (0, step, 2*step, ...) covering max_value with a 1/2/5 x 10^n step."""
    if max_value <= 0:
        return [0, 1]
    raw = max_value / (max_ticks - 1)
    magnitude = 10 ** math.floor(math.log10(raw)) if raw >= 1 else 1
    step = next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= raw)
    return list(range(0, math.ceil(max_value / step) * step + 1, step))


def style(chart: alt.TopLevelMixin) -> alt.TopLevelMixin:
    """Recessive axes and hairline grid, so the data carries the contrast."""
    return (
        chart.configure(font=FONT, background=SURFACE)
        .configure_view(stroke=None)
        .configure_axis(
            labelColor=TEXT_MUTED,
            titleColor=TEXT_MUTED,
            labelFontSize=12,
            titleFontSize=12,
            titleFontWeight="normal",
            gridColor=GRID,
            gridWidth=1,
            domain=False,
            tickColor=GRID,
            labelPadding=6,
        )
        .configure_axisX(grid=False, tickSize=0)
        .configure_text(font=FONT, fontSize=12, color=TEXT)
    )


def revenue_chart(window: pd.DataFrame) -> alt.TopLevelMixin:
    """Revenue per minute: soft area + 2 px line, with a hover crosshair and tooltip."""
    base = alt.Chart(window).encode(x=alt.X("minute:T", title=None, axis=alt.Axis(format="%H:%M", labelAngle=0)))
    y = alt.Y(
        "revenue_clp:Q",
        title=None,
        scale=alt.Scale(zero=True),
        axis=alt.Axis(format="~s", tickCount=4, labelExpr="datum.value == 0 ? '0' : format(datum.value, '~s')"),
    )
    area = base.mark_area(
        line={"color": ACCENT, "strokeWidth": 2},
        color=alt.Gradient(
            gradient="linear",
            stops=[alt.GradientStop(color=SURFACE, offset=0), alt.GradientStop(color=ACCENT_SOFT, offset=1)],
            x1=1,
            x2=1,
            y1=1,
            y2=0,
        ),
        interpolate="monotone",
    ).encode(y=y)
    hover = alt.selection_point(fields=["minute"], nearest=True, on="pointerover", clear="pointerout", empty=False)
    rule = (
        base.mark_rule(color=TEXT_MUTED, strokeWidth=1)
        .encode(
            opacity=alt.condition(hover, alt.value(0.6), alt.value(0)),
            tooltip=[
                alt.Tooltip("minute:T", title="Minute (UTC)", format="%H:%M"),
                alt.Tooltip("revenue_clp:Q", title="Revenue (CLP)", format=",.0f"),
            ],
        )
        .add_params(hover)
    )
    point = base.mark_point(filled=True, size=70, color=ACCENT, stroke=SURFACE, strokeWidth=2).encode(
        y=y, opacity=alt.condition(hover, alt.value(1), alt.value(0))
    )
    return style(alt.layer(area, rule, point).properties(height=HEIGHT))


def funnel_frame(window: pd.DataFrame) -> pd.DataFrame:
    """Funnel totals with each step shown as a share of page views (display ratio only)."""
    events = [int(window[c].sum()) for c in FUNNEL]
    views = events[0]
    return pd.DataFrame(
        {
            "step": [FUNNEL_LABELS[c] for c in FUNNEL],
            "events": events,
            "share": [e / views if views else 0.0 for e in events],
        }
    )


def funnel_chart(funnel: pd.DataFrame) -> alt.TopLevelMixin:
    """Horizontal funnel: bars read in step order, labelled with count and share of views."""
    order = [FUNNEL_LABELS[c] for c in FUNNEL]
    base = alt.Chart(funnel).encode(
        y=alt.Y("step:N", sort=order, title=None, axis=alt.Axis(labelFontSize=13, labelColor=TEXT)),
        x=alt.X("events:Q", title=None, axis=None, scale=alt.Scale(domain=[0, max(1, funnel["events"].max()) * 1.3])),
    )
    bars = base.mark_bar(color=ACCENT, cornerRadiusEnd=4, height={"band": 0.62}).encode(
        tooltip=[
            alt.Tooltip("step:N", title="Step"),
            alt.Tooltip("events:Q", title="Events", format=",d"),
            alt.Tooltip("share:Q", title="Share of page views", format=".1%"),
        ]
    )
    labels = (
        base.transform_calculate(label="format(datum.events, ',d') + '  ·  ' + format(datum.share, '.1%')")
        .mark_text(align="left", dx=6, color=TEXT_MUTED)
        .encode(text="label:N")
    )
    return style((bars + labels).properties(height=HEIGHT))


def products_chart(top: pd.DataFrame) -> alt.TopLevelMixin:
    """Top products by units. Units are whole numbers, so axis, labels and tooltip use integer format."""
    ticks = integer_ticks(int(top["units"].max()) if len(top) else 0)
    domain_max = max(ticks[-1], top["units"].max() * LABEL_ROOM if len(top) else 1)
    base = alt.Chart(top).encode(
        y=alt.Y("product_id:N", sort="-x", title=None, axis=alt.Axis(labelColor=TEXT)),
        x=alt.X(
            "units:Q",
            title="Units sold",
            scale=alt.Scale(domain=[0, domain_max], nice=False),
            axis=alt.Axis(format=",d", values=ticks, grid=True),
        ),
    )
    bars = base.mark_bar(color=ACCENT, cornerRadiusEnd=4, height={"band": 0.62}).encode(
        tooltip=[alt.Tooltip("product_id:N", title="Product"), alt.Tooltip("units:Q", title="Units", format=",d")]
    )
    labels = base.mark_text(align="left", dx=6, color=TEXT_MUTED).encode(text=alt.Text("units:Q", format=",d"))
    return style((bars + labels).properties(height=max(HEIGHT, 28 * len(top))))
