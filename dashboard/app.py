"""Live clickstream dashboard (Streamlit). Reads aggregates only; refreshes every 5 s."""

from __future__ import annotations

from datetime import UTC, datetime

import streamlit as st
from botocore.exceptions import BotoCoreError, ClientError

import charts
import data

st.set_page_config(page_title="clickstream-live", page_icon="📈", layout="wide")

# Presentation-only CSS: tighter header, card-style KPI tiles and section titles.
st.markdown(
    """
    <style>
      .block-container {padding-top: 2rem; padding-bottom: 2rem; max-width: 1400px;}
      [data-testid="stMetricLabel"] p {font-size: 0.85rem; color: #9c9c9c;}
      [data-testid="stMetricValue"] {font-size: 2rem; font-weight: 600; font-variant-numeric: tabular-nums;}
      .section-title {font-size: 1.05rem; font-weight: 600; margin: 0 0 0.1rem 0; color: #efefef;}
      .section-sub {font-size: 0.85rem; color: #9c9c9c; margin: 0 0 0.6rem 0;}
      .live-pill {display: inline-flex; align-items: center; gap: 0.45rem; padding: 0.25rem 0.7rem;
                  border-radius: 999px; background: #1f1f1f; border: 1px solid #2b2b2b;
                  font-size: 0.8rem; color: #9c9c9c; float: right;}
      .live-dot {width: 8px; height: 8px; border-radius: 50%; background: #0aac23;}
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("clickstream-live")
st.caption("Kinesis → Lambda (data quality gate) → DynamoDB · refreshes every 5 s · times in UTC")


def pct(num: float, den: float) -> str:
    return f"{num / den:.1%}" if den else "–"


def section(title: str, subtitle: str) -> None:
    st.markdown(f'<p class="section-title">{title}</p><p class="section-sub">{subtitle}</p>', unsafe_allow_html=True)


def kpi(column: st.delta_generator.DeltaGenerator, label: str, value: str, help_text: str) -> None:
    with column.container(border=True):
        st.metric(label, value, help=help_text)


@st.fragment(run_every="5s")
def live() -> None:
    try:
        df = data.last_n_minutes(31)
        top = data.top_products(10)
        quarantined = data.quarantined_last_hour()
    except (BotoCoreError, ClientError) as exc:
        st.info(f"Waiting for the pipeline (run `make deploy-local`): {type(exc).__name__}")
        return

    st.markdown(
        f'<span class="live-pill"><span class="live-dot"></span>Live · updated {datetime.now(UTC):%H:%M:%S} UTC</span>',
        unsafe_allow_html=True,
    )

    # The current minute is still filling up, so KPIs use the last full minute.
    window, last = df.iloc[:-1], df.iloc[-2]
    events_last = sum(last[c] for c in charts.FUNNEL)
    k1, k2, k3, k4 = st.columns(4)
    kpi(k1, "Revenue, last full minute", f"CLP {last['revenue_clp']:,.0f}", "Sum of purchase amounts in CLP")
    kpi(k2, "Events, last full minute", f"{events_last:,.0f}", "All four funnel events")
    kpi(
        k3,
        "View → purchase, last 30 min",
        pct(window["purchase"].sum(), window["page_view"].sum()),
        "Purchases divided by page views",
    )
    kpi(k4, "Quarantined events, last hour", f"{quarantined:,}", "Records the Lambda sent to the S3 quarantine")

    left, right = st.columns(2, gap="medium")
    with left, st.container(border=True):
        section("Revenue per minute", "Last 30 minutes · CLP")
        st.altair_chart(charts.revenue_chart(window), use_container_width=True)
    with right, st.container(border=True):
        section("Conversion funnel", "Last 30 minutes · events and share of page views")
        st.altair_chart(charts.funnel_chart(charts.funnel_frame(window)), use_container_width=True)

    with st.container(border=True):
        section("Top 10 products", "Units sold since deploy")
        st.altair_chart(charts.products_chart(top), use_container_width=True)


live()
