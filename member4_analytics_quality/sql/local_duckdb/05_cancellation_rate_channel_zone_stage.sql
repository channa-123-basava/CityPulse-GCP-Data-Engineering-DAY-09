-- =============================================================================
-- Query 05: Cancellation rate by booking channel, service zone & lifecycle stage
-- Engine:   DuckDB (LOCAL SIMULATION of BigQuery query 05)
-- Purpose:  Attribute cancellations to channel, zone, and exact reconstructed
--           lifecycle stage (using refined.trip_lifecycle built from TRIP stream
--           events ordered by event_time, source_sequence, event_id).
-- =============================================================================
WITH base AS (
    SELECT
        COALESCE(t.booking_channel, 'UNKNOWN') AS booking_channel,
        COALESCE(t.pickup_zone, 'UNKNOWN') AS service_zone,
        t.trip_id,
        t.trip_status,
        COALESCE(lc.cancellation_lifecycle_stage, 'UNKNOWN') AS lifecycle_stage
    FROM refined.trips t
    LEFT JOIN refined.trip_lifecycle lc ON lc.trip_id = t.trip_id
)
SELECT
    booking_channel,
    service_zone,
    lifecycle_stage,
    COUNT(DISTINCT trip_id) AS trip_count,
    SUM(CASE WHEN trip_status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled_trips,
    SUM(CASE WHEN trip_status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed_trips,
    SUM(COUNT(DISTINCT trip_id)) OVER (PARTITION BY booking_channel, service_zone) AS channel_zone_total_trips,
    ROUND(
        100.0 * SUM(CASE WHEN trip_status = 'CANCELLED' THEN 1 ELSE 0 END)
        / NULLIF(SUM(COUNT(DISTINCT trip_id)) OVER (PARTITION BY booking_channel, service_zone), 0),
        2
    ) AS cancellation_rate_pct_of_channel_zone
FROM base
GROUP BY booking_channel, service_zone, lifecycle_stage
ORDER BY booking_channel, service_zone, lifecycle_stage;
