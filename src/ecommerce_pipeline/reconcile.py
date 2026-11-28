"""RECONCILE: prove numbers survive every hop (source -> staging -> mart -> analytics).

If any pair differs by more than the tolerance the run is marked failed,
so dashboards never silently show numbers that don't add up.
"""

from __future__ import annotations

import logging

import psycopg

from ecommerce_pipeline.audit import DQCheck

log = logging.getLogger(__name__)

TOLERANCE = 0.01

# (name, left SQL, right SQL): left must equal right
SQL_PAIRS: list[tuple[str, str, str]] = [
    ("sales rows: staging = fact_sales",
     "SELECT count(*) FROM staging.sales", "SELECT count(*) FROM mart.fact_sales"),
    ("sales revenue: staging = fact_sales",
     "SELECT coalesce(sum(line_total), 0) FROM staging.sales",
     "SELECT coalesce(sum(line_total), 0) FROM mart.fact_sales"),
    ("returns rows: staging = fact_returns",
     "SELECT count(*) FROM staging.returns", "SELECT count(*) FROM mart.fact_returns"),
    ("returns value: staging = fact_returns",
     "SELECT coalesce(sum(line_total), 0) FROM staging.returns",
     "SELECT coalesce(sum(line_total), 0) FROM mart.fact_returns"),
    ("revenue: fact_sales = monthly_revenue",
     "SELECT coalesce(sum(line_total), 0) FROM mart.fact_sales",
     "SELECT coalesce(sum(gross_revenue), 0) FROM analytics.monthly_revenue"),
    ("revenue: fact_sales = country_revenue",
     "SELECT coalesce(sum(line_total), 0) FROM mart.fact_sales",
     "SELECT coalesce(sum(gross_revenue), 0) FROM analytics.country_revenue"),
    ("revenue: fact_sales = kpi_summary",
     "SELECT coalesce(sum(line_total), 0) FROM mart.fact_sales",
     "SELECT gross_revenue FROM analytics.kpi_summary"),
    ("customers: dim_customer (buyers) = rfm_segments",
     "SELECT count(*) FROM mart.dim_customer WHERE total_orders > 0",
     "SELECT count(*) FROM analytics.rfm_segments"),
]


def _scalar(conn: psycopg.Connection, query: str) -> float:
    row = conn.execute(query).fetchone()
    return float(row[0] or 0) if row else 0.0


def _check(name: str, observed: float, expected: float) -> DQCheck:
    ok = abs(observed - expected) <= TOLERANCE
    return DQCheck("reconcile", name, "pass" if ok else "fail", observed=round(observed, 3),
                   expected=round(expected, 3),
                   details=None if ok else f"difference {observed - expected:,.3f}")


def reconcile(conn: psycopg.Connection, source_totals: dict[str, float]) -> list[DQCheck]:
    checks = [
        _check("sales revenue: validated source = staging",
               _scalar(conn, "SELECT coalesce(sum(line_total), 0) FROM staging.sales"),
               source_totals["sales_revenue"]),
        _check("returns value: validated source = staging",
               _scalar(conn, "SELECT coalesce(sum(line_total), 0) FROM staging.returns"),
               source_totals["returns_value"]),
    ]
    checks += [_check(name, _scalar(conn, right), _scalar(conn, left)) for name, left, right in SQL_PAIRS]
    failed = [c for c in checks if c.failed]
    log.info("reconcile: %d/%d checks passed", len(checks) - len(failed), len(checks))
    for c in failed:
        log.error("reconcile FAILED: %s (observed %s, expected %s)", c.name, c.observed, c.expected)
    return checks
