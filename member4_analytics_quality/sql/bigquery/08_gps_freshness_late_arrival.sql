-- =============================================================================
-- BigQuery Query 08 (Target SQL - NOT EXECUTED ON LIVE BIGQUERY)
-- Business Purpose: GPS event freshness and late-arrival distribution.
-- =============================================================================
WITH gps_stream AS (
    SELECT
        event_id,
        event_date,
        lateness_bucket,
        publish_lag_seconds,
        IF(publish_lag_seconds > 600, 1, 0) AS is_late_gt_10m
    FROM `${PROJECT_ID}.citypulse_refined.stream_events`
    WHERE event_date BETWEEN @start_date AND @end_date
      AND event_type = 'GPS'
)
SELECT
    event_date,
    lateness_bucket,
    COUNT(DISTINCT event_id) AS unique_gps_events,
    ROUND(100.0 * SAFE_DIVIDE(COUNT(DISTINCT event_id), SUM(COUNT(DISTINCT event_id)) OVER (PARTITION BY event_date)), 4) AS pct_of_daily_gps,
    SUM(is_late_gt_10m) AS late_gt_10m_count,
    ROUND(AVG(publish_lag_seconds), 2) AS avg_lag_seconds,
    ROUND(APPROX_QUANTILES(publish_lag_seconds, 100)[OFFSET(50)], 2) AS median_lag_seconds,
    ROUND(MAX(publish_lag_seconds), 2) AS max_lag_seconds
FROM gps_stream
GROUP BY event_date, lateness_bucket
ORDER BY event_date, avg_lag_seconds;
