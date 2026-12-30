-- =============================================================================
-- Query 01: Trips and booking demand by service zone and 5-minute UTC interval
-- Engine:   DuckDB (LOCAL SIMULATION of BigQuery query 01)
-- Purpose:  Quantify ride demand bursts at 5-minute granularity per pickup zone
--           to support surge staffing and real-time fleet allocation.
-- Note:     Uses refined.trips (1 row per trip_id) so stream replays never
--           inflate booking demand.
-- =============================================================================
WITH bucketed AS (
    SELECT
        time_bucket(INTERVAL '5 minutes', booking_time) AS window_start_utc,
        COALESCE(pickup_zone, 'UNKNOWN') AS service_zone,
        trip_id,
        trip_status,
        expected_fare
    FROM refined.trips
    WHERE booking_time IS NOT NULL
)
SELECT
    window_start_utc,
    service_zone,
    COUNT(DISTINCT trip_id) AS total_trips,
    SUM(CASE WHEN trip_status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed_trips,
    SUM(CASE WHEN trip_status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled_trips,
    ROUND(100.0 * SUM(CASE WHEN trip_status = 'COMPLETED' THEN 1 ELSE 0 END) / NULLIF(COUNT(DISTINCT trip_id), 0), 2) AS completion_rate_pct,
    CAST(SUM(CASE WHEN trip_status = 'COMPLETED' THEN COALESCE(expected_fare, 0) ELSE 0 END) AS DECIMAL(14,2)) AS expected_fare_inr
FROM bucketed
GROUP BY window_start_utc, service_zone
ORDER BY window_start_utc, service_zone;
