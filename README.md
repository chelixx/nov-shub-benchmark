# ParcelTrack — Database Benchmark: PostgreSQL vs SQLite

Учебный воспроизводимый бенчмарк для сравнения производительности **PostgreSQL** и файловой **SQLite** на задаче сервиса отслеживания посылок **ParcelTrack** (малый и большой объёмы данных, сценарии без дополнительных индексов и с подобранными индексами).

---

## 1. Структура репозитория

```text
parceltrack-db-benchmark/
├── .env.example
├── .gitignore
├── README.md
├── requirements.txt
├── sql/
│   ├── schema_postgres.sql   # Схема БД для PostgreSQL (PK, FK, NOT NULL, TIMESTAMP UTC)
│   ├── schema_sqlite.sql     # Эквивалентная схема для SQLite (PRAGMA foreign_keys = ON, ISO-8601 UTC)
│   ├── queries.sql           # Запросы Q1–Q6
│   └── indexes.sql           # Дополнительные индексы для сценария B + ANALYZE
├── src/
│   ├── config.py             # Чтение настроек подключения из окружения/аргументов
│   ├── generate_data.py      # Генератор данных по объёму и seed (малый/большой наборы)
│   ├── load_data.py          # Загрузка одинаковых наборов в PostgreSQL и SQLite
│   ├── verify_results.py     # Нормализация дат, сортировка вне таймера и сверка результатов
│   ├── plots.py              # Построение графиков по времени работы
│   ├── plan_generator.py     # Создание plans
│   └── benchmark.py          # 2 тестовых запуска, 7 замеров, CSV и планы
├── artifacts/
│   ├── csv/                  # Сырые замеры и сводные таблицы в формате CSV
│   ├── plots/                # Графики по времени
│   └── plans/                # EXPLAIN (ANALYZE, BUFFERS) для PostgreSQL и EXPLAIN QUERY PLAN для SQLite
└── report/
    ├── draft_report.md       # Черновик отчёта (таблицы, графики, разбор планов и выводов)
    └── report.pdf            # Итоговый PDF-отчёт
```

---

## 2. Состав команды и распределение задач

| Участник (ФИО) | Роль / Зона ответственности | Основные файлы и артефакты |
| :--- | :--- | :--- |
| **Михаил Новеньков** | Схема БД, генератор, загрузчик, подбор индексов и стоимость индексации | `sql/schema_postgres.sql`, `sql/schema_sqlite.sql`, `sql/indexes.sql`, `src/config.py`, `src/generate_data.py`, `src/load_data.py` |
| **Никита Шубин** | SQL-запросы `Q1–Q6`, сверка результатов, автоматизация замеров, планы и графики | `sql/queries.sql`, `src/verify_results.py`, `src/benchmark.py`, `artifacts/csv/`, `artifacts/plans/` |
| **Совместно** | Прогон на одном ПК, анализ результатов, `README.md` и итоговый PDF-отчёт | `README.md`, `report/draft_report.md`, `report/report.pdf` |

---

## 3. Описание окружения (заполнить перед финальным прогоном)

Все сравнительные замеры команды проводятся на **одном компьютере** при неизменных настройках между сценариями **A** и **B**:

- **ОС:** `ubuntu 26.04`
- **CPU:** `ryzen 5 5600H`
- **RAM:** `16GB DDR4 3200Mhz`
- **Диск:** `SSD`
- **Версия Python:** `3.14.4`
- **Версия PostgreSQL:** `18.7`
- **Версия SQLite:** `Пользуемся библиотекой sqlite3`

---

## 4. Подготовка и установка

1. Создайте и активируйте виртуальное окружение:
   ```bash
   python -m venv .venv
   # Linux/macOS:
   source .venv/bin/activate
   # Windows (PowerShell):
   .venv\Scripts\Activate.ps1
   ```

2. Установите зависимости:
   ```bash
   pip install -r requirements.txt
   ```

3. Скопируйте шаблон переменных окружения и заполните параметры локального PostgreSQL
---

## 5. Воспроизведение эксперимента

### Шаг 1. Генерация данных
Создание малого (10 000 событий) и большого (100 000 событий) наборов с фиксированным `seed`:
```bash
python src/generate_data.py --scale small --seed 42 --out-dir data/small
python src/generate_data.py --scale large --seed 42 --out-dir data/large
```

Зафиксированные параметры генерации (заполнить после запуска):
- **Малый набор:** `seed = 42`, строк в таблицах: `customers = 500`, `warehouses = 20`, `parcels = 2 000`, `tracking_events = 10 000`, доля `delivered = ...%`, `parcel_id` (15–50 событий) = `...`
- **Большой набор:** `seed = 42`, строк в таблицах: `customers = 5 000`, `warehouses = 20`, `parcels = 20 000`, `tracking_events = 100 000`, доля `delivered = ...%`, `parcel_id` (15–50 событий) = `...`

### Шаг 2. Загрузка в PostgreSQL и SQLite
```bash
# создание базы данных
psql -h 127.0.0.1 -p 5432 -U postgres -c "CREATE DATABASE parceltrack;"
# small
python src/load_data.py --data-dir data/small --engine sqlite --sqlite-db parceltrack_small_a_noindex.db
python src/load_data.py --data-dir data/small --engine postgres
# large
python src/load_data.py --data-dir data/large --engine sqlite --sqlite-db parceltrack_large_a_noindex.db
python src/load_data.py --data-dir data/large --engine postgres
```

### Шаг 3. Сценарий A (без дополнительных индексов)
После загрузки выполните `ANALYZE`, снимите планы выполнения на большом наборе и запустите замеры - 2 прогревочных + 7 измеряемых:
```bash
python src/benchmark.py --scenario A --warmup 2 --runs 7 --scale small
python src/benchmark.py --scenario A --warmup 2 --runs 7 --scale large
```

### Шаг 4. Сценарий B (с дополнительными индексами)
Примените команды из `sql/indexes.sql` (время создания индексов фиксируется отдельно от `SELECT`), обновите статистику через `ANALYZE` и повторите замеры и снятие планов:

```bash
python src/load_data.py --data-dir data/small --engine both --sqlite-db parceltrack_small_b_idx.db --sqlite-schema sql/schema_sqlite.sql --pg-schema sql/schema_postgres.sql --indexes sql/indexes.sql
python src/benchmark.py --scenario B --apply-indexes --warmup 2 --runs 7 --scale small

python src/load_data.py --data-dir data/large --engine both --sqlite-db parceltrack_large_b_idx.db --sqlite-schema sql/schema_sqlite.sql --pg-schema sql/schema_postgres.sql --indexes sql/indexes.sql
python src/benchmark.py --scenario B --apply-indexes --warmup 2 --runs 7 --scale large
```

### Шаг 5. Проверка совпадения результатов
```bash
python src/verify_results.py --scale {small, large} --scenario {A, B}
```
Сверяется содержимое выборок во всех комбинациях движка и индексации (с нормализацией дат и сортировкой вне измеряемого участка). Учитывайте, что postgres в бд parceltrack хранит одну (последнюю загруженную)
версию таблиц (small или large). То есть пройти все проверки за раз не получится.
---

## 6. Параметры запросов Q1–Q6

Зафиксируйте одинаковые параметры для обоих движков и обоих состояний индексов:

- **Q1 / Q3 (`parcel_id`):** `[указать id посылки с 15–50 событиями]`
- **Q5 (`event_type`, `[start, end)`):** `[тип события, начало, конец в UTC]`
- **Q6:** `[без доп. параметров / фиксированные настройки периода при необходимости]`

---

## 7. Основные артефакты

- `artifacts/csv/` — сырые измерения в миллисекундах, медиана, минимум, максимум и ускорение (`медиана до / медиана после`).
- `artifacts/plans/` — планы `EXPLAIN (ANALYZE, BUFFERS)` (PostgreSQL) и `EXPLAIN QUERY PLAN` (SQLite) до и после индексации на большом наборе.
- `report/report.pdf` — итоговый сравнительный отчёт (4–7 страниц) с графиками и выводами.