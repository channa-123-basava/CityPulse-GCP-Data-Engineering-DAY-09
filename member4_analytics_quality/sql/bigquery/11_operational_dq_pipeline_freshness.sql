-- =============================================================================
-- BigQuery Query 11 (Target SQL - NOT EXECUTED ON LIVE BIGQUERY)
-- Business Purpose: Operational DQ rule scorecard for the latest pipeline run.
-- =============================================================================
WITH latest_run AS (
    SELECT run_id
    FROM `${PROJECT_ID}.citypulse_audit.dq_rule_results`
    ORDER BY evaluated_at_utc DESC
    LIMIT 1
)
SELECT
    q.run_id,
    q.rule_id,
    q.dataset,
    q.category,
    q.severity,
    q.rule_name,
    q.records_evaluated,
    q.records_failed,
    ROUND(100.0 * SAFE_DIVIDE(q.records_evaluated - q.records_failed, q.records_evaluated), 4) AS pass_rate_pct,
    q.status,
    q.evaluated_at_utc
FROM `${PROJECT_ID}.citypulse_audit.dq_rule_results` q
JOIN latest_run lr ON lr.run_id = q.run_id
ORDER BY
    CASE q.status WHEN 'FAIL' THEN 1 WHEN 'WARN' THEN 2 ELSE 3 END,
    CASE q.severity WHEN 'CRITICAL' THEN 1 ELSE 2 END,
    q.rule_id;
