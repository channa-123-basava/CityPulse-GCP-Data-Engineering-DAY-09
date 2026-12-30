
USE citypulse_raw;

-- 1. Inspect duplicate GPS events
SELECT *
FROM gps_events
WHERE event_id IN (
    'GPS000004_03',
    'GPS000035_04'
)
ORDER BY event_id, event_time;


-- 2. Inspect invalid GPS coordinates
SELECT *
FROM gps_events
WHERE latitude IS NULL
   OR longitude IS NULL
   OR latitude NOT BETWEEN -90 AND 90
   OR longitude NOT BETWEEN -180 AND 180
LIMIT 150;


-- 3. Inspect orphan payment records
SELECT p.*
FROM payments p
LEFT JOIN trips t
    ON p.trip_id = t.trip_id
WHERE t.trip_id IS NULL
ORDER BY p.trip_id
LIMIT 150;


-- 4. Count orphan payments by payment status
SELECT
    p.payment_status,
    COUNT(*) AS orphan_payment_count
FROM payments p
LEFT JOIN trips t
    ON p.trip_id = t.trip_id
WHERE t.trip_id IS NULL
GROUP BY p.payment_status;


-- 5. Check whether orphan payments have matching transaction references
SELECT
    payment_id,
    trip_id,
    amount,
    payment_status,
    transaction_reference
FROM payments
WHERE trip_id NOT IN (
    SELECT trip_id FROM trips
)
LIMIT 100;
