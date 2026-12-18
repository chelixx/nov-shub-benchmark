from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

try:
    import psycopg
except ImportError:
    psycopg = None

from config import (
    DATA_DIR,
    SQL_DIR,
    DEFAULT_QUERIES_SQL,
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


def normalize_row(row: tuple, query_name: str) -> tuple:
    normalized = []
    for value in row:
        if hasattr(value, "isoformat"):  # datetime объект
            normalized.append(value.isoformat() + "Z")
        elif value is None:
            normalized.append("")
        else:
            normalized.append(str(value))
    return tuple(normalized)


def fetch_and_normalize(cursor, query: str, query_name: str) -> list[tuple]:
    cursor.execute(query)
    rows = cursor.fetchall()
    
    normalized = [normalize_row(row, query_name) for row in rows]
    
    return sorted(normalized)


def verify_query(query_name: str, sql: str, scale: str, scenario: str,) -> dict:

    pg_conn = psycopg.connect(get_pg_dsn())
    pg_cursor = pg_conn.cursor()
    pg_rows = fetch_and_normalize(pg_cursor, sql, query_name)
    pg_cursor.close()
    pg_conn.close()

    db_path = get_sqlite_db_path(scale, indexed=(scenario == "B"))
    sqlite_conn = sqlite3.connect(str(db_path))
    sqlite_cursor = sqlite_conn.cursor()
    sqlite_cursor.execute("PRAGMA foreign_keys = ON;")
    sqlite_rows = fetch_and_normalize(sqlite_cursor, sql, query_name)
    sqlite_cursor.close()
    sqlite_conn.close()

    match = pg_rows == sqlite_rows
    row_count_match = len(pg_rows) == len(sqlite_rows)

    return {
        "query": query_name,
        "scale": scale,
        "scenario": scenario,
        "pg_row_count": len(pg_rows),
        "sqlite_row_count": len(sqlite_rows),
        "row_count_match": row_count_match,
        "content_match": match,
        "first_3_pg": pg_rows[:3] if pg_rows else [],
        "first_3_sqlite": sqlite_rows[:3] if sqlite_rows else [],
    }


def main():
    parser = argparse.ArgumentParser(description="")
    parser.add_argument("--scale", choices=["small", "large"], required=True, help="Data capacity")
    parser.add_argument("--scenario", choices=["A", "B"], default="A", help="Scenario")
    parser.add_argument("--queries", type=Path, default=DEFAULT_QUERIES_SQL, help="Path to queries.sql")
    args = parser.parse_args()

    metadata = load_metadata(args.scale)
    queries = parse_queries_sql(args.queries)

    print(f"Verification of results: scale={args.scale}, scenario={args.scenario}")
    print(f"Param: {metadata.get('sample_parameters', {})}\n")

    all_passed = True
    results = []

    for query_name, sql_template in queries.items():
        sql = substitute_params(sql_template, metadata)
        result = verify_query(query_name, sql, args.scale, args.scenario)
        results.append(result)

        status = "PASS" if result["content_match"] else "FAIL"
        print(f"{query_name}: {status}")
        print(f"  PG rows: {result['pg_row_count']}, SQLite rows: {result['sqlite_row_count']}")
        
        if not result["content_match"]:
            all_passed = False
            print(f"First 3 rows PG: {result['first_3_pg']}")
            print(f"First 3 rows SQLite: {result['first_3_sqlite']}")
        print()

    passed = sum(1 for r in results if r["content_match"])
    total = len(results)
    
    print(f"Total: {passed}/{total} requests match")
    
    if all_passed:
        print("All the results match.!")
    else:
        print("There are discrepancies. Check the requests and data normalization..")
    
    report_path = Path(f"verify_report_{args.scale}_{args.scenario}.json")
    with report_path.open("w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"Report saved: {report_path}")


if __name__ == "__main__":
    main()