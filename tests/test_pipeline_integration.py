"""End-to-end tests on the committed sample file (needs PostgreSQL; skipped otherwise)."""

from __future__ import annotations

import psycopg
import pytest

from ecommerce_pipeline import db
from ecommerce_pipeline.config import ROOT, get_settings
from ecommerce_pipeline.pipeline import run

pytestmark = pytest.mark.integration
SAMPLE = ROOT / "data" / "sample" / "online_retail_sample.csv"


def one(conn, query, params=None):
    return conn.execute(query, params).fetchone()[0]


def last_run(conn):
    return conn.execute(
        "SELECT run_id, status, failed_step, rows_raw, rows_sales, rows_returns, rows_rejected "
        "FROM ops.pipeline_runs ORDER BY run_id DESC LIMIT 1"
    ).fetchone()


def test_full_run_succeeds_and_reconciles(test_db):
    assert run(SAMPLE, triggered_by="pytest") == 0
    with db.connect(test_db, autocommit=True) as conn:
        _, status, _, raw, sales, returns, rejected = last_run(conn)
        assert status == "success"
        assert raw == 10_066 and sales + returns + rejected == raw
        # every reconciliation and dbt test passed
        assert one(conn, "SELECT count(*) FROM ops.dq_results WHERE status = 'fail'") == 0
        assert one(conn, "SELECT count(*) FROM ops.dq_results WHERE step = 'reconcile'") >= 10
        # warehouse matches staging exactly
        assert one(conn, "SELECT count(*) FROM mart.fact_sales") == sales
        # AOV is revenue / distinct invoices (old bug divided by line items)
        aov, expected = conn.execute(
            "SELECT k.avg_order_value, round(sum(f.line_total) / count(DISTINCT f.invoice_no), 2) "
            "FROM analytics.kpi_summary k CROSS JOIN mart.fact_sales f GROUP BY 1"
        ).fetchone()
        assert aov == expected and aov > 100


def test_rerun_is_idempotent(test_db):
    with db.connect(test_db, autocommit=True) as conn:
        before = one(conn, "SELECT max(_loaded_at) FROM staging.sales")
    assert run(SAMPLE, triggered_by="pytest") == 0
    with db.connect(test_db, autocommit=True) as conn:
        assert one(conn, "SELECT max(_loaded_at) FROM staging.sales") == before  # nothing rewritten
        assert one(conn, "SELECT count(*) FROM staging.sales") == last_run(conn)[4]


def test_quality_gate_blocks_bad_load(test_db, monkeypatch):
    with db.connect(test_db, autocommit=True) as conn:
        staged = one(conn, "SELECT count(*) FROM staging.sales")
    monkeypatch.setenv("MAX_REJECT_RATIO", "0.01")  # sample has ~23% rejects -> must fail
    get_settings.cache_clear()
    try:
        assert run(SAMPLE, triggered_by="pytest") == 1
    finally:
        monkeypatch.delenv("MAX_REJECT_RATIO")
        get_settings.cache_clear()
    with db.connect(get_settings(), autocommit=True) as conn:
        _, status, failed_step, *_ = last_run(conn)
        assert (status, failed_step) == ("failed", "validate")
        assert one(conn, "SELECT count(*) FROM staging.sales") == staged  # staging untouched


def test_missing_file_is_audited_as_failure(test_db, tmp_path):
    assert run(tmp_path / "nope.csv", triggered_by="pytest") == 1
    with db.connect(get_settings(), autocommit=True) as conn:
        _, status, failed_step, *_ = last_run(conn)
        assert (status, failed_step) == ("failed", "extract")


def test_analyst_role_is_read_only_and_cannot_see_raw(test_db):
    info = {**test_db.conninfo(), "user": test_db.analyst_user, "password": test_db.analyst_password}
    with psycopg.connect(**info, autocommit=True) as conn:
        assert one(conn, "SELECT count(*) FROM analytics.kpi_summary") == 1
        assert one(conn, "SELECT count(*) FROM ops.pipeline_runs") > 0
        for forbidden in ("SELECT 1 FROM raw.transactions LIMIT 1",
                          "SELECT 1 FROM staging.sales LIMIT 1",
                          "CREATE TABLE analytics.hack (i int)",
                          "DELETE FROM mart.fact_sales"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(forbidden)

