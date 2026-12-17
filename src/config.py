#!/usr/bin/env python3
"""Централизованная конфигурация проекта ParcelTrack.

Читает настройки подключения к PostgreSQL и пути проекта из переменных окружения
(или локального файла .env, если он существует) без зашитых паролей в коде.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = PROJECT_ROOT / "data"
SQL_DIR = PROJECT_ROOT / "sql"
ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"
CSV_ARTIFACTS_DIR = ARTIFACTS_DIR / "csv"
PLANS_ARTIFACTS_DIR = ARTIFACTS_DIR / "plans"

DEFAULT_PG_SCHEMA = SQL_DIR / "schema_postgres.sql"
DEFAULT_SQLITE_SCHEMA = SQL_DIR / "schema_sqlite.sql"
DEFAULT_QUERIES_SQL = SQL_DIR / "queries.sql"
DEFAULT_INDEXES_SQL = SQL_DIR / "indexes.sql"

DEFAULT_WARMUP_RUNS = 2
DEFAULT_MEASURE_RUNS = 7

def _load_dotenv(env_path: Path) -> None:
    """Простой загрузчик .env без сторонних зависимостей.

    Не перезаписывает переменные, уже заданные в окружении.
    """
    if not env_path.is_file():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value

_load_dotenv(PROJECT_ROOT / ".env")

@dataclass(frozen=True)
class PostgresConfig:
    """Параметры подключения к локальному PostgreSQL."""

    host: str = os.getenv("PGHOST", "localhost")
    port: int = int(os.getenv("PGPORT", "5432"))
    dbname: str = os.getenv("PGDATABASE", "parceltrack")
    user: str = os.getenv("PGUSER", "postgres")
    password: str = os.getenv("PGPASSWORD", "")

    def to_dsn(self) -> str:
        """Собирает строку подключения (DSN) для psycopg."""
        parts = [
            f"host={self.host}",
            f"port={self.port}",
            f"dbname={self.dbname}",
            f"user={self.user}",
        ]
        if self.password:
            parts.append(f"password={self.password}")
        return " ".join(parts)


def get_postgres_config(dsn_override: str | None = None) -> PostgresConfig | str:
    """Возвращает объект PostgresConfig или явно переданный DSN."""
    if dsn_override:
        return dsn_override
    return PostgresConfig()


def get_pg_dsn(dsn_override: str | None = None) -> str:
    """Возвращает готовую строку DSN для подключения к PostgreSQL."""
    if dsn_override:
        return dsn_override
    return PostgresConfig().to_dsn()


def get_sqlite_db_path(scale: str = "small", indexed: bool = False) -> Path:
    """Возвращает стандартный путь к файлу SQLite для заданного объёма и сценария."""
    suffix = "b_idx" if indexed else "a_noindex"
    return PROJECT_ROOT / f"parceltrack_{scale}_{suffix}.db"