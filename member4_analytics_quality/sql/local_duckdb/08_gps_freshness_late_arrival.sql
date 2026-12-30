-- =============================================================================
-- Query 08: GPS event freshness and late-arrival distribution
-- Engine:   DuckDB (LOCAL SIMULATION of BigQuery query 08)
-- Purpose:  Quantify publish_time minus event_time latency for deduplicated GPS
--           stream events to verify watermark and 600s allowed-lateness policy.
-- Note:     Uses refined.stream_events (event_type='GPS'), deduplicated by event_id.
-- =============================================================================
WITH gps_stream AS (
    SELECT
        event_id,
        event_date,
        lateness_bucket,
        publish_lag_seconds,
        CASE WHEN publish_lag_seconds > 600 THEN 1 ELSE 0 END AS is_late_gt_10m
    FROM refined.stream_events
    WHERE event_type = 'GPS'
)
SELECT
    event_date,
    lateness_bucket,
    COUNT(DISTINCT event_id) AS unique_gps_events,
    ROUND(100.0 * COUNT(DISTINCT event_id) / NULLIF(SUM(COUNT(DISTINCT event_id)) OVER (PARTITION BY event_date), 0), 4) AS pct_of_daily_gps,
    SUM(is_late_gt_10m) AS late_gt_10m_count,
    ROUND(AVG(publish_lag_seconds), 2) AS avg_lag_seconds,
    ROUND(MEDIAN(publish_lag_seconds), 2) AS median_lag_seconds,
    ROUND(MAX(publish_lag_seconds), 2) AS max_lag_seconds
FROM gps_stream
GROUP BY event_date, lateness_bucket
ORDER BY event_date, avg_lag_seconds;
