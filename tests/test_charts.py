from __future__ import annotations

from typing import Any

import pandas as pd

from conftest import load

charts = load("dashboard_charts", "dashboard/charts.py")


def _layers(chart: Any) -> list[dict[str, Any]]:
    return chart.to_dict()["layer"]


def test_products_chart_uses_integer_format_everywhere() -> None:
    top = pd.DataFrame({"product_id": ["SKU-002", "SKU-001"], "units": [3, 1]})
    bars, labels = _layers(charts.products_chart(top))
    axis = bars["encoding"]["x"]["axis"]
    assert axis["format"] == ",d"
    assert axis["values"] == [0, 1, 2, 3]
    units_tip = next(t for t in bars["encoding"]["tooltip"] if t["field"] == "units")
    assert units_tip["format"] == ",d"
    assert labels["encoding"]["text"]["format"] == ",d"


def test_integer_ticks_are_whole_and_cover_max() -> None:
    assert charts.integer_ticks(0) == [0, 1]
    assert charts.integer_ticks(3) == [0, 1, 2, 3]
    assert charts.integer_ticks(13) == [0, 5, 10, 15]
    ticks = charts.integer_ticks(1234)
    assert all(isinstance(t, int) for t in ticks) and ticks[-1] >= 1234 and len(ticks) <= 7


def test_funnel_frame_shares_and_order() -> None:
    window = pd.DataFrame({"page_view": [60, 40], "add_to_cart": [10, 10], "checkout": [5, 3], "purchase": [2, 2]})
    funnel = charts.funnel_frame(window)
    assert funnel["step"].tolist() == ["Page view", "Add to cart", "Checkout", "Purchase"]
    assert funnel["events"].tolist() == [100, 20, 8, 4]
    assert funnel["share"].tolist() == [1.0, 0.2, 0.08, 0.04]


def test_funnel_frame_no_views_is_zero_not_error() -> None:
    window = pd.DataFrame({c: [0] for c in charts.FUNNEL})
    assert charts.funnel_frame(window)["share"].tolist() == [0.0] * 4


def test_revenue_chart_has_hover_tooltip() -> None:
    window = pd.DataFrame(
        {"minute": pd.to_datetime(["2026-11-28T19:28", "2026-11-28T19:29"], utc=True), "revenue_clp": [0.0, 5e4]}
    )
    spec = charts.revenue_chart(window).to_dict()
    assert spec["params"] or any("params" in layer for layer in spec["layer"])
    assert any("tooltip" in layer.get("encoding", {}) for layer in spec["layer"])
