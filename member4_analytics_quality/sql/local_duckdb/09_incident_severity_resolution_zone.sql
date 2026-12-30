-- =============================================================================
-- Query 09: Incident severity and resolution time by service zone
-- Engine:   DuckDB (LOCAL SIMULATION of BigQuery query 09)
-- Purpose:  Track operational incident volume, open vs resolved backlog, and
--           mean/P95 resolution time (minutes) per zone and severity level.
-- Note:     Blank resolution_time indicates OPEN incident (excluded from AVG).
-- =============================================================================
SELECT
    COALESCE(service_zone, 'UNKNOWN') AS service_zone,
    severity,
    incident_type,
    COUNT(*) AS incident_count,
    SUM(CASE WHEN resolution_status = 'RESOLVED' THEN 1 ELSE 0 END) AS resolved_count,
    SUM(CASE WHEN resolution_status = 'OPEN' THEN 1 ELSE 0 END) AS open_count,
    ROUND(100.0 * SUM(CASE WHEN resolution_status = 'RESOLVED' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS resolution_rate_pct,
    ROUND(AVG(resolution_time_minutes), 2) AS avg_resolution_minutes,
    ROUND(MEDIAN(resolution_time_minutes), 2) AS median_resolution_minutes,
    ROUND(QUANTILE_CONT(resolution_time_minutes, 0.95), 2) AS p95_resolution_minutes
FROM refined.service_incidents
GROUP BY service_zone, severity, incident_type
ORDER BY service_zone, severity, incident_type;
