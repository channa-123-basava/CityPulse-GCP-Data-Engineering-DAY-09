-- =============================================================================
-- Query 11: Operational data-quality and pipeline-freshness scorecard
-- Engine:   DuckDB (LOCAL SIMULATION of BigQuery query 11)
-- Purpose:  Single-view operational audit query combining the latest DQ rule
--           outcomes, failure percentages, and quarantine counts.
-- =============================================================================
WITH latest_run AS (
    SELECT run_id
    FROM audit.dq_rule_results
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
    ROUND(100.0 * (q.records_evaluated - q.records_failed) / NULLIF(q.records_evaluated, 0), 4) AS pass_rate_pct,
    q.status,
    q.evaluated_at_utc
FROM audit.dq_rule_results q
JOIN latest_run lr ON lr.run_id = q.run_id
ORDER BY
    CASE q.status WHEN 'FAIL' THEN 1 WHEN 'WARN' THEN 2 ELSE 3 END,
    CASE q.severity WHEN 'CRITICAL' THEN 1 ELSE 2 END,
    q.rule_id;
