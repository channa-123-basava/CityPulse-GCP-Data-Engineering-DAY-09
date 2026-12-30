USE citypulse_refined;

-- 1. Clean trips table
CREATE TABLE IF NOT EXISTS trips LIKE citypulse_raw.trips;

-- 2. Clean vehicles table
CREATE TABLE IF NOT EXISTS vehicles LIKE citypulse_raw.vehicles;

-- 3. Clean drivers table
CREATE TABLE IF NOT EXISTS drivers LIKE citypulse_raw.drivers;

-- 4. Clean payments table
CREATE TABLE IF NOT EXISTS payments LIKE citypulse_raw.payments;

-- 5. Clean GPS events table
-- Add a primary key to prevent duplicate event IDs.
CREATE TABLE IF NOT EXISTS gps_events (
    event_id VARCHAR(40) PRIMARY KEY,
    trip_id VARCHAR(20),
    vehicle_id VARCHAR(20),
    event_time DATETIME,
    latitude DECIMAL(10,6),
    longitude DECIMAL(10,6),
    speed_kmph DECIMAL(8,2),
    heading DECIMAL(6,2),
    device_id VARCHAR(30)
);

-- 6. Clean service incidents table
CREATE TABLE IF NOT EXISTS service_incidents
LIKE citypulse_raw.service_incidents;

-- 7. Clean trip events table
CREATE TABLE IF NOT EXISTS trip_events
LIKE citypulse_raw.trip_events;

-- 8. Quarantine table for invalid GPS records
CREATE TABLE IF NOT EXISTS gps_events_rejected
LIKE citypulse_raw.gps_events;

-- 9. Quarantine table for duplicate GPS records
CREATE TABLE IF NOT EXISTS gps_events_duplicate
LIKE citypulse_raw.gps_events;

-- 10. Quarantine table for orphan payments
CREATE TABLE IF NOT EXISTS payments_orphaned
LIKE citypulse_raw.payments;

-- Verify refined tables
SHOW TABLES;