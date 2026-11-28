"""LOAD: write validated rows to staging and rejects to quarantine in ONE transaction.

staging.sales / staging.returns are synced to the latest source file:
  * new lines are inserted, changed lines updated (INSERT … ON CONFLICT),
  * lines no longer in the source are deleted,
so re-running the same file is a no-op (idempotent) and staging always
mirrors the current source exactly; quarantine likewise holds only the latest
rejects. If anything fails, nothing is committed.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass

import pandas as pd
import psycopg

from ecommerce_pipeline.validate import CLEAN_COLUMNS, ValidationResult

log = logging.getLogger(__name__)

REJECT_COLUMNS = ["raw_row_num", "rule_name", "reason", "invoice_no", "stock_code", "description",
                  "quantity", "invoice_date", "unit_price", "customer_key", "country"]


@dataclass(frozen=True)
class SyncStats:
    table: str
    rows: int
    upserted: int
    deleted: int


def _copy_csv(cur: psycopg.Cursor, table: str, df: pd.DataFrame, columns: list[str]) -> None:
    buf = io.StringIO()
    df[columns].to_csv(buf, index=False, header=False, float_format="%.3f",
                       date_format="%Y-%m-%d %H:%M:%S")
    buf.seek(0)
    with cur.copy(f"COPY {table} ({', '.join(columns)}) FROM STDIN WITH (FORMAT csv)") as copy:
        while chunk := buf.read(1 << 20):
            copy.write(chunk)


def _sync(cur: psycopg.Cursor, target: str, df: pd.DataFrame, run_id: int) -> SyncStats:
    cols = ", ".join(CLEAN_COLUMNS)
    non_key = [c for c in CLEAN_COLUMNS if c != "line_key"]
    cur.execute(f"CREATE TEMP TABLE tmp_load ON COMMIT DROP AS SELECT {cols} FROM {target} WITH NO DATA")
    _copy_csv(cur, "tmp_load", df, CLEAN_COLUMNS)
    cur.execute("ALTER TABLE tmp_load ADD PRIMARY KEY (line_key)")

    set_clause = ", ".join(f"{c} = EXCLUDED.{c}" for c in non_key)
    changed = " OR ".join(f"t.{c} IS DISTINCT FROM EXCLUDED.{c}" for c in non_key)
    cur.execute(
        f"INSERT INTO {target} AS t ({cols}, _run_id) SELECT {cols}, %s FROM tmp_load "
        f"ON CONFLICT (line_key) DO UPDATE SET {set_clause}, _run_id = EXCLUDED._run_id, _loaded_at = now() "
        f"WHERE {changed}",
        (run_id,),
    )
    upserted = cur.rowcount
    cur.execute(
        f"DELETE FROM {target} t WHERE NOT EXISTS (SELECT 1 FROM tmp_load s WHERE s.line_key = t.line_key)"
    )
    deleted = cur.rowcount
    cur.execute("DROP TABLE tmp_load")
    return SyncStats(target, len(df), upserted, deleted)


def load(conn: psycopg.Connection, result: ValidationResult, run_id: int, source_file: str) -> list[SyncStats]:
    with conn.transaction(), conn.cursor() as cur:
        stats = [
            _sync(cur, "staging.sales", result.sales, run_id),
            _sync(cur, "staging.returns", result.returns, run_id),
        ]
        # quarantine mirrors the latest load, exactly like staging
        cur.execute("DELETE FROM quarantine.rejected_rows")
        rejected = result.rejected.assign(run_id=run_id, source_file=source_file)
        _copy_csv(cur, "quarantine.rejected_rows", rejected, ["run_id", "source_file", *REJECT_COLUMNS])
    for s in stats:
        log.info("load: %-16s %8s rows | %8s inserted/changed | %6s deleted",
                 s.table, f"{s.rows:,}", f"{s.upserted:,}", f"{s.deleted:,}")
    log.info("load: quarantine.rejected_rows %s rows", f"{len(result.rejected):,}")
    return stats
