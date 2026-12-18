#!/usr/bin/env python3
"""Создаёт планы выполнения запросов Q1–Q6 для PostgreSQL и SQLite."""

import argparse
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

try:
    import psycopg
except ImportError:
    psycopg = None

from config import (
    DATA_DIR,
    DEFAULT_QUERIES_SQL,
    PLANS_ARTIFACTS_DIR,
    get_pg_dsn,
    get_sqlite_db_path,
)


# Имена параметров в SQL и соответствующие поля metadata.json.
PARAMETER_NAMES = {
    "parcel_id": "q1_q3_parcel_id",
    "event_type": "q5_event_type",
    "period_start": "q5_q7_period_start",
    "period_end": "q5_q7_period_end",
}


def load_queries(path=DEFAULT_QUERIES_SQL):
    """Читает запросы из файла с заголовками вида -- Q1:."""
    queries = {}
    name = None
    lines = []

    for line in Path(path).read_text(encoding="utf-8").splitlines():
        match = re.match(r"\s*--\s*(Q\d+)\s*:", line, re.IGNORECASE)
        if match:
            if name and lines:
                queries[name] = "\n".join(lines).strip()
            name = match.group(1).upper()
            lines = []
        elif name and not line.lstrip().startswith("--"):
            lines.append(line)

    if name and lines:
        queries[name] = "\n".join(lines).strip()

    if not queries:
        raise ValueError(f"В файле {path} не найдены запросы Q1–Q6")
    return queries



# Старое имя оставлено для совместимости с тестами и другими модулями.
parse_queries_sql = load_queries


def load_metadata(scale):
    path = DATA_DIR / scale / "metadata.json"
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def build_parameters(metadata):
    """Берёт значения параметров из metadata.json."""
    sample = metadata.get("sample_parameters", {})
    return {
        sql_name: sample[metadata_name]
        for sql_name, metadata_name in PARAMETER_NAMES.items()
        if metadata_name in sample
    }


def _validate_read_query(name, sql):
    """Разрешает только один SELECT/WITH-запрос."""
    sql = sql.strip().rstrip(";").strip()
    if ";" in sql:
        raise ValueError(f"{name}: в файле должен быть только один SQL-запрос")
    if not re.match(r"(?is)^(SELECT|WITH)\b", sql):
        raise ValueError(f"{name}: разрешены только запросы SELECT или WITH")
    return sql


def _parameters_for_query(sql, parameters, database):
    """Подготавливает именованные параметры для выбранной СУБД."""
    names = re.findall(r"(?<!:):([A-Za-z_]\w*)", sql)
    values = {name: parameters[name] for name in names if name in parameters}

    missing = set(names) - values.keys()
    if missing:
        raise ValueError("Не заданы параметры: " + ", ".join(sorted(missing)))

    if database == "postgres":
        sql = re.sub(r"(?<!:):([A-Za-z_]\w*)", r"%(\1)s", sql)
        # В схеме PostgreSQL даты хранятся как timestamp без часового пояса.
        for name in ("period_start", "period_end"):
            value = values.get(name)
            if isinstance(value, str) and value.endswith("Z"):
                values[name] = datetime.fromisoformat(value[:-1] + "+00:00").replace(tzinfo=None)

    return sql, values


def generate_plans(
    *,
    scale,
    scenario,
    queries,
    metadata,
    database="both",
    output_dir=PLANS_ARTIFACTS_DIR,
    pg_dsn=None,
    sqlite_db=None,
    analyze=True,
):
    """Сохраняет EXPLAIN-планы в artifacts/plans/<database>_<scenario>/."""
    parameters = build_parameters(metadata)
    databases = ["postgres", "sqlite"] if database == "both" else [database]
    results = []

    for db in databases:
        if db == "postgres":
            if psycopg is None:
                raise RuntimeError("Для PostgreSQL установите psycopg: pip install 'psycopg[binary]'")
            connection = psycopg.connect(pg_dsn or get_pg_dsn())
            connection.execute("SET TRANSACTION READ ONLY")
            cursor = connection.cursor()
        elif db == "sqlite":
            db_path = Path(sqlite_db) if sqlite_db else get_sqlite_db_path(scale, indexed=scenario == "B")
            if not db_path.is_file():
                raise FileNotFoundError(f"Не найдена база SQLite: {db_path}")
            connection = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
            connection.execute("PRAGMA query_only = ON")
            cursor = connection.cursor()
        else:
            raise ValueError("database должен быть postgres, sqlite или both")

        folder = Path(output_dir) / f"{db}_{scenario}"
        folder.mkdir(parents=True, exist_ok=True)
        generated = []
        failures = []

        try:
            for name, template in queries.items():
                try:
                    sql = _validate_read_query(name, template)
                    sql, values = _parameters_for_query(sql, parameters, db)

                    if db == "postgres":
                        explain = "ANALYZE, BUFFERS" if analyze else "COSTS"
                        cursor.execute(f"EXPLAIN ({explain}) {sql}", values)
                        plan = "\n".join(row[0] for row in cursor.fetchall())
                    else:
                        cursor.execute(f"EXPLAIN QUERY PLAN {sql}", values)
                        plan = "\n".join(" | ".join(map(str, row)) for row in cursor.fetchall())

                    text = (
                        f"Query: {name}\n"
                        f"Scale: {scale}\n"
                        f"Scenario: {scenario}\n"
                        f"Database: {db}\n"
                        f"Generated: {datetime.now(timezone.utc).isoformat()}\n\n"
                        f"SQL:\n{template.strip()}\n\n"
                        f"Execution plan:\n{plan}\n"
                    )
                    (folder / f"{name}.txt").write_text(text, encoding="utf-8")
                    generated.append(name)
                    print(f"[{db}] {name}: план сохранён")
                except Exception as error:
                    failures.append({"query": name, "error": str(error)})
                    (folder / f"{name}.error.txt").write_text(str(error), encoding="utf-8")
                    print(f"[{db}] {name}: ошибка — {error}")
                    if db == "postgres":
                        connection.rollback()
                        connection.execute("SET TRANSACTION READ ONLY")
        finally:
            cursor.close()
            connection.close()

        result = {
            "database": db,
            "scale": scale,
            "scenario": scenario,
            "queries_generated": generated,
            "failures": failures,
        }
        (folder / "manifest.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        results.append(result)

    return results


def main():
    parser = argparse.ArgumentParser(description="Генерация EXPLAIN-планов Q1–Q6")
    parser.add_argument("--scale", choices=["small", "large"], required=True)
    parser.add_argument("--scenario", choices=["A", "B"], required=True)
    parser.add_argument("--database", choices=["postgres", "sqlite", "both"], default="both")
    parser.add_argument("--queries", nargs="+", help="Например: --queries Q1 Q3")
    args = parser.parse_args()

    queries = load_queries()
    if args.queries:
        names = [name.upper() for name in args.queries]
        missing = [name for name in names if name not in queries]
        if missing:
            parser.error("Не найдены запросы: " + ", ".join(missing))
        queries = {name: queries[name] for name in names}

    metadata = load_metadata(args.scale)
    results = generate_plans(
        scale=args.scale,
        scenario=args.scenario,
        queries=queries,
        metadata=metadata,
        database=args.database,
    )

    count = sum(len(result["queries_generated"]) for result in results)
    errors = sum(len(result["failures"]) for result in results)
    print(f"Готово: создано планов — {count}; ошибок — {errors}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
