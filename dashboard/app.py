"""Live clickstream dashboard (Streamlit). Reads aggregates only; refreshes every 5 s."""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st
from botocore.exceptions import BotoCoreError, ClientError

import data

st.set_page_config(page_title="clickstream-live", layout="wide")
st.title("clickstream-live")
st.caption("Kinesis → Lambda (DQ gate) → DynamoDB · refreshes every 5 s · times in UTC")

FUNNEL = ["page_view", "add_to_cart", "checkout", "purchase"]


def pct(num: float, den: float) -> str:
    return f"{num / den:.1%}" if den else "–"


@st.fragment(run_every="5s")
def live() -> None:
    try:
        df = data.last_n_minutes(31)
        top = data.top_products(10)
        quarantined = data.quarantined_last_hour()
    except (BotoCoreError, ClientError) as exc:
        st.info(f"Waiting for the pipeline (run `make deploy-local`): {type(exc).__name__}")
        return

    # The current minute is still filling up, so KPIs use the last full minute.
    window, last = df.iloc[:-1], df.iloc[-2]
    events_last = sum(last[c] for c in FUNNEL)
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Revenue, last full minute (CLP)", f"{last['revenue_clp']:,.0f}")
    k2.metric("Events, last full minute", f"{events_last:,.0f}")
    k3.metric("View → purchase, last 30 min", pct(window["purchase"].sum(), window["page_view"].sum()))
    k4.metric("Quarantined events, last hour", f"{quarantined:,}")

    left, right = st.columns(2)
    with left:
        st.subheader("Revenue per minute, last 30 min (CLP)")
        line = (
            alt.Chart(window)
            .mark_line(point=True)
            .encode(
                x=alt.X("minute:T", title=None, axis=alt.Axis(format="%H:%M")),
                y=alt.Y("revenue_clp:Q", title="CLP", scale=alt.Scale(zero=True)),
                tooltip=[alt.Tooltip("minute:T", format="%H:%M"), alt.Tooltip("revenue_clp:Q", format=",.0f")],
            )
        )
        st.altair_chart(line, use_container_width=True)
    with right:
        st.subheader("Funnel, last 30 min (events)")
        funnel = pd.DataFrame({"step": FUNNEL, "events": [window[c].sum() for c in FUNNEL]})
        bars = (
            alt.Chart(funnel)
            .mark_bar()
            .encode(
                x=alt.X("step:N", sort=FUNNEL, title=None),
                y=alt.Y("events:Q", title="events", scale=alt.Scale(zero=True)),
                tooltip=["step", alt.Tooltip("events:Q", format=",.0f")],
            )
        )
        st.altair_chart(bars, use_container_width=True)

    st.subheader("Top 10 products by units sold (since deploy)")
    products = (
        alt.Chart(top)
        .mark_bar()
        .encode(
            x=alt.X("units:Q", title="units", scale=alt.Scale(zero=True)),
            y=alt.Y("product_id:N", sort="-x", title=None),
            tooltip=["product_id", "units"],
        )
    )
    st.altair_chart(products, use_container_width=True)


live()
