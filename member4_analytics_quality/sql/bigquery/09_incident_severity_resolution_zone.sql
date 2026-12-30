-- =============================================================================
-- BigQuery Query 09 (Target SQL - NOT EXECUTED ON LIVE BIGQUERY)
-- Business Purpose: Incident severity and resolution time by service zone.
-- =============================================================================
SELECT
    COALESCE(service_zone, 'UNKNOWN') AS service_zone,
    severity,
    incident_type,
    COUNT(*) AS incident_count,
    COUNTIF(resolution_status = 'RESOLVED') AS resolved_count,
    COUNTIF(resolution_status = 'OPEN') AS open_count,
    ROUND(100.0 * SAFE_DIVIDE(COUNTIF(resolution_status = 'RESOLVED'), COUNT(*)), 2) AS resolution_rate_pct,
    ROUND(AVG(resolution_time_minutes), 2) AS avg_resolution_minutes,
    ROUND(APPROX_QUANTILES(resolution_time_minutes, 100)[SAFE_OFFSET(50)], 2) AS median_resolution_minutes,
    ROUND(APPROX_QUANTILES(resolution_time_minutes, 100)[SAFE_OFFSET(95)], 2) AS p95_resolution_minutes
FROM `${PROJECT_ID}.citypulse_refined.service_incidents`
WHERE incident_date BETWEEN @start_date AND @end_date
GROUP BY service_zone, severity, incident_type
ORDER BY service_zone, severity, incident_type;
