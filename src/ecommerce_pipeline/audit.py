"""Run audit: ops.pipeline_runs (one row per run) and ops.dq_results (one row per check)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import psycopg


@dataclass(frozen=True)
class DQCheck:
    step: str
    name: str
    status: str  # pass | warn | fail
    observed: float | None = None
    expected: float | None = None
    details: str | None = None

    @property
    def failed(self) -> bool:
        return self.status == "fail"


def start_run(conn: psycopg.Connection, source_file: str, triggered_by: str) -> int:
    row = conn.execute(
        "INSERT INTO ops.pipeline_runs (status, source_file, triggered_by) "
        "VALUES ('running', %s, %s) RETURNING run_id",
        (source_file, triggered_by),
    ).fetchone()
    return int(row[0])


def update_counts(conn: psycopg.Connection, run_id: int, **counts: int) -> None:
    cols = [c for c in ("rows_raw", "rows_sales", "rows_returns", "rows_rejected") if c in counts]
    if not cols:
        return
    assignments = ", ".join(f"{c} = %s" for c in cols)
    conn.execute(
        f"UPDATE ops.pipeline_runs SET {assignments} WHERE run_id = %s",
        [counts[c] for c in cols] + [run_id],
    )


def finish_run(
    conn: psycopg.Connection,
    run_id: int,
    status: str,
    failed_step: str | None = None,
    error: str | None = None,
) -> None:
    conn.execute(
        "UPDATE ops.pipeline_runs SET status = %s, finished_at = now(), failed_step = %s, error = %s "
        "WHERE run_id = %s",
        (status, failed_step, (error or None) and error[:2000], run_id),
    )


def record_checks(conn: psycopg.Connection, run_id: int, checks: Iterable[DQCheck]) -> None:
    rows = [(run_id, c.step, c.name, c.status, c.observed, c.expected, c.details) for c in checks]
    if not rows:
        return
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO ops.dq_results (run_id, step, check_name, status, observed, expected, details) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            rows,
        )
