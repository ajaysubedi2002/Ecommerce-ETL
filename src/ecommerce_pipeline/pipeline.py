"""Pipeline runner: extract -> validate -> load -> dbt build/test -> reconcile.

Every run is audited in ops.pipeline_runs and every check in ops.dq_results.
A failing data-quality gate stops the run before bad data reaches staging,
marks the run 'failed' and raises a CRITICAL alert (logs/alerts.log).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

import psycopg

from ecommerce_pipeline import audit, db
from ecommerce_pipeline.audit import DQCheck
from ecommerce_pipeline.config import get_settings
from ecommerce_pipeline.dbt_runner import run_dbt
from ecommerce_pipeline.extract import extract, read_raw
from ecommerce_pipeline.load import load
from ecommerce_pipeline.reconcile import reconcile
from ecommerce_pipeline.validate import ValidationResult, validate

log = logging.getLogger("ecommerce_pipeline.pipeline")
T = TypeVar("T")


class PipelineError(RuntimeError):
    """A step failed its data-quality gate."""


def with_retry(fn: Callable[[], T], step: str, attempts: int = 3, delay: float = 2.0) -> T:
    """Retry transient database errors (connection drops, timeouts) with backoff."""
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except psycopg.OperationalError as exc:
            if attempt == attempts:
                raise
            log.warning("%s: transient DB error (%s), retry %d/%d in %.0fs",
                        step, exc.__class__.__name__, attempt, attempts - 1, delay)
            time.sleep(delay)
            delay *= 2
    raise AssertionError("unreachable")


def _gate(checks: list[DQCheck], step: str) -> None:
    failed = [c for c in checks if c.failed]
    if failed:
        names = ", ".join(c.name for c in failed[:5])
        raise PipelineError(f"{len(failed)} {step} check(s) failed: {names}")


def run(source: str | Path | None = None, *, skip_dbt: bool = False, triggered_by: str = "cli") -> int:
    s = get_settings()
    src = Path(source) if source else s.source_file
    started = time.perf_counter()

    with db.connect(s, autocommit=True) as ops_conn:
        db.init_database(ops_conn, s)
        run_id = audit.start_run(ops_conn, src.name, triggered_by)
        log.info("run %d started | source=%s | triggered_by=%s", run_id, src.name, triggered_by)
        step = "extract"
        try:
            def _extract() -> int:
                with db.connect(s) as conn:
                    return extract(conn, src, run_id, s.source_encoding)

            rows_raw = with_retry(_extract, "extract")
            audit.update_counts(ops_conn, run_id, rows_raw=rows_raw)

            step = "validate"
            with db.connect(s) as conn:
                result: ValidationResult = validate(read_raw(conn), s.pii_salt, s.max_reject_ratio)
            audit.record_checks(ops_conn, run_id, result.checks)
            audit.update_counts(ops_conn, run_id, rows_sales=len(result.sales),
                                rows_returns=len(result.returns), rows_rejected=len(result.rejected))
            _gate(result.checks, "validation")

            step = "load"

            def _load() -> None:
                with db.connect(s) as conn:
                    load(conn, result, run_id, src.name)

            with_retry(_load, "load")

            if skip_dbt:
                log.warning("dbt + reconcile skipped (--skip-dbt)")
            else:
                step = "dbt"
                dbt_checks = run_dbt(("build",))
                audit.record_checks(ops_conn, run_id, dbt_checks)
                _gate(dbt_checks, "dbt")

                step = "reconcile"
                totals = {"sales_revenue": float(result.sales["line_total"].sum()),
                          "returns_value": float(result.returns["line_total"].sum())}
                rec_checks = reconcile(ops_conn, totals)
                audit.record_checks(ops_conn, run_id, rec_checks)
                _gate(rec_checks, "reconciliation")

            audit.finish_run(ops_conn, run_id, "success")
            log.info("run %d SUCCESS in %.1fs", run_id, time.perf_counter() - started)
            return 0

        except Exception as exc:  # noqa: BLE001 - every failure must be audited
            audit.finish_run(ops_conn, run_id, "failed", failed_step=step, error=f"{type(exc).__name__}: {exc}")
            log.critical("ALERT run %d FAILED at step '%s': %s", run_id, step, exc)
            return 1


def status(limit: int = 5) -> None:
    s = get_settings()
    with db.connect(s, autocommit=True) as conn:
        runs = conn.execute(
            "SELECT run_id, status, started_at, round(extract(epoch FROM finished_at - started_at)::numeric, 1), "
            "rows_raw, rows_sales, rows_returns, rows_rejected, failed_step "
            "FROM ops.pipeline_runs ORDER BY run_id DESC LIMIT %s",
            (limit,),
        ).fetchall()
    print(f"{'run':>4} {'status':8} {'started':19} {'secs':>6} {'raw':>8} {'sales':>8} {'returns':>8} "
          f"{'rejected':>8}  failed_step")
    for r in runs:
        print(f"{r[0]:>4} {r[1]:8} {r[2]:%Y-%m-%d %H:%M:%S} {r[3] or '':>6} {r[4] or 0:>8,} {r[5] or 0:>8,} "
              f"{r[6] or 0:>8,} {r[7] or 0:>8,}  {r[8] or ''}")
