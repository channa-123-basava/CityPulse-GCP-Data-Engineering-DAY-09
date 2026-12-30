-- =============================================================================
-- BigQuery Cost Optimisation Comparison (Dry-Run Template - NOT DEPLOYED)
-- Usage:   Run with `bq query --dry_run --use_legacy_sql=false` when GCP is available
--          to capture real totalBytesProcessed job statistics.
-- =============================================================================

-- [ANTI-PATTERN] Full table scan with SELECT * (NO partition filter, NO column pruning)
-- Expect highest bytes processed; blocked by require_partition_filter = true in DDL.
SELECT *
FROM `${PROJECT_ID}.citypulse_refined.stream_events`;

-- [OPTIMISED - STEP 1] Partition filter (single UTC day) + explicit columns only
SELECT
    event_date,
    pickup_zone,
    event_type,
    COUNT(DISTINCT event_id) AS unique_events
FROM `${PROJECT_ID}.citypulse_refined.stream_events`
WHERE event_date = DATE '2026-12-22'
GROUP BY event_date, pickup_zone, event_type;

-- [OPTIMISED - STEP 2] Partition filter + Clustered columns (pickup_zone, event_type)
SELECT
    event_date,
    pickup_zone,
    event_type,
    COUNT(DISTINCT event_id) AS unique_events
FROM `${PROJECT_ID}.citypulse_refined.stream_events`
WHERE event_date = DATE '2026-12-22'
  AND pickup_zone = 'North'
  AND event_type = 'TRIP'
GROUP BY event_date, pickup_zone, event_type;

-- [AUDIT] Actual BigQuery bytes processed per query job (run by cp-governance):
-- SELECT creation_time, user_email, total_bytes_billed, total_slot_ms,
--        ROUND(total_bytes_billed / POW(1024, 4) * 6.25, 6) AS est_usd_on_demand,
--        query
-- FROM `region-asia-south1`.INFORMATION_SCHEMA.JOBS_BY_PROJECT
-- WHERE creation_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 7 DAY)
-- ORDER BY total_bytes_billed DESC
-- LIMIT 25;
