-- Дополнительные индексы для сценария B (PostgreSQL и SQLite)
-- Запросы Q1-Q6 (команда из 2 человек) и вспомогательные связи по FK.
-- Примечание: в PostgreSQL и SQLite синтаксис стандартного B-tree индекса совпадает,
-- не используется CONCURRENTLY, чтобы файл подходил для обоих движков.

-- 1. Q1 (история посылки по parcel_id, сортировка по id) и Q3 (последние 10 событий по parcel_id,
-- сортировка по event_time DESC, id DESC).
-- Составной индекс помогает быстро отобрать события конкретной посылки и упорядочить их.
CREATE INDEX IF NOT EXISTS idx_tracking_events_parcel_time_id
    ON tracking_events (parcel_id, event_time DESC, id DESC);

-- 2. Q5 (события заданного event_type за период [начало, конец), сортировка по id).
-- Помогает отфильтровать по event_type и сузить диапазон по event_time.
CREATE INDEX IF NOT EXISTS idx_tracking_events_type_time_id
    ON tracking_events (event_type, event_time, id);

-- 3. Q6 (три последних события каждого склада, сортировка внутри склада event_time DESC, id DESC).
-- Помогает группировать/оконно читать события по warehouse_id в нужном порядке.
CREATE INDEX IF NOT EXISTS idx_tracking_events_warehouse_time_id
    ON tracking_events (warehouse_id, event_time DESC, id DESC);

-- 4. Индекс по внешнему ключу parcels(customer_id) — полезен при проверках/соединениях с customers.
-- Для Q2 (выборка всех посылок со статусом 'delivered', ~75-90% строк) индекс по status сознательно
-- не добавляется (аргументированный отказ: широкая выборка, последовательное чтение выгоднее).
CREATE INDEX IF NOT EXISTS idx_parcels_customer_id
    ON parcels (customer_id);

-- Обновление статистики планировщика после создания индексов
ANALYZE;