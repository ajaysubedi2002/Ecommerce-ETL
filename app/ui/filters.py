"""Sidebar filters shared by the Overview page."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import streamlit as st

from ui.db import query


@dataclass(frozen=True)
class Filters:
    start: date
    end: date
    countries: list[str]

    @property
    def params(self) -> dict:
        return {"d0": self.start, "d1": self.end, "countries": self.countries}

    def previous(self) -> Filters:
        span = (self.end - self.start).days + 1
        return Filters(self.start - timedelta(days=span), self.start - timedelta(days=1), self.countries)


def sidebar_filters() -> Filters:
    bounds = query("SELECT first_date, last_date FROM analytics.kpi_summary").iloc[0]
    countries = query("SELECT country_name FROM analytics.country_revenue ORDER BY gross_revenue DESC")[
        "country_name"
    ].tolist()

    st.sidebar.markdown("### Filters")
    picked = st.sidebar.date_input(
        "Date range", value=(bounds.first_date, bounds.last_date),
        min_value=bounds.first_date, max_value=bounds.last_date, format="DD/MM/YYYY",
    )
    start, end = (picked if isinstance(picked, tuple) and len(picked) == 2
                  else (bounds.first_date, bounds.last_date))
    scope = st.sidebar.radio("Market", ["All countries", "United Kingdom", "International", "Custom"],
                             horizontal=False)
    if scope == "United Kingdom":
        chosen = ["United Kingdom"]
    elif scope == "International":
        chosen = [c for c in countries if c != "United Kingdom"]
    elif scope == "Custom":
        chosen = st.sidebar.multiselect("Countries", countries, default=countries[:5]) or countries
    else:
        chosen = countries
    return Filters(start, end, chosen)
