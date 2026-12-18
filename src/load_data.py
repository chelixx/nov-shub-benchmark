#!/usr/bin/env python3
"""Загрузчик сгенерированных CSV-данных ParcelTrack в PostgreSQL и SQLite."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import time
from pathlib import Path
from config import get_pg_dsn

try:
    import psycopg
except ImportError:
    psycopg = None

TABLES = [
    ("customers", ["id", "name"]),
    ("warehouses", ["id", "name", "city"]),
    ("parcels", ["id", "customer_id", "status", "weight_g"]),
    ("tracking_events", ["id", "parcel_id", "warehouse_id", "event_type", "event_time"]),
]


def _read_csv_rows(csv_path: Path, columns: list[str]) -> list[tuple]:
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return [tuple(row[col] for col in columns) for row in reader]


def load_sqlite(
    data_dir: Path,
    schema_path: Path,
    db_path: Path,
    indexes_path: Path | None = None,
) -> dict:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        schema_sql = schema_path.read_text(encoding="utf-8")
        conn.executescript(schema_sql)

        t0 = time.perf_counter()
        row_counts: dict[str, int] = {}
        with conn:
            for table, cols in TABLES:
                rows = _read_csv_rows(data_dir / f"{table}.csv", cols)
                placeholders = ", ".join("?" for _ in cols)
                col_list = ", ".join(cols)
                sql = f"INSERT INTO {table} ({col_list}) VALUES ({placeholders})"
                conn.executemany(sql, rows)
                row_counts[table] = len(rows)
            conn.execute("ANALYZE;")
        load_ms = (time.perf_counter() - t0) * 1000.0

        index_ms = None
        if indexes_path is not None:
            idx_sql = indexes_path.read_text(encoding="utf-8")
            ti0 = time.perf_counter()
            conn.executescript(idx_sql)
            conn.execute("ANALYZE;")
            conn.commit()
            index_ms = (time.perf_counter() - ti0) * 1000.0

        return {
            "engine": "sqlite",
            "db_path": str(db_path),
            "rows": row_counts,
            "load_and_analyze_ms": round(load_ms, 2),
            "create_indexes_and_analyze_ms": round(index_ms, 2) if index_ms is not None else None,
        }
    finally:
        conn.close()


def _get_pg_dsn(args: argparse.Namespace) -> str:
    if args.pg_dsn:
        return args.pg_dsn
    host = os.getenv("PGHOST", "localhost")
    port = os.getenv("PGPORT", "5432")
    dbname = os.getenv("PGDATABASE", "parceltrack")
    user = os.getenv("PGUSER", "postgres")
    password = os.getenv("PGPASSWORD", "")
    parts = [f"host={host}", f"port={port}", f"dbname={dbname}", f"user={user}"]
    if password:
        parts.append(f"password={password}")
    return " ".join(parts)


def load_postgres(
    data_dir: Path,
    schema_path: Path,
    dsn: str,
    indexes_path: Path | None = None,
) -> dict:
    if psycopg is None:
        raise RuntimeError(
            "Не установлен пакет psycopg. Установите его командой: pip install 'psycopg[binary]'"
        )

    with psycopg.connect(dsn, autocommit=False) as conn:
        with conn.cursor() as cur:
            cur.execute("SET TIME ZONE 'UTC';")
            cur.execute(schema_path.read_text(encoding="utf-8"))

            t0 = time.perf_counter()
            row_counts: dict[str, int] = {}
            for table, cols in TABLES:
                csv_path = data_dir / f"{table}.csv"
                col_list = ", ".join(cols)
                copy_sql = f"COPY {table} ({col_list}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE)"
                with csv_path.open("r", encoding="utf-8", newline="") as f:
                    with cur.copy(copy_sql) as copy:
                        while data := f.read(65536):
                            copy.write(data)
                cur.execute(f"SELECT COUNT(*) FROM {table}")
                row_counts[table] = int(cur.fetchone()[0])

            cur.execute("ANALYZE;")
            conn.commit()
            load_ms = (time.perf_counter() - t0) * 1000.0

            index_ms = None
            if indexes_path is not None:
                ti0 = time.perf_counter()
                cur.execute(indexes_path.read_text(encoding="utf-8"))
                cur.execute("ANALYZE;")
                conn.commit()
                index_ms = (time.perf_counter() - ti0) * 1000.0

    return {
        "engine": "postgres",
        "rows": row_counts,
        "load_and_analyze_ms": round(load_ms, 2),
        "create_indexes_and_analyze_ms": round(index_ms, 2) if index_ms is not None else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Загрузка CSV-набора ParcelTrack в SQLite и/или PostgreSQL"
    )
    parser.add_argument("--data-dir", type=Path, required=True, help="Папка с CSV (например data/small)")
    parser.add_argument(
        "--engine",
        choices=["sqlite", "postgres", "both"],
        default="both",
        help="Целевая СУБД",
    )
    parser.add_argument("--sqlite-db", type=Path, default=Path("parceltrack.db"), help="Путь к файлу SQLite")
    parser.add_argument("--sqlite-schema", type=Path, default=Path("sql/schema_sqlite.sql"))
    parser.add_argument("--pg-schema", type=Path, default=Path("sql/schema_postgres.sql"))
    parser.add_argument("--pg-dsn", type=str, default=None, help="Строка подключения PostgreSQL (или переменные PG*)")
    parser.add_argument(
        "--indexes",
        type=Path,
        default=None,
        help="Необязательный путь к SQL-файлу с CREATE INDEX (время создания замеряется отдельно)",
    )
    args = parser.parse_args()

    results = []
    if args.engine in ("sqlite", "both"):
        results.append(
            load_sqlite(
                data_dir=args.data_dir,
                schema_path=args.sqlite_schema,
                db_path=args.sqlite_db,
                indexes_path=args.indexes,
            )
        )
    if args.engine in ("postgres", "both"):
        results.append(
            load_postgres(
                data_dir=args.data_dir,
                schema_path=args.pg_schema,
                dsn=_get_pg_dsn(args),
                indexes_path=args.indexes,
            )
        )

    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()