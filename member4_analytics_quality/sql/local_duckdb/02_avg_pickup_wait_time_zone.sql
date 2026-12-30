-- =============================================================================
-- Query 02: Average pickup waiting time by service zone
-- Engine:   DuckDB (LOCAL SIMULATION of BigQuery query 02)
-- Purpose:  Measure rider waiting time from booking_time to trip_start_time
--           across completed trips to detect dispatch bottlenecks by zone.
-- Note:     Cancelled trips have NULL trip_start_time and are excluded safely.
-- =============================================================================
SELECT
    COALESCE(pickup_zone, 'UNKNOWN') AS service_zone,
    COUNT(*) AS completed_trips,
    ROUND(AVG(pickup_wait_seconds) / 60.0, 2) AS avg_pickup_wait_minutes,
    ROUND(MEDIAN(pickup_wait_seconds) / 60.0, 2) AS median_pickup_wait_minutes,
    ROUND(QUANTILE_CONT(pickup_wait_seconds, 0.95) / 60.0, 2) AS p95_pickup_wait_minutes,
    ROUND(MIN(pickup_wait_seconds) / 60.0, 2) AS min_pickup_wait_minutes,
    ROUND(MAX(pickup_wait_seconds) / 60.0, 2) AS max_pickup_wait_minutes
FROM refined.trips
WHERE trip_status = 'COMPLETED'
  AND pickup_wait_seconds IS NOT NULL
  AND pickup_wait_seconds >= 0
GROUP BY service_zone
ORDER BY avg_pickup_wait_minutes DESC, service_zone;
