"""Visual language: palette, Plotly styling, number formatting and small layout helpers."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

INDIGO = "#4F46E5"
CYAN = "#06B6D4"
EMERALD = "#10B981"
AMBER = "#F59E0B"
ROSE = "#F43F5E"
VIOLET = "#8B5CF6"
SLATE = "#64748B"
LIGHT = "#C7D2FE"
PALETTE = [INDIGO, CYAN, EMERALD, AMBER, ROSE, VIOLET, SLATE]
SEQUENTIAL = ["#EEF2FF", "#C7D2FE", "#818CF8", "#4F46E5", "#312E81"]

CSS = """
<style>
  .block-container {padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1320px;}
  h1 {font-weight: 700; letter-spacing: -0.02em; font-size: 1.9rem !important;}
  h3 {font-weight: 600; letter-spacing: -0.01em;}
  [data-testid="stMetric"] {background: #FFFFFF; border: 1px solid #E6E8F0; border-radius: 12px;
      padding: 14px 16px; box-shadow: 0 1px 2px rgba(15,23,42,0.04);}
  [data-testid="stMetricLabel"] p {font-size: 0.8rem; color: #64748B; font-weight: 500;}
  [data-testid="stMetricValue"] {font-size: 1.55rem; font-weight: 650; color: #0F172A;}
  [data-testid="stSidebar"] {border-right: 1px solid #E6E8F0;}
  .subtle {color: #64748B; font-size: 0.86rem; margin-top: -0.6rem; margin-bottom: 1.2rem;}
  .pill {display:inline-block; padding: 2px 10px; border-radius: 999px; font-size: 0.78rem; font-weight: 600;}
  .pill.ok {background:#DCFCE7; color:#166534;} .pill.bad {background:#FFE4E6; color:#9F1239;}
  .pill.run {background:#E0E7FF; color:#3730A3;}
</style>
"""


def apply_page_style() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def header(title: str, subtitle: str) -> None:
    st.title(title)
    st.markdown(f'<div class="subtle">{subtitle}</div>', unsafe_allow_html=True)


def money(v: float | None, decimals: int = 0) -> str:
    if v is None:
        return "–"
    v = float(v)
    if abs(v) >= 1_000_000:
        return f"£{v / 1_000_000:.2f}M"
    if abs(v) >= 10_000:
        return f"£{v / 1_000:.1f}K"
    return f"£{v:,.{decimals}f}"


def number(v: float | None) -> str:
    return "–" if v is None else f"{float(v):,.0f}"


def pct_delta(current: float | None, previous: float | None) -> str | None:
    if not previous or current is None:
        return None
    return f"{(float(current) - float(previous)) / float(previous) * 100:+.1f}%"


def style(fig: go.Figure, height: int = 330, title: str | None = None) -> go.Figure:
    fig.update_layout(
        template="plotly_white",
        height=height,
        title=dict(text=title, x=0, xanchor="left", font=dict(size=14, color="#0F172A")) if title else None,
        margin=dict(l=6, r=6, t=46 if title else 10, b=6),
        font=dict(family="Inter, -apple-system, Segoe UI, sans-serif", size=12, color="#334155"),
        colorway=PALETTE,
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1, title=None),
        hoverlabel=dict(bgcolor="white", font_size=12),
        bargap=0.25,
    )
    fig.update_xaxes(showgrid=False, linecolor="#E2E8F0", title=None)
    fig.update_yaxes(gridcolor="#EEF0F4", zeroline=False, title=None)
    return fig


PLOT_CONFIG = {"displayModeBar": False}


def hbar_layout(fig: go.Figure, max_value: float, headroom: float = 1.28) -> go.Figure:
    """Horizontal bars: largest on top, room on the right for outside value labels."""
    fig.update_yaxes(categoryorder="total ascending")
    fig.update_xaxes(range=[0, float(max_value or 1) * headroom], showticklabels=False, showgrid=False)
    return fig


def table_height(rows: int, row_px: int = 35, max_px: int = 460) -> int:
    return min(row_px * (rows + 1) + 4, max_px)
