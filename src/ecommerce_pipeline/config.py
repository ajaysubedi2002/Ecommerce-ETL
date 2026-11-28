"""Settings loaded from environment variables (.env for local development)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = ROOT / "sql"
DBT_DIR = ROOT / "dbt"
LOG_DIR = ROOT / "logs"

load_dotenv(ROOT / ".env")


class ConfigError(RuntimeError):
    """Raised when a required setting is missing."""


def _require(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ConfigError(f"Missing required environment variable {name!r} (copy .env.example to .env)")
    return value


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    analyst_user: str
    analyst_password: str
    pii_salt: str
    source_file: Path
    source_encoding: str
    max_reject_ratio: float

    def conninfo(self, dbname: str | None = None) -> dict:
        return {
            "host": self.db_host,
            "port": self.db_port,
            "dbname": dbname or self.db_name,
            "user": self.db_user,
            "password": self.db_password,
        }


@lru_cache
def get_settings() -> Settings:
    source = Path(os.getenv("SOURCE_FILE", "data/raw/online_retail.csv"))
    if not source.is_absolute():
        source = ROOT / source
    return Settings(
        db_host=os.getenv("DB_HOST", "localhost"),
        db_port=int(os.getenv("DB_PORT", "5433")),
        db_name=os.getenv("DB_NAME", "ecommerce_analytics"),
        db_user=_require("DB_USER"),
        db_password=_require("DB_PASSWORD"),
        analyst_user=os.getenv("ANALYST_USER", "analyst"),
        analyst_password=_require("ANALYST_PASSWORD"),
        pii_salt=_require("PII_SALT"),
        source_file=source,
        source_encoding=os.getenv("SOURCE_ENCODING", "latin1"),
        max_reject_ratio=float(os.getenv("MAX_REJECT_RATIO", "0.40")),
    )
