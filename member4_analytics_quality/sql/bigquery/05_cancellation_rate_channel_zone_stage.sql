-- =============================================================================
-- BigQuery Query 05 (Target SQL - NOT EXECUTED ON LIVE BIGQUERY)
-- Business Purpose: Cancellation rate by booking channel, zone & lifecycle stage.
-- =============================================================================
WITH base AS (
    SELECT
        COALESCE(t.booking_channel, 'UNKNOWN') AS booking_channel,
        COALESCE(t.pickup_zone, 'UNKNOWN') AS service_zone,
        t.trip_id,
        t.trip_status,
        COALESCE(lc.cancellation_lifecycle_stage, 'UNKNOWN') AS lifecycle_stage
    FROM `${PROJECT_ID}.citypulse_refined.trips` t
    LEFT JOIN `${PROJECT_ID}.citypulse_refined.trip_lifecycle` lc ON lc.trip_id = t.trip_id
    WHERE t.booking_date BETWEEN @start_date AND @end_date
)
SELECT
    booking_channel,
    service_zone,
    lifecycle_stage,
    COUNT(DISTINCT trip_id) AS trip_count,
    COUNTIF(trip_status = 'CANCELLED') AS cancelled_trips,
    COUNTIF(trip_status = 'COMPLETED') AS completed_trips,
    SUM(COUNT(DISTINCT trip_id)) OVER (PARTITION BY booking_channel, service_zone) AS channel_zone_total_trips,
    ROUND(
        100.0 * SAFE_DIVIDE(
            COUNTIF(trip_status = 'CANCELLED'),
            SUM(COUNT(DISTINCT trip_id)) OVER (PARTITION BY booking_channel, service_zone)
        ),
        2
    ) AS cancellation_rate_pct_of_channel_zone
FROM base
GROUP BY booking_channel, service_zone, lifecycle_stage
ORDER BY booking_channel, service_zone, lifecycle_stage;
