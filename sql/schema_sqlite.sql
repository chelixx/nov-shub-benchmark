-- Схема базы данных ParcelTrack для SQLite
-- Время хранится в формате ISO 8601 UTC до секунды ('YYYY-MM-DDTHH:MM:SSZ') в TEXT

PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS tracking_events;
DROP TABLE IF EXISTS parcels;
DROP TABLE IF EXISTS warehouses;
DROP TABLE IF EXISTS customers;

CREATE TABLE customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE warehouses (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL
);

CREATE TABLE parcels (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    status TEXT NOT NULL CHECK (status IN ('created', 'in_transit', 'delivered')),
    weight_g INTEGER NOT NULL CHECK (weight_g > 0)
);

CREATE TABLE tracking_events (
    id INTEGER PRIMARY KEY,
    parcel_id INTEGER NOT NULL REFERENCES parcels(id),
    warehouse_id INTEGER NOT NULL REFERENCES warehouses(id),
    event_type TEXT NOT NULL,
    event_time TEXT NOT NULL
);