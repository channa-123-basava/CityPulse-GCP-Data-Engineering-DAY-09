-- =============================================================================
-- Query 07: Payment reconciliation and net revenue by day and service zone
-- Engine:   DuckDB (LOCAL SIMULATION of BigQuery query 07)
-- Purpose:  Provide daily zone-level financial reconciliation separating valid
--           collected revenue, exact-matched fares, excluded duplicates, and
--           excluded orphan payments (never double counting replays).
-- =============================================================================
SELECT
    reconciliation_date AS revenue_date_utc,
    service_zone,
    SUM(CASE WHEN trip_status = 'COMPLETED' AND NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment THEN 1 ELSE 0 END) AS completed_trips,
    SUM(CASE WHEN reconciliation_status = 'PAID' THEN 1 ELSE 0 END) AS paid_exact_count,
    SUM(CASE WHEN reconciliation_status = 'UNPAID_TRIP' THEN 1 ELSE 0 END) AS unpaid_count,
    SUM(CASE WHEN reconciliation_status = 'PARTIALLY_PAID' THEN 1 ELSE 0 END) AS partial_count,
    SUM(CASE WHEN reconciliation_status = 'OVERPAID' THEN 1 ELSE 0 END) AS overpaid_count,
    SUM(CASE WHEN reconciliation_status = 'DUPLICATE_PAYMENT' THEN 1 ELSE 0 END) AS duplicate_excluded_count,
    SUM(CASE WHEN reconciliation_status = 'ORPHAN_PAYMENT' THEN 1 ELSE 0 END) AS orphan_excluded_count,
    CAST(SUM(CASE WHEN NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment THEN expected_fare ELSE 0 END) AS DECIMAL(14,2)) AS expected_fare_inr,
    CAST(SUM(CASE WHEN NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment AND payment_status IN ('SUCCESS', 'PARTIAL') THEN payment_amount ELSE 0 END) AS DECIMAL(14,2)) AS collected_valid_revenue_inr,
    CAST(SUM(CASE WHEN is_duplicate THEN payment_amount ELSE 0 END) AS DECIMAL(14,2)) AS duplicate_excluded_inr,
    CAST(SUM(CASE WHEN is_orphan THEN payment_amount ELSE 0 END) AS DECIMAL(14,2)) AS orphan_excluded_inr,
    CAST(SUM(CASE WHEN NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment THEN COALESCE(fare_variance, 0) ELSE 0 END) AS DECIMAL(14,2)) AS net_variance_inr
FROM refined.payment_reconciliation_detail
GROUP BY revenue_date_utc, service_zone
ORDER BY revenue_date_utc, service_zone;
