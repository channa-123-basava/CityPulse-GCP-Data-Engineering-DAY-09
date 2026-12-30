-- =============================================================================
-- BigQuery Governance: Authorized Views & PII Masking (PROPOSED, NOT DEPLOYED)
-- Grants cp-analytics READ ONLY on citypulse_mart authorized views without
-- exposing raw rider_id, unmasked driver_id, or raw transaction references.
-- Note: In production, HMAC secret key is injected via Cloud KMS / Secret Manager.
-- =============================================================================

CREATE OR REPLACE VIEW `${PROJECT_ID}.citypulse_mart.v_approved_trips_masked` AS
SELECT
    trip_id,
    -- rider_id intentionally EXCLUDED from analytics surface
    CONCAT('DRV_', UPPER(SUBSTR(TO_HEX(SHA256(driver_id)), 1, 12))) AS driver_pseudonym,
    vehicle_id,
    pickup_zone,
    drop_zone,
    booking_date,
    booking_time,
    trip_status,
    expected_fare,
    booking_channel
FROM `${PROJECT_ID}.citypulse_refined.trips`
WHERE booking_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 730 DAY);

CREATE OR REPLACE VIEW `${PROJECT_ID}.citypulse_mart.v_approved_reconciliation_masked` AS
SELECT
    reconciliation_id,
    trip_id,
    -- Mask transaction_reference retaining last 4 characters only
    CASE
        WHEN transaction_reference IS NULL THEN NULL
        WHEN LENGTH(transaction_reference) <= 4 THEN REPEAT('*', LENGTH(transaction_reference))
        ELSE CONCAT(REPEAT('*', LENGTH(transaction_reference) - 4), RIGHT(transaction_reference, 4))
    END AS transaction_reference_masked,
    reconciliation_date,
    service_zone,
    payment_method,
    payment_status,
    trip_status,
    expected_fare,
    payment_amount,
    fare_variance,
    reconciliation_status,
    issue_severity
FROM `${PROJECT_ID}.citypulse_refined.payment_reconciliation_detail`
WHERE reconciliation_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 730 DAY);

-- IAM Grant (executed via Terraform/gcloud by cp-governance):
-- GRANT `roles/bigquery.dataViewer`
-- ON SCHEMA `${PROJECT_ID}.citypulse_mart`
-- TO "serviceAccount:cp-analytics@${PROJECT_ID}.iam.gserviceaccount.com";
