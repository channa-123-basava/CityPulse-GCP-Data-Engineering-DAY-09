
USE citypulse_refined;

-- =====================================================
-- 1. RESET DERIVED TABLES
-- Safe to rerun: only refined-layer tables are cleared.
-- Raw source tables remain unchanged.
-- =====================================================

DELETE FROM trips;
DELETE FROM vehicles;
DELETE FROM drivers;
DELETE FROM payments;
DELETE FROM gps_events;
DELETE FROM gps_events_rejected;
DELETE FROM gps_events_duplicate;
DELETE FROM payments_orphaned;
DELETE FROM service_incidents;
DELETE FROM trip_events;


-- =====================================================
-- 2. LOAD MASTER AND TRANSACTION TABLES
-- =====================================================

INSERT INTO trips
SELECT * FROM citypulse_raw.trips;

INSERT INTO vehicles
SELECT * FROM citypulse_raw.vehicles;

INSERT INTO drivers
SELECT * FROM citypulse_raw.drivers;

INSERT INTO service_incidents
SELECT * FROM citypulse_raw.service_incidents;

INSERT INTO trip_events
SELECT * FROM citypulse_raw.trip_events;


-- =====================================================
-- 3. QUARANTINE INVALID GPS RECORDS
-- Invalid if coordinates are NULL or outside valid ranges.
-- =====================================================

INSERT INTO gps_events_rejected
SELECT *
FROM citypulse_raw.gps_events
WHERE latitude IS NULL
   OR longitude IS NULL
   OR latitude NOT BETWEEN -90 AND 90
   OR longitude NOT BETWEEN -180 AND 180;


-- =====================================================
-- 4. QUARANTINE DUPLICATE VALID GPS EVENTS
-- Keep the first occurrence; quarantine later copies.
-- =====================================================

INSERT INTO gps_events_duplicate (
    event_id,
    trip_id,
    vehicle_id,
    event_time,
    latitude,
    longitude,
    speed_kmph,
    heading,
    device_id
)
SELECT
    event_id,
    trip_id,
    vehicle_id,
    event_time,
    latitude,
    longitude,
    speed_kmph,
    heading,
    device_id
FROM (
    SELECT
        event_id,
        trip_id,
        vehicle_id,
        event_time,
        latitude,
        longitude,
        speed_kmph,
        heading,
        device_id,
        ROW_NUMBER() OVER (
            PARTITION BY event_id
            ORDER BY event_time
        ) AS row_num
    FROM citypulse_raw.gps_events
    WHERE latitude IS NOT NULL
      AND longitude IS NOT NULL
      AND latitude BETWEEN -90 AND 90
      AND longitude BETWEEN -180 AND 180
) ranked_gps
WHERE row_num > 1;


-- =====================================================
-- 5. LOAD CLEAN, DEDUPLICATED GPS EVENTS
-- One valid record per event_id.
-- =====================================================

INSERT INTO gps_events (
    event_id,
    trip_id,
    vehicle_id,
    event_time,
    latitude,
    longitude,
    speed_kmph,
    heading,
    device_id
)
SELECT
    event_id,
    trip_id,
    vehicle_id,
    event_time,
    latitude,
    longitude,
    speed_kmph,
    heading,
    device_id
FROM (
    SELECT
        event_id,
        trip_id,
        vehicle_id,
        event_time,
        latitude,
        longitude,
        speed_kmph,
        heading,
        device_id,
        ROW_NUMBER() OVER (
            PARTITION BY event_id
            ORDER BY event_time
        ) AS row_num
    FROM citypulse_raw.gps_events
    WHERE latitude IS NOT NULL
      AND longitude IS NOT NULL
      AND latitude BETWEEN -90 AND 90
      AND longitude BETWEEN -180 AND 180
) ranked_gps
WHERE row_num = 1;


-- =====================================================
-- 6. QUARANTINE ORPHAN PAYMENTS
-- Payments without a matching trip.
-- =====================================================

INSERT INTO payments_orphaned
SELECT p.*
FROM citypulse_raw.payments p
WHERE NOT EXISTS (
    SELECT 1
    FROM citypulse_raw.trips t
    WHERE t.trip_id = p.trip_id
);


-- =====================================================
-- 7. LOAD VALID PAYMENTS
-- Only payments linked to an existing trip.
-- =====================================================

INSERT INTO payments
SELECT p.*
FROM citypulse_raw.payments p
WHERE EXISTS (
    SELECT 1
    FROM citypulse_raw.trips t
    WHERE t.trip_id = p.trip_id
);


-- =====================================================
-- 8. VERIFY REFINED TABLE COUNTS
-- =====================================================

SELECT 'trips' AS table_name, COUNT(*) AS total_records FROM trips
UNION ALL
SELECT 'vehicles', COUNT(*) FROM vehicles
UNION ALL
SELECT 'drivers', COUNT(*) FROM drivers
UNION ALL
SELECT 'payments', COUNT(*) FROM payments
UNION ALL
SELECT 'gps_events', COUNT(*) FROM gps_events
UNION ALL
SELECT 'gps_events_rejected', COUNT(*) FROM gps_events_rejected
UNION ALL
SELECT 'gps_events_duplicate', COUNT(*) FROM gps_events_duplicate
UNION ALL
SELECT 'payments_orphaned', COUNT(*) FROM payments_orphaned
UNION ALL
SELECT 'service_incidents', COUNT(*) FROM service_incidents
UNION ALL
SELECT 'trip_events', COUNT(*) FROM trip_events;
