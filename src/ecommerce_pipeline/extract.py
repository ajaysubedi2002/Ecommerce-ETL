"""EXTRACT: bulk-load the source CSV into raw.transactions exactly as received.

Every column lands as TEXT so nothing is coerced or dropped here; typing and
rule checks happen in the validate step, where failures can be reported.
raw.transactions is a snapshot of the latest file (truncated each run).
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
import psycopg

log = logging.getLogger(__name__)

RAW_COLUMNS = (
    "invoice_no", "stock_code", "description", "quantity",
    "invoice_date", "unit_price", "customer_id", "country",
)
EXPECTED_HEADER = [
    "InvoiceNo", "StockCode", "Description", "Quantity",
    "InvoiceDate", "UnitPrice", "CustomerID", "Country",
]
_PG_ENCODING = {"latin1": "LATIN1", "latin-1": "LATIN1", "iso-8859-1": "LATIN1",
                "cp1252": "WIN1252", "utf8": "UTF8", "utf-8": "UTF8"}


def check_header(source: Path, encoding: str) -> None:
    with source.open(encoding=encoding) as f:
        header = f.readline().strip().split(",")
    if header != EXPECTED_HEADER:
        raise ValueError(f"Unexpected header in {source.name}: {header} (expected {EXPECTED_HEADER})")


def extract(conn: psycopg.Connection, source: Path, run_id: int, encoding: str = "latin1") -> int:
    if not source.exists():
        raise FileNotFoundError(f"Source file not found: {source}")
    check_header(source, encoding)
    pg_encoding = _PG_ENCODING.get(encoding.lower())
    if pg_encoding is None:
        raise ValueError(f"Unsupported SOURCE_ENCODING {encoding!r}")

    cols = ", ".join(RAW_COLUMNS)
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("TRUNCATE raw.transactions RESTART IDENTITY")
        cur.execute(f"CREATE TEMP TABLE tmp_raw ({', '.join(c + ' text' for c in RAW_COLUMNS)}) ON COMMIT DROP")
        copy_sql = f"COPY tmp_raw ({cols}) FROM STDIN WITH (FORMAT csv, HEADER true, ENCODING '{pg_encoding}')"
        with cur.copy(copy_sql) as copy, source.open("rb") as f:
            while chunk := f.read(1 << 20):
                copy.write(chunk)
        cur.execute(
            f"INSERT INTO raw.transactions ({cols}, _source_file, _run_id) "
            f"SELECT {cols}, %s, %s FROM tmp_raw ORDER BY ctid",
            (source.name, run_id),
        )
        rows = cur.rowcount
    log.info("extract: %s rows from %s -> raw.transactions", f"{rows:,}", source.name)
    return rows


def read_raw(conn: psycopg.Connection) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(f"SELECT _row_num, {', '.join(RAW_COLUMNS)} FROM raw.transactions ORDER BY _row_num")
        names = [d.name for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=names)
