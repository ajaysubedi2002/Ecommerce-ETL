"""Read-only data access. The dashboard connects as the least-privilege analyst role."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import URL, create_engine, text
from sqlalchemy.engine import Engine

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


@st.cache_resource
def engine() -> Engine:
    url = URL.create(
        "postgresql+psycopg",
        username=os.getenv("ANALYST_USER", "analyst"),
        password=os.getenv("ANALYST_PASSWORD"),
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5433")),
        database=os.getenv("DB_NAME", "ecommerce_analytics"),
    )
    return create_engine(url, pool_pre_ping=True)


@st.cache_data(ttl=300, show_spinner=False)
def query(sql: str, params: dict | None = None) -> pd.DataFrame:
    with engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params or {})


def scalar_row(sql: str, params: dict | None = None) -> pd.Series:
    df = query(sql, params)
    return df.iloc[0] if not df.empty else pd.Series(dtype=object)
