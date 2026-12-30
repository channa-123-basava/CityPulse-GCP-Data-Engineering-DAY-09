USE citypulse_raw;

SELECT
    'trips' AS table_name,
    COUNT(*) AS total_records
FROM trips

UNION ALL

SELECT 'gps_events', COUNT(*) FROM gps_events
UNION ALL
SELECT 'payments', COUNT(*) FROM payments
UNION ALL
SELECT 'drivers', COUNT(*) FROM drivers
UNION ALL
SELECT 'vehicles', COUNT(*) FROM vehicles
UNION ALL
SELECT 'service_incidents', COUNT(*) FROM service_incidents
UNION ALL
SELECT 'trip_events', COUNT(*) FROM trip_events;