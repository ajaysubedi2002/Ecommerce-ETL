"""Database connection + one-time setup (schemas, ops tables, read-only analyst role)."""

from __future__ import annotations

import logging

import psycopg
from psycopg import sql

from ecommerce_pipeline.config import SQL_DIR, Settings, get_settings

log = logging.getLogger(__name__)


def connect(settings: Settings | None = None, *, autocommit: bool = False, dbname: str | None = None):
    s = settings or get_settings()
    return psycopg.connect(**s.conninfo(dbname), autocommit=autocommit, connect_timeout=10)


def init_database(conn: psycopg.Connection, settings: Settings) -> None:
    """Idempotent: create schemas/tables and the least-privilege analyst role."""
    for path in sorted(SQL_DIR.glob("*.sql")):
        conn.execute(path.read_text())
    _ensure_analyst_role(conn, settings)
    log.info("database initialised (schemas, ops tables, role %s)", settings.analyst_user)


def _ensure_analyst_role(conn: psycopg.Connection, s: Settings) -> None:
    role = sql.Identifier(s.analyst_user)
    exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (s.analyst_user,)).fetchone()
    if not exists:
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN").format(role))
    conn.execute(sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(role, sql.Literal(s.analyst_password)))
    conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(s.db_name), role))

    readable = ["mart", "analytics", "ops", "quarantine"]
    private = ["raw", "staging"]
    owner = sql.Identifier(s.db_user)
    for schema in readable:
        sch = sql.Identifier(schema)
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sch, role))
        conn.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}").format(sch, role))
        # tables dbt creates later (as the owner) become readable automatically
        conn.execute(
            sql.SQL("ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA {} GRANT SELECT ON TABLES TO {}").format(
                owner, sch, role
            )
        )
    for schema in private:  # raw holds un-hashed customer IDs: owner only
        conn.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM {}").format(sql.Identifier(schema), role))
    conn.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
