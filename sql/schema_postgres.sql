-- Схема базы данных ParcelTrack для PostgreSQL
-- Согласованное время в UTC (храним TIMESTAMP WITHOUT TIME ZONE в UTC или TIMESTAMPTZ с сессионным TimeZone = 'UTC')

SET TIME ZONE 'UTC';

DROP TABLE IF EXISTS tracking_events CASCADE;
DROP TABLE IF EXISTS parcels CASCADE;
DROP TABLE IF EXISTS warehouses CASCADE;
DROP TABLE IF EXISTS customers CASCADE;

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
    event_time TIMESTAMP NOT NULL
);
