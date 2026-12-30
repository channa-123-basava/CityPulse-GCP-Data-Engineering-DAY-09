
USE citypulse_raw;

-- 1. Check missing values in important columns
SELECT
    'trips' AS table_name,
    SUM(trip_id IS NULL) AS missing_ids,
    SUM(driver_id IS NULL) AS missing_driver_ids,
    SUM(vehicle_id IS NULL) AS missing_vehicle_ids,
    SUM(booking_time IS NULL) AS missing_booking_times
FROM trips

UNION ALL

SELECT
    'gps_events',
    SUM(event_id IS NULL),
    SUM(trip_id IS NULL),
    SUM(vehicle_id IS NULL),
    SUM(event_time IS NULL)
FROM gps_events

UNION ALL

SELECT
    'payments',
    SUM(payment_id IS NULL),
    SUM(trip_id IS NULL),
    SUM(amount IS NULL),
    SUM(payment_time IS NULL)
FROM payments

UNION ALL

SELECT
    'trip_events',
    SUM(event_id IS NULL),
    SUM(trip_id IS NULL),
    SUM(event_type IS NULL),
    SUM(event_time IS NULL)
FROM trip_events;


-- 2. Check duplicate GPS event IDs
SELECT
    event_id,
    COUNT(*) AS duplicate_count
FROM gps_events
GROUP BY event_id
HAVING COUNT(*) > 1
ORDER BY duplicate_count DESC;


-- 3. Check duplicate trip IDs in GPS events
SELECT
    trip_id,
    COUNT(*) AS gps_event_count
FROM gps_events
GROUP BY trip_id
HAVING COUNT(*) > 1
ORDER BY gps_event_count DESC
LIMIT 20;


-- 4. Check invalid GPS coordinates
SELECT COUNT(*) AS invalid_gps_records
FROM gps_events
WHERE latitude IS NULL
   OR longitude IS NULL
   OR latitude NOT BETWEEN -90 AND 90
   OR longitude NOT BETWEEN -180 AND 180;


-- 5. Check negative GPS speed
SELECT COUNT(*) AS negative_speed_records
FROM gps_events
WHERE speed_kmph < 0;


-- 6. Check trip status distribution
SELECT
    trip_status,
    COUNT(*) AS total_trips
FROM trips
GROUP BY trip_status
ORDER BY total_trips DESC;


-- 7. Check payment status distribution
SELECT
    payment_status,
    COUNT(*) AS total_payments
FROM payments
GROUP BY payment_status
ORDER BY total_payments DESC;


-- 8. Check payment records without matching trips
SELECT COUNT(*) AS orphan_payment_records
FROM payments p
LEFT JOIN trips t
    ON p.trip_id = t.trip_id
WHERE t.trip_id IS NULL;


-- 9. Check GPS records without matching trips
SELECT COUNT(*) AS orphan_gps_records
FROM gps_events g
LEFT JOIN trips t
    ON g.trip_id = t.trip_id
WHERE t.trip_id IS NULL;


-- 10. Check trip events without matching trips
SELECT COUNT(*) AS orphan_trip_event_records
FROM trip_events e
LEFT JOIN trips t
    ON e.trip_id = t.trip_id
WHERE t.trip_id IS NULL;


-- 11. Check incident records without matching trips
SELECT COUNT(*) AS orphan_incident_records
FROM service_incidents i
LEFT JOIN trips t
    ON i.trip_id = t.trip_id
WHERE t.trip_id IS NULL;


-- 12. Check negative payment amounts
SELECT COUNT(*) AS negative_payment_records
FROM payments
WHERE amount < 0;
