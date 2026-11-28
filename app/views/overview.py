import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from ui.db import query, scalar_row
from ui.filters import Filters, sidebar_filters
from ui.theme import (
    INDIGO,
    LIGHT,
    PLOT_CONFIG,
    SEQUENTIAL,
    apply_page_style,
    hbar_layout,
    header,
    money,
    number,
    pct_delta,
    style,
)

apply_page_style()
f = sidebar_filters()

FILTER_SQL = """
    JOIN mart.dim_country c USING (country_key)
    WHERE f.invoice_ts::date BETWEEN :d0 AND :d1 AND c.country_name = ANY(:countries)
"""


def kpis(flt: Filters):
    return scalar_row(
        f"""
        WITH s AS (SELECT sum(line_total) AS gross, count(DISTINCT invoice_no) AS orders,
                          count(DISTINCT customer_key) AS customers
                   FROM mart.fact_sales f {FILTER_SQL}),
             r AS (SELECT coalesce(sum(line_total), 0) AS returns FROM mart.fact_returns f {FILTER_SQL})
        SELECT s.gross, r.returns, s.gross - r.returns AS net, s.orders, s.customers,
               s.gross / nullif(s.orders, 0) AS aov, 100 * r.returns / nullif(s.gross, 0) AS return_rate
        FROM s CROSS JOIN r
        """,
        flt.params,
    )


last_run = scalar_row(
    "SELECT status, finished_at FROM ops.pipeline_runs WHERE status <> 'running' ORDER BY run_id DESC LIMIT 1"
)
run_note = (f"last pipeline run <b>{last_run.status}</b> {last_run.finished_at:%d %b %Y %H:%M} UTC"
            if not last_run.empty else "no pipeline run yet")
header("Sales overview",
       f"{f.start:%d %b %Y} – {f.end:%d %b %Y} · {len(f.countries)} "
       f"{'country' if len(f.countries) == 1 else 'countries'} · {run_note}")

cur, prev = kpis(f), kpis(f.previous())
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Net revenue", money(cur.net), pct_delta(cur.net, prev.net))
c2.metric("Orders", number(cur.orders), pct_delta(cur.orders, prev.orders))
c3.metric("Customers", number(cur.customers), pct_delta(cur.customers, prev.customers))
c4.metric("Avg order value", money(cur.aov, 2), pct_delta(cur.aov, prev.aov))
c5.metric("Return rate", f"{(cur.return_rate or 0):.1f}%",
          None if prev.return_rate is None or cur.return_rate is None
          else f"{float(cur.return_rate) - float(prev.return_rate):+.1f} pts",
          delta_color="inverse")
st.caption("Deltas compare with the previous period of equal length. Revenue in GBP.")

# ---- monthly trend
monthly = query(
    f"""
    WITH s AS (SELECT date_trunc('month', invoice_ts)::date AS month, sum(line_total) AS gross,
                      count(DISTINCT invoice_no) AS orders
               FROM mart.fact_sales f {FILTER_SQL} GROUP BY 1),
         r AS (SELECT date_trunc('month', invoice_ts)::date AS month, sum(line_total) AS returns
               FROM mart.fact_returns f {FILTER_SQL} GROUP BY 1)
    SELECT s.month, s.gross - coalesce(r.returns, 0) AS net, s.orders,
           (SELECT is_partial_month FROM analytics.monthly_revenue m WHERE m.month_start = s.month) AS partial
    FROM s LEFT JOIN r USING (month) ORDER BY 1
    """,
    f.params,
)
with st.container(border=True):
    if monthly.empty:
        st.info("No sales in the selected range.")
    else:
        colors = [LIGHT if p else INDIGO for p in monthly.partial.fillna(False)]
        fig = go.Figure()
        fig.add_bar(x=monthly.month, y=monthly.net, marker_color=colors, name="Net revenue",
                    hovertemplate="%{x|%b %Y}<br>Net revenue £%{y:,.0f}<extra></extra>")
        fig.add_scatter(x=monthly.month, y=monthly.orders, yaxis="y2", name="Orders", mode="lines+markers",
                        line=dict(color="#0F172A", width=2), marker=dict(size=5),
                        hovertemplate="%{x|%b %Y}<br>%{y:,} orders<extra></extra>")
        fig.update_layout(yaxis2=dict(overlaying="y", side="right", showgrid=False, title=None, rangemode="tozero",
                                     tickformat=",.0f"),
                          yaxis=dict(tickprefix="£", tickformat="~s"), xaxis=dict(tickformat="%b %y"))
        style(fig, 340, "Monthly net revenue and orders")
        st.plotly_chart(fig, width="stretch", config=PLOT_CONFIG)
        if monthly.partial.fillna(False).any():
            st.caption("Lighter bar = partial month (data ends 9 Dec 2011).")

left, right = st.columns(2)
with left, st.container(border=True):
    countries = query(
        f"""SELECT c.country_name AS country, sum(f.line_total) AS revenue
            FROM mart.fact_sales f {FILTER_SQL} GROUP BY 1 ORDER BY 2 DESC LIMIT 10""",
        f.params,
    )
    fig = px.bar(countries.iloc[::-1], x="revenue", y="country", orientation="h",
                 color_discrete_sequence=[INDIGO], text=countries.iloc[::-1].revenue.map(money))
    fig.update_traces(textposition="outside", cliponaxis=False,
                      hovertemplate="%{y}<br>£%{x:,.0f}<extra></extra>")
    hbar_layout(fig, countries.revenue.max())
    st.plotly_chart(style(fig, 360, "Top countries by revenue"), width="stretch", config=PLOT_CONFIG)

with right, st.container(border=True):
    products = query(
        """SELECT p.description AS product, sum(f.line_total) AS revenue
            FROM mart.fact_sales f JOIN mart.dim_product p USING (stock_code)
            JOIN mart.dim_country c USING (country_key)
            WHERE f.invoice_ts::date BETWEEN :d0 AND :d1 AND c.country_name = ANY(:countries)
            GROUP BY 1 ORDER BY 2 DESC LIMIT 10""",
        f.params,
    )
    products["label"] = products["product"].str.title().str.slice(0, 34)
    fig = px.bar(products.iloc[::-1], x="revenue", y="label", orientation="h",
                 color_discrete_sequence=["#06B6D4"], text=products.iloc[::-1].revenue.map(money))
    fig.update_traces(textposition="outside", cliponaxis=False,
                      hovertemplate="%{y}<br>£%{x:,.0f}<extra></extra>")
    hbar_layout(fig, products.revenue.max())
    st.plotly_chart(style(fig, 360, "Top products by revenue"), width="stretch", config=PLOT_CONFIG)

left, right = st.columns([3, 2])
with left, st.container(border=True):
    heat = query(
        f"""SELECT extract(isodow FROM invoice_ts)::int AS dow, extract(hour FROM invoice_ts)::int AS hour,
                   count(DISTINCT invoice_no) AS orders
            FROM mart.fact_sales f {FILTER_SQL} GROUP BY 1, 2""",
        f.params,
    )
    if not heat.empty:
        days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        grid = heat.pivot_table(index="dow", columns="hour", values="orders", fill_value=0)
        grid = grid.reindex(index=range(1, 8), fill_value=0)
        fig = px.imshow(grid.values, x=[f"{h:02d}:00" for h in grid.columns], y=days, aspect="auto",
                        color_continuous_scale=SEQUENTIAL)
        fig.update_traces(hovertemplate="%{y} %{x}<br>%{z:,} orders<extra></extra>", xgap=2, ygap=2)
        fig.update_layout(coloraxis_showscale=False)
        st.plotly_chart(style(fig, 300, "When customers order (orders by weekday and hour)"),
                        width="stretch", config=PLOT_CONFIG)
        st.caption("The store records no Saturday trading.")

with right, st.container(border=True):
    newc = query(
        f"""WITH firsts AS (
                SELECT customer_key, min(invoice_ts) AS first_ts FROM mart.fact_sales GROUP BY 1)
            SELECT date_trunc('month', f.invoice_ts)::date AS month,
                   count(DISTINCT f.customer_key) FILTER (WHERE date_trunc('month', fi.first_ts)
                        = date_trunc('month', f.invoice_ts)) AS new,
                   count(DISTINCT f.customer_key) FILTER (WHERE date_trunc('month', fi.first_ts)
                        < date_trunc('month', f.invoice_ts)) AS returning
            FROM mart.fact_sales f JOIN firsts fi USING (customer_key) {FILTER_SQL}
            GROUP BY 1 ORDER BY 1""",
        f.params,
    )
    long = newc.melt(id_vars="month", value_vars=["returning", "new"], var_name="type", value_name="customers")
    long["type"] = long["type"].str.title()
    fig = px.bar(long, x="month", y="customers", color="type", barmode="stack",
                 color_discrete_map={"New": "#06B6D4", "Returning": INDIGO})
    fig.update_xaxes(tickformat="%b %y")
    fig.update_traces(hovertemplate="%{x|%b %Y}<br>%{y:,} customers<extra></extra>")
    st.plotly_chart(style(fig, 300, "New vs returning customers"), width="stretch", config=PLOT_CONFIG)
