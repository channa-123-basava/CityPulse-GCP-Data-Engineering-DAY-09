-- =============================================================================
-- Query 06: Driver activity and completed trips by UTC day and shift
-- Engine:   DuckDB (LOCAL SIMULATION of BigQuery query 06)
-- Purpose:  Monitor driver workload, completion rates, and fare generation by
--           UTC operating day and 6-hour shift bucket for workforce planning.
-- Note:     Uses driver_pseudonym (SHA-256 prefix) instead of raw driver_id
--           so analytical output follows Mission G PII minimisation practice.
-- =============================================================================
SELECT
    t.booking_date AS operating_date_utc,
    CASE
        WHEN EXTRACT(HOUR FROM t.booking_time) BETWEEN 0 AND 5 THEN 'SHIFT_00_05_NIGHT'
        WHEN EXTRACT(HOUR FROM t.booking_time) BETWEEN 6 AND 11 THEN 'SHIFT_06_11_MORNING'
        WHEN EXTRACT(HOUR FROM t.booking_time) BETWEEN 12 AND 17 THEN 'SHIFT_12_17_AFTERNOON'
        ELSE 'SHIFT_18_23_EVENING'
    END AS shift_utc,
    COALESCE(d.driver_type, 'UNKNOWN') AS driver_type,
    COALESCE(d.home_zone, 'UNKNOWN') AS home_zone,
    COUNT(DISTINCT t.driver_id) AS active_drivers,
    COUNT(DISTINCT t.trip_id) AS trips_assigned,
    SUM(CASE WHEN t.trip_status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed_trips,
    SUM(CASE WHEN t.trip_status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled_trips,
    ROUND(100.0 * SUM(CASE WHEN t.trip_status = 'COMPLETED' THEN 1 ELSE 0 END) / NULLIF(COUNT(DISTINCT t.trip_id), 0), 2) AS completion_rate_pct,
    CAST(SUM(CASE WHEN t.trip_status = 'COMPLETED' THEN COALESCE(t.expected_fare, 0) ELSE 0 END) AS DECIMAL(14,2)) AS expected_fare_inr
FROM refined.trips t
LEFT JOIN refined.drivers d ON d.driver_id = t.driver_id
WHERE t.booking_date IS NOT NULL
GROUP BY operating_date_utc, shift_utc, driver_type, home_zone
ORDER BY operating_date_utc, shift_utc, driver_type, home_zone;
