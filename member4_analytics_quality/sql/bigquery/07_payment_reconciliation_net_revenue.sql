-- =============================================================================
-- BigQuery Query 07 (Target SQL - NOT EXECUTED ON LIVE BIGQUERY)
-- Business Purpose: Payment reconciliation and net revenue by day and service zone.
-- Cost Control:     Partition filter on reconciliation_date + clustered service_zone.
-- =============================================================================
SELECT
    reconciliation_date AS revenue_date_utc,
    service_zone,
    COUNTIF(trip_status = 'COMPLETED' AND NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment) AS completed_trips,
    COUNTIF(reconciliation_status = 'PAID') AS paid_exact_count,
    COUNTIF(reconciliation_status = 'UNPAID_TRIP') AS unpaid_count,
    COUNTIF(reconciliation_status = 'PARTIALLY_PAID') AS partial_count,
    COUNTIF(reconciliation_status = 'OVERPAID') AS overpaid_count,
    COUNTIF(reconciliation_status = 'DUPLICATE_PAYMENT') AS duplicate_excluded_count,
    COUNTIF(reconciliation_status = 'ORPHAN_PAYMENT') AS orphan_excluded_count,
    SUM(IF(NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment, COALESCE(expected_fare, 0), 0)) AS expected_fare_inr,
    SUM(IF(NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment AND payment_status IN ('SUCCESS', 'PARTIAL'), COALESCE(payment_amount, 0), 0)) AS collected_valid_revenue_inr,
    SUM(IF(is_duplicate, COALESCE(payment_amount, 0), 0)) AS duplicate_excluded_inr,
    SUM(IF(is_orphan, COALESCE(payment_amount, 0), 0)) AS orphan_excluded_inr,
    SUM(IF(NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment, COALESCE(fare_variance, 0), 0)) AS net_variance_inr
FROM `${PROJECT_ID}.citypulse_refined.payment_reconciliation_detail`
WHERE reconciliation_date BETWEEN @start_date AND @end_date
GROUP BY revenue_date_utc, service_zone
ORDER BY revenue_date_utc, service_zone;
