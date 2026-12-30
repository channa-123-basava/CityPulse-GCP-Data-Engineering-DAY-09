-- =============================================================================
-- Query 03: Average trip duration by service zone
-- Engine:   DuckDB (LOCAL SIMULATION of BigQuery query 03)
-- Purpose:  Track ride duration (trip_start_time to trip_end_time) per pickup
--           zone to evaluate traffic congestion, ETA accuracy, and fare parity.
-- =============================================================================
SELECT
    COALESCE(pickup_zone, 'UNKNOWN') AS service_zone,
    COUNT(*) AS completed_trips,
    ROUND(AVG(trip_duration_seconds) / 60.0, 2) AS avg_trip_duration_minutes,
    ROUND(MEDIAN(trip_duration_seconds) / 60.0, 2) AS median_trip_duration_minutes,
    ROUND(QUANTILE_CONT(trip_duration_seconds, 0.95) / 60.0, 2) AS p95_trip_duration_minutes,
    ROUND(MIN(trip_duration_seconds) / 60.0, 2) AS min_trip_duration_minutes,
    ROUND(MAX(trip_duration_seconds) / 60.0, 2) AS max_trip_duration_minutes,
    ROUND(AVG(COALESCE(expected_fare, 0)), 2) AS avg_expected_fare_inr
FROM refined.trips
WHERE trip_status = 'COMPLETED'
  AND trip_duration_seconds IS NOT NULL
  AND trip_duration_seconds >= 0
GROUP BY service_zone
ORDER BY avg_trip_duration_minutes DESC, service_zone;
