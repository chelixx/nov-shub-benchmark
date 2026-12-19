import csv
import os
import re
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np

matplotlib.rcParams["font.family"] = "DejaVu Sans"
matplotlib.rcParams["axes.unicode_minus"] = False

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CSV_DIR = PROJECT_ROOT / "artifacts" / "csv"
PLANS_DIR = PROJECT_ROOT / "artifacts" / "plans"
PLOTS_DIR = PROJECT_ROOT / "artifacts" / "plots"



def load_benchmark_csv(filepath: Path) -> list[dict]:
    rows = []
    with filepath.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append({
                "query": row["query"],
                "median_ms": float(row["median_ms"]),
                "min_ms": float(row["min_ms"]),
                "max_ms": float(row["max_ms"]),
            })
    return rows


def load_all_data() -> dict:
    data = {}

    for scale in ["small", "large"]:
        data[scale] = {}
        for scenario in ["A", "B"]:
            data[scale][scenario] = {}
            for db in ["PG", "SQLite"]:
                filename = f"benchmark_{scale}_{scenario}_{db}.csv"
                filepath = CSV_DIR / filename

                if filepath.exists():
                    data[scale][scenario][db] = load_benchmark_csv(filepath)
                    print(f"  ✓ Загружен {filename} ({len(data[scale][scenario][db])} запросов)")
                else:
                    print(f"  ✗ Не найден {filename} — пропуск")
                    data[scale][scenario][db] = []

    return data


#сравнение PostgreSQL и SQLite

def plot_db_comparison(data: dict) -> None:

    queries = ["Q1", "Q2", "Q3", "Q4", "Q5", "Q6"]
    pg_times = []
    sqlite_times = []

    for q in queries:
        pg_found = False
        sqlite_found = False
        for row in data["large"]["A"]["PG"]:
            if row["query"] == q:
                pg_times.append(row["median_ms"])
                pg_found = True
        for row in data["large"]["A"]["SQLite"]:
            if row["query"] == q:
                sqlite_times.append(row["median_ms"])
                sqlite_found = True

        if not pg_found:
            pg_times.append(0)
        if not sqlite_found:
            sqlite_times.append(0)

    x = np.arange(len(queries))
    width = 0.35

    fig, ax = plt.subplots(figsize=(10, 6))
    bars1 = ax.bar(x - width / 2, pg_times, width, label="PostgreSQL", color="#3366CC")
    bars2 = ax.bar(x + width / 2, sqlite_times, width, label="SQLite", color="#DC3912")

    ax.set_xlabel("Запрос", fontsize=12)
    ax.set_ylabel("Время выполнения, мс (медиана)", fontsize=12)
    ax.set_title("Сравнение PostgreSQL и SQLite\n(большой набор, 100K событий, без индексов)", fontsize=14)
    ax.set_xticks(x)
    ax.set_xticklabels(queries, fontsize=11)
    ax.legend(fontsize=11)
    ax.grid(axis="y", alpha=0.3)

    for bar in bars1:
        height = bar.get_height()
        if height > 0:
            ax.annotate(
                f"{height:.2f}",
                xy=(bar.get_x() + bar.get_width() / 2, height),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=9,
            )
    for bar in bars2:
        height = bar.get_height()
        if height > 0:
            ax.annotate(
                f"{height:.2f}",
                xy=(bar.get_x() + bar.get_width() / 2, height),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=9,
            )

    plt.tight_layout()
    output_path = PLOTS_DIR / "db_comparison_large_A.png"
    plt.savefig(output_path, dpi=150)
    plt.close()
    print(f"Сохранён: {output_path}")


#влияние индексов на PostgreSQL

def plot_index_impact_pg(data: dict, scale: str = "large") -> None:
    queries = ["Q1", "Q2", "Q3", "Q4", "Q5", "Q6"]
    before_times = [] # сценарий A
    after_times = [] # сценарий B
    
    for q in queries:
        for row in data[scale]["A"]["PG"]:
            if row["query"] == q:
                before_times.append(row["median_ms"])
        for row in data[scale]["B"]["PG"]:
            if row["query"] == q:
                after_times.append(row["median_ms"])
    
    x = np.arange(len(queries))
    width = 0.35
    
    fig, ax = plt.subplots(figsize=(10, 6))
    bars1 = ax.bar(x - width / 2, before_times, width, label="Без индексов (A)", color="#FF9900")
    bars2 = ax.bar(x + width / 2, after_times, width, label="С индексами (B)", color="#109618")
    
    ax.set_xlabel("Запрос", fontsize=12)
    ax.set_ylabel("Время выполнения, мс (медиана)", fontsize=12)
    
    scale_label = "малый набор, 10K событий" if scale == "small" else "большой набор, 100K событий"
    ax.set_title(f"Влияние индексов на PostgreSQL\n({scale_label})", fontsize=14)
    
    ax.set_xticks(x)
    ax.set_xticklabels(queries, fontsize=11)
    ax.legend(fontsize=11)
    ax.grid(axis="y", alpha=0.3)
    
    for bar in bars1:
        height = bar.get_height()
        if height > 0:
            ax.annotate(
                f"{height:.2f}",
                xy=(bar.get_x() + bar.get_width() / 2, height),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=9,
            )
    for bar in bars2:
        height = bar.get_height()
        if height > 0:
            ax.annotate(
                f"{height:.2f}",
                xy=(bar.get_x() + bar.get_width() / 2, height),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=9,
            )
    
    plt.tight_layout()
    output_path = PLOTS_DIR / f"index_impact_pg_{scale}.png"
    plt.savefig(output_path, dpi=150)
    plt.close()
    print(f"Сохранён: {output_path}")


#влияние индексов на SQLite

def plot_index_impact_sqlite(data: dict, scale: str = "large") -> None:
    queries = ["Q1", "Q2", "Q3", "Q4", "Q5", "Q6"]
    before_times = []
    after_times = []
    
    for q in queries:
        for row in data[scale]["A"]["SQLite"]:
            if row["query"] == q:
                before_times.append(row["median_ms"])
        for row in data[scale]["B"]["SQLite"]:
            if row["query"] == q:
                after_times.append(row["median_ms"])
    
    x = np.arange(len(queries))
    width = 0.35
    
    fig, ax = plt.subplots(figsize=(10, 6))
    bars1 = ax.bar(x - width / 2, before_times, width, label="Без индексов (A)", color="#FF9900")
    bars2 = ax.bar(x + width / 2, after_times, width, label="С индексами (B)", color="#109618")
    
    ax.set_xlabel("Запрос", fontsize=12)
    ax.set_ylabel("Время выполнения, мс (медиана)", fontsize=12)
    
    scale_label = "малый набор, 10K событий" if scale == "small" else "большой набор, 100K событий"
    ax.set_title(f"Влияние индексов на SQLite\n({scale_label})", fontsize=14)
    
    ax.set_xticks(x)
    ax.set_xticklabels(queries, fontsize=11)
    ax.legend(fontsize=11)
    ax.grid(axis="y", alpha=0.3)
    
    for bar in bars1:
        height = bar.get_height()
        if height > 0:
            ax.annotate(
                f"{height:.2f}",
                xy=(bar.get_x() + bar.get_width() / 2, height),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=9,
            )
    for bar in bars2:
        height = bar.get_height()
        if height > 0:
            ax.annotate(
                f"{height:.2f}",
                xy=(bar.get_x() + bar.get_width() / 2, height),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=9,
            )
    
    plt.tight_layout()
    output_path = PLOTS_DIR / f"index_impact_sqlite_{scale}.png"
    plt.savefig(output_path, dpi=150)
    plt.close()
    print(f"Сохранён: {output_path}")


def main() -> None:
    print("=" * 60)
    print("Построение графиков для лабораторной работы №2")
    print("=" * 60)
    
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    
    data = load_all_data()
    
    plot_db_comparison(data)
    
    plot_index_impact_pg(data, "small")
    plot_index_impact_pg(data, "large")
    plot_index_impact_sqlite(data, "small")
    plot_index_impact_sqlite(data, "large")
    
    print("\n" + "=" * 60)
    print("Все графики построены!")
    print(f"Папка с результатами: {PLOTS_DIR}")
    print("=" * 60)


if __name__ == "__main__":
    main()