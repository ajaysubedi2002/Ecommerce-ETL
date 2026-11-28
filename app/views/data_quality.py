import pandas as pd
import plotly.express as px
import streamlit as st
from ui.db import query
from ui.theme import (
    AMBER,
    EMERALD,
    INDIGO,
    PLOT_CONFIG,
    ROSE,
    apply_page_style,
    hbar_layout,
    header,
    number,
    style,
)

apply_page_style()

runs = query(
    """SELECT run_id, status, started_at, finished_at, source_file, triggered_by,
              extract(epoch FROM finished_at - started_at) AS seconds,
              rows_raw, rows_sales, rows_returns, rows_rejected, failed_step, error
       FROM ops.pipeline_runs ORDER BY run_id DESC LIMIT 50"""
)
header("Pipeline & data quality",
       "Run audit (ops.pipeline_runs), check results (ops.dq_results) and quarantined rows")

if runs.empty:
    st.info("No pipeline runs yet. Run `make etl`.")
    st.stop()

last = runs.iloc[0]
pill = {"success": "ok", "failed": "bad"}.get(last.status, "run")
st.markdown(
    f"**Latest run #{last.run_id}** &nbsp; <span class='pill {pill}'>{last.status.upper()}</span> &nbsp; "
    f"<span style='color:#64748B'>{last.source_file} · triggered by {last.triggered_by} · "
    f"{last.started_at:%d %b %Y %H:%M} UTC</span>",
    unsafe_allow_html=True,
)
if last.status == "failed":
    st.error(f"Failed at **{last.failed_step}**: {last.error}")

raw = float(last.rows_raw or 0)
accepted = float((last.rows_sales or 0) + (last.rows_returns or 0))
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Raw rows", number(last.rows_raw))
c2.metric("Sales lines", number(last.rows_sales))
c3.metric("Return lines", number(last.rows_returns))
c4.metric(f"Quarantined · {100 * float(last.rows_rejected or 0) / raw:.1f}% of raw" if raw else "Quarantined",
          number(last.rows_rejected))
c5.metric("Duration", f"{last.seconds:.1f}s" if pd.notna(last.seconds) else "running")

checks = query(
    """SELECT step, check_name, status, observed, expected, details
       FROM ops.dq_results WHERE run_id = :r ORDER BY id""",
    {"r": int(last.run_id)},
)
counts = checks.status.value_counts()
st.markdown(
    f"<span class='pill ok'>{counts.get('pass', 0)} passed</span> &nbsp;"
    f"<span class='pill run'>{counts.get('warn', 0)} warnings</span> &nbsp;"
    f"<span class='pill bad'>{counts.get('fail', 0)} failed</span> &nbsp;"
    f"<span style='color:#64748B;font-size:0.85rem'>Warnings = rows quarantined by a rule "
    f"(expected); failures stop the run.</span>",
    unsafe_allow_html=True,
)

left, right = st.columns([3, 2])
with left, st.container(border=True):
    st.markdown("**Checks in the latest run**")
    icon = {"pass": "✅ pass", "warn": "⚠️ warn", "fail": "❌ fail"}
    view = checks.assign(status=checks.status.map(icon))
    st.dataframe(
        view, hide_index=True, width="stretch", height=520,
        column_config={
            "step": st.column_config.TextColumn("Step", width="small"),
            "check_name": "Check",
            "status": st.column_config.TextColumn("Status", width="small"),
            "observed": st.column_config.NumberColumn("Observed", format="localized"),
            "expected": st.column_config.NumberColumn("Expected", format="localized"),
            "details": "Details",
        },
    )

with right, st.container(border=True):
    rej = query(
        """SELECT rule_name, reason, count(*) AS rows_rejected FROM quarantine.rejected_rows
           GROUP BY 1, 2 ORDER BY 3 DESC"""
    )
    rej["rule"] = rej.rule_name.str.replace("_", " ").str.capitalize()
    fig = px.bar(rej.iloc[::-1], x="rows_rejected", y="rule", orientation="h",
                 color_discrete_sequence=[AMBER], text=rej.iloc[::-1].rows_rejected.map("{:,}".format),
                 custom_data=["reason"])
    fig.update_traces(textposition="outside", cliponaxis=False,
                      hovertemplate="%{y}: %{x:,} rows<br>%{customdata[0]}<extra></extra>")
    hbar_layout(fig, rej.rows_rejected.max(), headroom=1.35)
    st.plotly_chart(style(fig, 250, "Quarantined rows by rule"), width="stretch", config=PLOT_CONFIG)
    accepted_pct = 100 * accepted / raw if raw else 0
    st.progress(min(accepted_pct / 100, 1.0), text=f"{accepted_pct:.1f}% of raw rows accepted into staging")
    st.caption("Most rejects are lines without a CustomerID; the source data has no owner for them.")

with st.container(border=True):
    hist = runs.sort_values("run_id")
    hist["outcome"] = hist.status.str.title()
    fig = px.scatter(hist, x="started_at", y="seconds", color="outcome", size_max=10,
                     color_discrete_map={"Success": EMERALD, "Failed": ROSE, "Running": INDIGO},
                     hover_data={"run_id": True, "rows_raw": ":,", "source_file": True})
    fig.update_traces(marker=dict(size=11, line=dict(width=1, color="white")))
    st.plotly_chart(style(fig, 240, "Run history (duration in seconds)"), width="stretch",
                    config=PLOT_CONFIG)

with st.expander("Sample of quarantined rows (customer IDs are hashed)"):
    sample = query(
        """SELECT rule_name, invoice_no, stock_code, description, quantity, unit_price, invoice_date,
                  customer_key, country
           FROM quarantine.rejected_rows ORDER BY random() LIMIT 25"""
    )
    st.dataframe(sample, hide_index=True, width="stretch")
