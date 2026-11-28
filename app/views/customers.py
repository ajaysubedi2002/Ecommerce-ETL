import plotly.express as px
import streamlit as st
from ui.db import query, scalar_row
from ui.theme import PLOT_CONFIG, SEQUENTIAL, apply_page_style, hbar_layout, header, money, number, style, table_height

apply_page_style()
header("Customers", "RFM segmentation and cohort retention · all dates and countries · customer IDs are hashed")

SEGMENT_COLORS = {
    "Champions": "#4F46E5", "Loyal Customers": "#818CF8", "New & Promising": "#06B6D4",
    "Needs Attention": "#F59E0B", "At Risk": "#F43F5E", "Hibernating": "#94A3B8",
}

k = scalar_row(
    """SELECT count(*) AS customers,
              avg(total_orders) AS avg_orders,
              100.0 * count(*) FILTER (WHERE total_orders > 1) / count(*) AS repeat_rate,
              avg(total_revenue) AS avg_ltv
       FROM mart.dim_customer WHERE total_orders > 0"""
)
champ = scalar_row("SELECT revenue_share_pct FROM analytics.rfm_segment_summary WHERE segment = 'Champions'")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Active customers", number(k.customers))
c2.metric("Repeat-purchase rate", f"{k.repeat_rate:.1f}%")
c3.metric("Avg orders per customer", f"{k.avg_orders:.1f}")
c4.metric("Champions' revenue share", f"{(champ.revenue_share_pct if not champ.empty else 0):.1f}%",
          help="Share of revenue from customers scoring 4-5 on both recency and frequency")

seg = query("SELECT * FROM analytics.rfm_segment_summary ORDER BY revenue DESC")
left, right = st.columns([1, 1])
with left, st.container(border=True):
    fig = px.bar(seg.iloc[::-1], x="revenue", y="segment", orientation="h", color="segment",
                 color_discrete_map=SEGMENT_COLORS, text=seg.iloc[::-1].revenue.map(money),
                 custom_data=["customers", "revenue_share_pct"])
    fig.update_traces(textposition="outside", cliponaxis=False,
                      hovertemplate="%{y}<br>£%{x:,.0f} (%{customdata[1]}% of revenue)"
                                    "<br>%{customdata[0]:,} customers<extra></extra>")
    fig.update_layout(showlegend=False)
    hbar_layout(fig, seg.revenue.max())
    st.plotly_chart(style(fig, 320, "Revenue by RFM segment"), width="stretch", config=PLOT_CONFIG)

with right, st.container(border=True):
    st.markdown("**Segment profile**")
    st.dataframe(
        seg[["segment", "customers", "customer_share_pct", "revenue_share_pct", "avg_recency_days",
             "avg_orders", "avg_monetary"]],
        hide_index=True, width="stretch", height=table_height(len(seg)),
        column_config={
            "segment": "Segment",
            "customers": st.column_config.NumberColumn("Customers", format="%d"),
            "customer_share_pct": st.column_config.ProgressColumn("% customers", min_value=0, max_value=100,
                                                                  format="%.1f%%"),
            "revenue_share_pct": st.column_config.ProgressColumn("% revenue", min_value=0, max_value=100,
                                                                 format="%.1f%%"),
            "avg_recency_days": st.column_config.NumberColumn("Recency (days)", format="%d"),
            "avg_orders": st.column_config.NumberColumn("Orders", format="%.1f"),
            "avg_monetary": st.column_config.NumberColumn("Avg spend", format="£%.0f"),
        },
    )

with st.container(border=True):
    cohort = query(
        "SELECT cohort_month, month_number, retention_pct, cohort_size FROM analytics.cohort_retention "
        "WHERE month_number BETWEEN 0 AND 12 ORDER BY 1, 2"
    )
    grid = cohort.pivot(index="cohort_month", columns="month_number", values="retention_pct")
    sizes = cohort.drop_duplicates("cohort_month").set_index("cohort_month")["cohort_size"]
    labels = [f"{m:%b %Y} · {sizes[m]:,}" for m in grid.index]
    fig = px.imshow(grid.values, x=[f"M{c}" for c in grid.columns], y=labels, aspect="auto",
                    color_continuous_scale=SEQUENTIAL, zmin=0, zmax=60, text_auto=".0f")
    fig.update_traces(hovertemplate="Cohort %{y}<br>%{x}: %{z:.1f}% active<extra></extra>", xgap=2, ygap=2,
                      textfont=dict(size=10))
    fig.update_layout(coloraxis_showscale=False)
    st.plotly_chart(style(fig, 440, "Cohort retention: % of each first-purchase cohort ordering again"),
                    width="stretch", config=PLOT_CONFIG)
    st.caption("Rows: first-purchase month · cohort size. Columns: months since first purchase. "
               "Colour scale capped at 60% so later months stay readable (M0 is always 100%).")

with st.expander("RFM scoring rules"):
    st.markdown(
        "- Each customer gets quintile scores 1–5 for **Recency** (days since last order), "
        "**Frequency** (distinct invoices) and **Monetary** (total spend).\n"
        "- **Champions** R≥4 & F≥4 · **Loyal** R≥3 & F≥3 · **New & Promising** R≥4 & F≤2 · "
        "**At Risk** R≤2 & F≥3 · **Hibernating** R≤2 & F≤2 · everything else **Needs Attention**."
    )
