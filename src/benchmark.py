from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import time
import statistics
from pathlib import Path

try:
    import psycopg
except ImportError:
    psycopg = None

from config import (
    PROJECT_ROOT,
    DATA_DIR,
    SQL_DIR,
    CSV_ARTIFACTS_DIR,
    PLANS_ARTIFACTS_DIR,
    DEFAULT_QUERIES_SQL,
    DEFAULT_INDEXES_SQL,
    get_pg_dsn,
    get_sqlite_db_path,
)


def load_metadata(scale: str) -> dict:
    metadata_path = DATA_DIR / scale / "metadata.json"
    with metadata_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def parse_queries_sql(queries_path: Path) -> dict[str, str]:
    queries = {}
    current_name = None
    current_lines = []

    with queries_path.open("r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if stripped.startswith("-- Q") and ":" in stripped:
                if current_name and current_lines:
                    queries[current_name] = "\n".join(current_lines).strip()
                current_name = stripped.split(":")[0].replace("-- ", "").strip()
                current_lines = []
            elif current_name and not stripped.startswith("--"):
                current_lines.append(line.rstrip())

    if current_name and current_lines:
        queries[current_name] = "\n".join(current_lines).strip()

    return queries


def substitute_params(sql: str, metadata: dict) -> str:
    params = metadata.get("sample_parameters", {})
    
    replacements = {
        ":parcel_id": str(params.get("q1_q3_parcel_id", 1)),
        ":event_type": f"'{params.get('q5_event_type', 'arrived_at_hub')}'",
        ":period_start": f"'{params.get('q5_q7_period_start', '2026-09-21T00:00:00Z')}'",
        ":period_end": f"'{params.get('q5_q7_period_end', '2026-10-05T00:00:00Z')}'",
    }

    result = sql
    for placeholder, value in replacements.items():
        result = result.replace(placeholder, value)

    return result


def run_benchmark(cursor, query: str, warmup: int = 2, runs: int = 7) -> dict:
    times = []

    for _ in range(warmup):
        cursor.execute(query)
        cursor.fetchall()

    for _ in range(runs):
        start = time.perf_counter()
        cursor.execute(query)
        cursor.fetchall()
        end = time.perf_counter()
        times.append((end - start) * 1000)

    return {
        "median_ms": round(statistics.median(times), 4),
        "min_ms": round(min(times), 4),
        "max_ms": round(max(times), 4),
        "all_times_ms": [round(t, 4) for t in times],
    }


def apply_indexes_pg(conn, indexes_path: Path) -> float:
    start = time.perf_counter()
    cursor = conn.cursor()
    with indexes_path.open("r", encoding="utf-8") as f:
        sql = f.read()
    cursor.execute(sql)
    conn.commit()
    end = time.perf_counter()
    cursor.close()
    return (end - start) * 1000


def apply_indexes_sqlite(conn, indexes_path: Path) -> float:
    start = time.perf_counter()
    cursor = conn.cursor()
    with indexes_path.open("r", encoding="utf-8") as f:
        sql = f.read()
    cursor.executescript(sql)
    end = time.perf_counter()
    cursor.close()
    return (end - start) * 1000


def get_explain_pg(cursor, query: str) -> str:
    explain_query = f"EXPLAIN (ANALYZE, BUFFERS) {query}"
    cursor.execute(explain_query)
    rows = cursor.fetchall()
    return "\n".join([row[0] for row in rows])


def get_explain_sqlite(cursor, query: str) -> str:
    explain_query = f"EXPLAIN QUERY PLAN {query}"
    cursor.execute(explain_query)
    rows = cursor.fetchall()
    return "\n".join([str(row) for row in rows])


def benchmark_postgresql(
    scale: str,
    scenario: str,
    queries: dict[str, str],
    metadata: dict,
    apply_indexes: bool = False,
    warmup: int = 2,
    runs: int = 7,
) -> list[dict]:
    dsn = get_pg_dsn()
    conn = psycopg.connect(dsn)
    cursor = conn.cursor()

    index_creation_time = None
    if apply_indexes:
        indexes_path = SQL_DIR / "indexes.sql"
        index_creation_time = apply_indexes_pg(conn, indexes_path)
        cursor.execute("ANALYZE;")
        conn.commit()

    results = []
    for query_name, sql_template in queries.items():
        sql = substitute_params(sql_template, metadata)
        stats = run_benchmark(cursor, sql, warmup, runs)
        results.append({
            "query": query_name,
            **stats,
            "index_creation_time_ms": round(index_creation_time, 4) if index_creation_time else None,
        })
        print(f"PG {query_name} ({scenario}): median={stats['median_ms']:.4f} ms")

    cursor.close()
    conn.close()
    return results


def benchmark_sqlite(
    scale: str,
    scenario: str,
    queries: dict[str, str],
    metadata: dict,
    apply_indexes: bool = False,
    warmup: int = 2,
    runs: int = 7,
) -> list[dict]:
    db_path = get_sqlite_db_path(scale, indexed=apply_indexes)
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON;")

    index_creation_time = None
    if apply_indexes:
        indexes_path = SQL_DIR / "indexes.sql"
        index_creation_time = apply_indexes_sqlite(conn, indexes_path)
        cursor.execute("ANALYZE;")

    results = []
    for query_name, sql_template in queries.items():
        sql = substitute_params(sql_template, metadata)
        stats = run_benchmark(cursor, sql, warmup, runs)
        results.append({
            "query": query_name,
            **stats,
            "index_creation_time_ms": round(index_creation_time, 4) if index_creation_time else None,
        })
        print(f"SQLite {query_name} ({scenario}): median={stats['median_ms']:.4f} ms")

    cursor.close()
    conn.close()
    return results


def save_results_csv(results: list[dict], scale: str, scenario: str, db_type: str) -> None:
    CSV_ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    output_path = CSV_ARTIFACTS_DIR / f"benchmark_{scale}_{scenario}_{db_type}.csv"

    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "query", "median_ms", "min_ms", "max_ms", "all_times_ms", "index_creation_time_ms"
        ])
        writer.writeheader()
        writer.writerows(results)

    print(f"Results was saved: {output_path}")


def save_explain_plans(
    scale: str,
    scenario: str,
    queries: dict[str, str],
    metadata: dict,
    db_type: str,
) -> None:
    if scale != "large":
        return

    PLANS_ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    plans_dir = PLANS_ARTIFACTS_DIR / f"{db_type.lower()}_{scenario}"
    plans_dir.mkdir(parents=True, exist_ok=True)

    if db_type == "PG":
        dsn = get_pg_dsn()
        conn = psycopg.connect(dsn)
        cursor = conn.cursor()
        get_explain = get_explain_pg
    else:
        db_path = get_sqlite_db_path(scale, indexed=(scenario == "B"))
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON;")
        get_explain = get_explain_sqlite

    for query_name, sql_template in queries.items():
        sql = substitute_params(sql_template, metadata)
        plan = get_explain(cursor, sql)
        
        output_path = plans_dir / f"{query_name}.txt"
        with output_path.open("w", encoding="utf-8") as f:
            f.write(f"Query: {query_name}\n")
            f.write(f"Scenario: {scenario}\n")
            f.write(f"Database: {db_type}\n")
            f.write("=" * 60 + "\n")
            f.write(plan)
        
        print(f"Plan was saved: {output_path}")

    cursor.close()
    conn.close()


def main():
    parser = argparse.ArgumentParser(description="Benchmark  SQL-requests Q1-Q6")
    parser.add_argument("--scale", choices=["small", "large"], required=True, help="Data capacity")
    parser.add_argument("--scenario", choices=["A", "B"], required=True, help="Scenario: A (without index) or B (with index)")
    parser.add_argument("--apply-indexes", action="store_true", help="Apply the indices from sql/indexes.sql")
    parser.add_argument("--warmup", type=int, default=2, help="Number of warm-up runs")
    parser.add_argument("--runs", type=int, default=7, help="The number of measured runs")
    parser.add_argument("--queries", type=Path, default=DEFAULT_QUERIES_SQL, help="Path to queries.sql")
    parser.add_argument("--save-explain", action="store_true", help="Save EXPLAIN plans (for large only)")
    args = parser.parse_args()

    metadata = load_metadata(args.scale)
    queries = parse_queries_sql(args.queries)

    print(f"Benchmark : scale={args.scale}, scenario={args.scenario}, queries={list(queries.keys())}")
    print(f"Param: {metadata.get('sample_parameters', {})}")

    pg_results = benchmark_postgresql(
        args.scale, args.scenario, queries, metadata,
        apply_indexes=args.apply_indexes, warmup=args.warmup, runs=args.runs
    )
    save_results_csv(pg_results, args.scale, args.scenario, "PG")

    sqlite_results = benchmark_sqlite(
        args.scale, args.scenario, queries, metadata,
        apply_indexes=args.apply_indexes, warmup=args.warmup, runs=args.runs
    )
    save_results_csv(sqlite_results, args.scale, args.scenario, "SQLite")

    if args.save_explain:
        save_explain_plans(args.scale, args.scenario, queries, metadata, "PG")
        save_explain_plans(args.scale, args.scenario, queries, metadata, "SQLite")


if __name__ == "__main__":
    main()