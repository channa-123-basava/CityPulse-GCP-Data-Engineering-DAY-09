-- =============================================================================
-- BigQuery Query 03 (Target SQL - NOT EXECUTED ON LIVE BIGQUERY)
-- Business Purpose: Average, median, and P95 trip duration by service zone.
-- =============================================================================
WITH durations AS (
    SELECT
        COALESCE(pickup_zone, 'UNKNOWN') AS service_zone,
        TIMESTAMP_DIFF(trip_end_time, trip_start_time, SECOND) AS trip_duration_seconds,
        COALESCE(expected_fare, 0) AS expected_fare
    FROM `${PROJECT_ID}.citypulse_refined.trips`
    WHERE booking_date BETWEEN @start_date AND @end_date
      AND trip_status = 'COMPLETED'
      AND trip_start_time IS NOT NULL
      AND trip_end_time IS NOT NULL
      AND trip_end_time >= trip_start_time
)
SELECT
    service_zone,
    COUNT(*) AS completed_trips,
    ROUND(AVG(trip_duration_seconds) / 60.0, 2) AS avg_trip_duration_minutes,
    ROUND(APPROX_QUANTILES(trip_duration_seconds, 100)[OFFSET(50)] / 60.0, 2) AS median_trip_duration_minutes,
    ROUND(APPROX_QUANTILES(trip_duration_seconds, 100)[OFFSET(95)] / 60.0, 2) AS p95_trip_duration_minutes,
    ROUND(MIN(trip_duration_seconds) / 60.0, 2) AS min_trip_duration_minutes,
    ROUND(MAX(trip_duration_seconds) / 60.0, 2) AS max_trip_duration_minutes,
    ROUND(AVG(expected_fare), 2) AS avg_expected_fare_inr
FROM durations
GROUP BY service_zone
ORDER BY avg_trip_duration_minutes DESC, service_zone;
