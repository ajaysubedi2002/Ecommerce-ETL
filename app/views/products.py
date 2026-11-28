import plotly.graph_objects as go
import streamlit as st
from ui.db import query, scalar_row
from ui.theme import PLOT_CONFIG, ROSE, apply_page_style, hbar_layout, header, money, number, style

apply_page_style()
header("Products & returns", "Product performance and cancellations (returns) · all dates and countries")

k = scalar_row("SELECT products, units_sold, returns_value, return_rate_pct, return_orders FROM analytics.kpi_summary")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Products sold", number(k.products))
c2.metric("Units sold", number(k.units_sold))
c3.metric("Returned value", money(k.returns_value))
c4.metric("Return rate (value)", f"{k.return_rate_pct:.1f}%", help="Returned value / gross revenue")

with st.container(border=True):
    m = query("SELECT month_start, gross_revenue, returns_value FROM analytics.monthly_revenue ORDER BY 1")
    m["rate"] = 100 * m.returns_value / m.gross_revenue
    fig = go.Figure()
    fig.add_bar(x=m.month_start, y=m.returns_value, name="Returned value", marker_color=ROSE, opacity=0.85,
                hovertemplate="%{x|%b %Y}<br>£%{y:,.0f} returned<extra></extra>")
    fig.add_scatter(x=m.month_start, y=m.rate, name="Return rate %", yaxis="y2", mode="lines+markers",
                    line=dict(color="#0F172A", width=2), marker=dict(size=5),
                    hovertemplate="%{x|%b %Y}<br>%{y:.1f}% of revenue<extra></extra>")
    fig.update_layout(yaxis=dict(tickprefix="£", tickformat="~s"),
                      yaxis2=dict(overlaying="y", side="right", showgrid=False, ticksuffix="%", rangemode="tozero"),
                      xaxis=dict(tickformat="%b %y"))
    st.plotly_chart(style(fig, 300, "Returns by month"), width="stretch", config=PLOT_CONFIG)

search = st.text_input("Search products", placeholder="e.g. cake stand, lantern, 85123A",
                       label_visibility="collapsed")
left, right = st.columns([3, 2])
with left, st.container(border=True):
    st.markdown("**Top products**")
    top = query(
        """SELECT revenue_rank, stock_code, initcap(description) AS description, gross_revenue, units_sold,
                  orders, return_rate_pct
           FROM analytics.product_performance
           WHERE (:q = '' OR description ILIKE '%' || :q || '%' OR stock_code ILIKE '%' || :q || '%')
           ORDER BY revenue_rank LIMIT 200""",
        {"q": search.strip()},
    )
    max_rev = float(top.gross_revenue.max()) if not top.empty else 1.0
    st.dataframe(
        top, hide_index=True, width="stretch", height=420,
        column_config={
            "revenue_rank": st.column_config.NumberColumn("#", format="%d", width="small"),
            "stock_code": st.column_config.TextColumn("Code", width="small"),
            "description": st.column_config.TextColumn("Product", width="medium"),
            "gross_revenue": st.column_config.ProgressColumn("Revenue", format="£%.0f", min_value=0,
                                                             max_value=max_rev),
            "units_sold": st.column_config.NumberColumn("Units", format="%d"),
            "orders": st.column_config.NumberColumn("Orders", format="%d"),
            "return_rate_pct": st.column_config.NumberColumn("Return %", format="%.1f%%"),
        },
    )

with right, st.container(border=True):
    worst = query(
        """SELECT initcap(description) AS description, returns_value, return_rate_pct
           FROM analytics.product_performance WHERE returns_value > 0
           ORDER BY returns_value DESC LIMIT 10"""
    )
    worst["label"] = worst.description.str.slice(0, 30)
    w = worst.iloc[::-1]
    fig = go.Figure(go.Bar(x=w.returns_value, y=w.label, orientation="h", marker_color=ROSE,
                           text=w.returns_value.map(money), textposition="outside", cliponaxis=False,
                           customdata=w.return_rate_pct,
                           hovertemplate="%{y}<br>£%{x:,.0f} returned (%{customdata:.1f}% of units)"
                                         "<extra></extra>"))
    hbar_layout(fig, worst.returns_value.max(), headroom=1.5)
    st.plotly_chart(style(fig, 452, "Most returned products (by value)"), width="stretch",
                    config=PLOT_CONFIG)
    st.caption("Large single cancellations (e.g. bulk orders reversed) dominate the returned value.")

