-- Q1:
SELECT id, warehouse_id, event_type, event_time
FROM tracking_events
WHERE parcel_id = :parcel_id
ORDER BY id;

-- Q2:
SELECT id, customer_id, status, weight_g
FROM parcels
WHERE status = 'delivered'
ORDER BY id;

-- Q3:
SELECT id, warehouse_id, event_type, event_time
FROM tracking_events
WHERE parcel_id = :parcel_id
ORDER BY event_time DESC, id DESC
LIMIT 10;

-- Q4:
SELECT w.id, w.name, COUNT(te.id) AS event_count, COUNT(DISTINCT te.parcel_id) AS unique_parcels
FROM warehouses w
JOIN tracking_events te ON w.id = te.warehouse_id
GROUP BY w.id, w.name
ORDER BY w.id;

-- Q5:
SELECT id, parcel_id, warehouse_id, event_type, event_time
FROM tracking_events
WHERE event_type = :event_type AND event_time >= :period_start AND event_time < :period_end
ORDER BY id;

-- Q6:
WITH ranked_events AS (
    SELECT warehouse_id,
           id AS event_id,
           parcel_id,
           event_time,
           ROW_NUMBER() OVER (
               PARTITION BY warehouse_id
               ORDER BY event_time DESC, id DESC
           ) AS position_in_warehouse
    FROM tracking_events
)
SELECT warehouse_id, event_id, parcel_id, event_time, position_in_warehouse
FROM ranked_events
WHERE position_in_warehouse <= 3
ORDER BY warehouse_id, position_in_warehouse;