"""Shared fixtures. Integration tests run against a separate <DB_NAME>_test database."""

from __future__ import annotations

import os

import psycopg
import pytest
from psycopg import sql

from ecommerce_pipeline import config


def _db_available() -> bool:
    try:
        s = config.get_settings()
        with psycopg.connect(**s.conninfo("postgres"), connect_timeout=3):
            return True
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture(scope="session")
def test_db():
    """Create a throw-away test database and point the pipeline (and dbt) at it."""
    if not _db_available():
        pytest.skip("PostgreSQL not reachable (start it with `docker compose up -d postgres`)")
    base = config.get_settings()
    name = f"{base.db_name}_test"
    with psycopg.connect(**base.conninfo("postgres"), autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))

    old = os.environ.get("DB_NAME")
    os.environ["DB_NAME"] = name
    config.get_settings.cache_clear()
    yield config.get_settings()

    if old is None:
        os.environ.pop("DB_NAME", None)
    else:
        os.environ["DB_NAME"] = old
    config.get_settings.cache_clear()
    with psycopg.connect(**base.conninfo("postgres"), autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
