-- =============================================================================
-- BigQuery Query 01 (Target SQL - NOT EXECUTED ON LIVE BIGQUERY)
-- Business Purpose: Trips and booking demand by service zone and 5-minute UTC window.
-- Cost Control:     Explicit partition filter on booking_date + column pruning.
-- =============================================================================
WITH bucketed AS (
    SELECT
        TIMESTAMP_SECONDS(DIV(UNIX_SECONDS(booking_time), 300) * 300) AS window_start_utc,
        COALESCE(pickup_zone, 'UNKNOWN') AS service_zone,
        trip_id,
        trip_status,
        expected_fare
    FROM `${PROJECT_ID}.citypulse_refined.trips`
    WHERE booking_date BETWEEN @start_date AND @end_date
      AND booking_time IS NOT NULL
)
SELECT
    window_start_utc,
    service_zone,
    COUNT(DISTINCT trip_id) AS total_trips,
    COUNTIF(trip_status = 'COMPLETED') AS completed_trips,
    COUNTIF(trip_status = 'CANCELLED') AS cancelled_trips,
    ROUND(100.0 * SAFE_DIVIDE(COUNTIF(trip_status = 'COMPLETED'), COUNT(DISTINCT trip_id)), 2) AS completion_rate_pct,
    SUM(IF(trip_status = 'COMPLETED', COALESCE(expected_fare, 0), 0)) AS expected_fare_inr
FROM bucketed
GROUP BY window_start_utc, service_zone
ORDER BY window_start_utc, service_zone;
