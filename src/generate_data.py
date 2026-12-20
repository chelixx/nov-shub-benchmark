#!/usr/bin/env python3
"""Воспроизводимый генератор данных ParcelTrack для малого и большого наборов."""

from __future__ import annotations

import argparse
import csv
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

PRESETS: dict[str, dict[str, int]] = {
    "small": {
        "customers": 500,
        "warehouses": 20,
        "parcels": 2_000,
        "tracking_events": 10_000,
    },
    "large": {
        "customers": 5_000,
        "warehouses": 20,
        "parcels": 20_000,
        "tracking_events": 100_000,
    },
}

CITIES = [
    "Москва",
    "Санкт-Петербург",
    "Казань",
    "Екатеринбург",
    "Новосибирск",
    "Нижний Новгород",
    "Самара",
    "Краснодар",
    "Ростов-на-Дону",
    "Уфа",
    "Пермь",
    "Воронеж",
    "Волгоград",
    "Челябинск",
    "Омск",
]

EVENT_TYPES = [
    "label_created",
    "picked_up",
    "arrived_at_hub",
    "departed_hub",
    "customs_cleared",
    "out_for_delivery",
    "delivered",
]

FIRST_NAMES = [
    "Александр", "Анна", "Дмитрий", "Елена", "Максим", "Ольга", "Сергей", "Мария",
    "Артём", "Татьяна", "Иван", "Наталья", "Андрей", "Ирина", "Кирилл", "Екатерина",
]
LAST_NAMES = [
    "Иванов", "Смирнов", "Кузнецов", "Попов", "Васильев", "Петров", "Соколов", "Михайлов",
    "Новиков", "Фёдоров", "Морозов", "Волков", "Алексеев", "Лебедев", "Семёнов", "Егоров",
]


def _weighted_choice(rng: random.Random, items: list, weights: list[float]):
    return rng.choices(items, weights=weights, k=1)[0]


def generate_dataset(scale: str, seed: int, out_dir: Path) -> dict:
    if scale not in PRESETS:
        raise ValueError(f"Неизвестный объём '{scale}'. Выберите из: {list(PRESETS.keys())}")

    counts = PRESETS[scale]
    n_customers = counts["customers"]
    n_warehouses = counts["warehouses"]
    n_parcels = counts["parcels"]
    n_events = counts["tracking_events"]

    rng = random.Random(seed)

    customers = []
    for cid in range(1, n_customers + 1):
        full_name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)} #{cid}"
        customers.append({"id": cid, "name": full_name})

    warehouses = []
    for wid in range(1, n_warehouses + 1):
        city = CITIES[(wid - 1) % len(CITIES)]
        warehouses.append({
            "id": wid,
            "name": f"Склад #{wid} ({city})",
            "city": city,
        })

    delivered_prob = rng.uniform(0.78, 0.87)
    non_delivered_split = rng.uniform(0.45, 0.55)
    statuses = []
    delivered_count = 0
    for _ in range(n_parcels):
        r = rng.random()
        if r < delivered_prob:
            statuses.append("delivered")
            delivered_count += 1
        elif r < delivered_prob + (1.0 - delivered_prob) * non_delivered_split:
            statuses.append("in_transit")
        else:
            statuses.append("created")

    delivered_share = delivered_count / n_parcels
    assert 0.75 <= delivered_share <= 0.90, f"Доля delivered вне [0.75, 0.90]: {delivered_share:.4f}"

    customer_weights = [1.0 / ((i + 3) ** 0.85) for i in range(n_customers)]
    parcels = []
    for pid in range(1, n_parcels + 1):
        cust_id = _weighted_choice(rng, range(1, n_customers + 1), customer_weights)
        # Положительный вес в граммах (от 100 г до 25 000 г)
        weight_g = int(rng.lognormvariate(mu=7.2, sigma=0.75))
        weight_g = max(100, min(25_000, weight_g))
        parcels.append({
            "id": pid,
            "customer_id": cust_id,
            "status": statuses[pid - 1],
            "weight_g": weight_g,
        })

    featured_parcel_id = rng.randint(1, n_parcels)
    featured_event_count = rng.randint(15, min(50, n_events // 2))

    no_event_parcels = set()
    for pid in range(1, n_parcels + 1):
        if pid != featured_parcel_id and rng.random() < 0.15:
            no_event_parcels.add(pid)

    candidate_parcels = [
        pid for pid in range(1, n_parcels + 1)
        if pid != featured_parcel_id and pid not in no_event_parcels
    ]

    parcel_weights = [1.0 / ((idx + 2) ** 0.95) for idx in range(len(candidate_parcels))]
    rng.shuffle(parcel_weights)

    warehouse_weights = [1.0 / ((idx + 1.5) ** 0.7) for idx in range(n_warehouses)]
    rng.shuffle(warehouse_weights)

    base_time = datetime(2026, 9, 1, 0, 0, 0, tzinfo=timezone.utc)
    horizon_seconds = 90 * 24 * 3600

    parcel_assignments: list[int] = [featured_parcel_id] * featured_event_count
    remaining = n_events - featured_event_count
    if remaining > 0:
        sampled = rng.choices(candidate_parcels, weights=parcel_weights, k=remaining)
        parcel_assignments.extend(sampled)

    rng.shuffle(parcel_assignments)

    last_event_sec: dict[int, int] = {}
    event_seq_per_parcel: dict[int, int] = {}

    events = []
    for eid, pid in enumerate(parcel_assignments, start=1):
        wid = _weighted_choice(rng, range(1, n_warehouses + 1), warehouse_weights)
        seq = event_seq_per_parcel.get(pid, 0)
        event_seq_per_parcel[pid] = seq + 1

        if pid not in last_event_sec:
            start_sec = rng.randint(0, max(1, horizon_seconds - 14 * 86400))
        else:
            delta_sec = rng.randint(300, 172_800)  # от 5 минут до 2 суток
            start_sec = min(horizon_seconds - 1, last_event_sec[pid] + delta_sec)

        last_event_sec[pid] = start_sec
        dt = base_time + timedelta(seconds=start_sec)
        # Формат ISO 8601 UTC до секунды (совместим с SQLite TEXT и PostgreSQL TIMESTAMP в UTC)
        event_time_str = dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        if seq == 0:
            etype = "label_created"
        else:
            etype = rng.choice(EVENT_TYPES[1:])

        events.append({
            "id": eid,
            "parcel_id": pid,
            "warehouse_id": wid,
            "event_type": etype,
            "event_time": event_time_str,
        })

    events.sort(key=lambda r: (r["event_time"], r["id"]))
    for idx, ev in enumerate(events, start=1):
        ev["id"] = idx

    events_per_parcel: dict[int, int] = {}
    for ev in events:
        events_per_parcel[ev["parcel_id"]] = events_per_parcel.get(ev["parcel_id"], 0) + 1

    featured_actual_count = events_per_parcel.get(featured_parcel_id, 0)
    parcels_without_events = n_parcels - len(events_per_parcel)

    out_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(out_dir / "customers.csv", ["id", "name"], customers)
    _write_csv(out_dir / "warehouses.csv", ["id", "name", "city"], warehouses)
    _write_csv(out_dir / "parcels.csv", ["id", "customer_id", "status", "weight_g"], parcels)
    _write_csv(
        out_dir / "tracking_events.csv",
        ["id", "parcel_id", "warehouse_id", "event_type", "event_time"],
        events,
    )

    sample_start = (base_time + timedelta(days=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    sample_end = (base_time + timedelta(days=34)).strftime("%Y-%m-%dT%H:%M:%SZ")

    metadata = {
        "scale": scale,
        "seed": seed,
        "timezone": "UTC",
        "rows": {
            "customers": len(customers),
            "warehouses": len(warehouses),
            "parcels": len(parcels),
            "tracking_events": len(events),
        },
        "delivered_count": delivered_count,
        "delivered_share": round(delivered_share, 6),
        "delivered_percent": round(delivered_share * 100.0, 2),
        "parcels_without_events": parcels_without_events,
        "featured_parcel_id": featured_parcel_id,
        "featured_parcel_events_count": featured_actual_count,
        "sample_parameters": {
            "q1_q3_parcel_id": featured_parcel_id,
            "q5_event_type": "arrived_at_hub",
            "q5_q7_period_start": sample_start,
            "q5_q7_period_end": sample_end,
        },
    }

    with (out_dir / "metadata.json").open("w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)

    return metadata


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Генератор данных ParcelTrack (PostgreSQL / SQLite)")
    parser.add_argument("--scale", choices=["small", "large"], required=True, help="Объём набора: small или large")
    parser.add_argument("--seed", type=int, required=True, help="Начальное значение ГСЧ (seed)")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Каталог для выгрузки CSV и metadata.json (по умолчанию data/<scale>)",
    )
    args = parser.parse_args()

    out_dir = args.out_dir if args.out_dir is not None else Path("data") / args.scale
    meta = generate_dataset(scale=args.scale, seed=args.seed, out_dir=out_dir)
    print(json.dumps(meta, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()