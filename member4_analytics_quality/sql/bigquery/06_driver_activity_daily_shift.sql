-- =============================================================================
-- BigQuery Query 06 (Target SQL - NOT EXECUTED ON LIVE BIGQUERY)
-- Business Purpose: Driver activity and completed trips by UTC day and shift.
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
    COUNTIF(t.trip_status = 'COMPLETED') AS completed_trips,
    COUNTIF(t.trip_status = 'CANCELLED') AS cancelled_trips,
    ROUND(100.0 * SAFE_DIVIDE(COUNTIF(t.trip_status = 'COMPLETED'), COUNT(DISTINCT t.trip_id)), 2) AS completion_rate_pct,
    SUM(IF(t.trip_status = 'COMPLETED', COALESCE(t.expected_fare, 0), 0)) AS expected_fare_inr
FROM `${PROJECT_ID}.citypulse_refined.trips` t
LEFT JOIN `${PROJECT_ID}.citypulse_refined.drivers` d ON d.driver_id = t.driver_id
WHERE t.booking_date BETWEEN @start_date AND @end_date
GROUP BY operating_date_utc, shift_utc, driver_type, home_zone
ORDER BY operating_date_utc, shift_utc, driver_type, home_zone;
