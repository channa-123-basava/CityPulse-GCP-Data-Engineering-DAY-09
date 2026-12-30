-- =============================================================================
-- BigQuery Query 02 (Target SQL - NOT EXECUTED ON LIVE BIGQUERY)
-- Business Purpose: Average, median, and P95 pickup waiting time by service zone.
-- =============================================================================
WITH wait_times AS (
    SELECT
        COALESCE(pickup_zone, 'UNKNOWN') AS service_zone,
        TIMESTAMP_DIFF(trip_start_time, booking_time, SECOND) AS pickup_wait_seconds
    FROM `${PROJECT_ID}.citypulse_refined.trips`
    WHERE booking_date BETWEEN @start_date AND @end_date
      AND trip_status = 'COMPLETED'
      AND trip_start_time IS NOT NULL
      AND booking_time IS NOT NULL
      AND trip_start_time >= booking_time
)
SELECT
    service_zone,
    COUNT(*) AS completed_trips,
    ROUND(AVG(pickup_wait_seconds) / 60.0, 2) AS avg_pickup_wait_minutes,
    ROUND(APPROX_QUANTILES(pickup_wait_seconds, 100)[OFFSET(50)] / 60.0, 2) AS median_pickup_wait_minutes,
    ROUND(APPROX_QUANTILES(pickup_wait_seconds, 100)[OFFSET(95)] / 60.0, 2) AS p95_pickup_wait_minutes,
    ROUND(MIN(pickup_wait_seconds) / 60.0, 2) AS min_pickup_wait_minutes,
    ROUND(MAX(pickup_wait_seconds) / 60.0, 2) AS max_pickup_wait_minutes
FROM wait_times
GROUP BY service_zone
ORDER BY avg_pickup_wait_minutes DESC, service_zone;
