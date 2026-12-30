-- =============================================================================
-- CityPulse Day 09 - BigQuery Target DDL (PROPOSED, NOT DEPLOYED LOCALLY)
-- Purpose: Partitioned & clustered schemas for refined, quarantine, mart, audit.
-- Notes:   require_partition_filter = true enforces cost-safe query patterns.
--          Replace `${PROJECT_ID}` with the target GCP project ID upon deployment.
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS `${PROJECT_ID}.citypulse_refined`
OPTIONS (location = 'asia-south1', description = 'Refined deduplicated mobility datasets');

CREATE SCHEMA IF NOT EXISTS `${PROJECT_ID}.citypulse_quarantine`
OPTIONS (location = 'asia-south1', description = 'Quarantined invalid, duplicate, and orphan records');

CREATE SCHEMA IF NOT EXISTS `${PROJECT_ID}.citypulse_mart`
OPTIONS (location = 'asia-south1', description = 'Approved PII-masked analytics marts and trusted revenue');

CREATE SCHEMA IF NOT EXISTS `${PROJECT_ID}.citypulse_audit`
OPTIONS (location = 'asia-south1', description = 'Immutable DQ rule results, publication gate and run logs');

-- 1. Trips (partitioned by booking_date, clustered by pickup_zone, trip_status, trip_id)
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.citypulse_refined.trips` (
    trip_id          STRING NOT NULL,
    booking_id       STRING NOT NULL,
    rider_id         STRING,
    driver_id        STRING NOT NULL,
    vehicle_id       STRING NOT NULL,
    pickup_zone      STRING NOT NULL,
    drop_zone        STRING NOT NULL,
    booking_time     TIMESTAMP NOT NULL,
    trip_start_time  TIMESTAMP,
    trip_end_time    TIMESTAMP,
    booking_date     DATE NOT NULL,
    trip_status      STRING NOT NULL,
    expected_fare    NUMERIC(12, 2) NOT NULL,
    booking_channel  STRING NOT NULL
)
PARTITION BY booking_date
CLUSTER BY pickup_zone, trip_status, trip_id
OPTIONS (
    require_partition_filter = true,
    partition_expiration_days = 365,
    description = 'Clean trip snapshots; expected_fare sourced from Shared Baseline B1 trips.csv'
);

-- 2. Payments (partitioned by payment_date, clustered by payment_status, trip_id, transaction_reference)
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.citypulse_refined.payments` (
    payment_id             STRING NOT NULL,
    trip_id                STRING NOT NULL,
    payment_time           TIMESTAMP NOT NULL,
    payment_date           DATE NOT NULL,
    amount                 NUMERIC(12, 2) NOT NULL,
    payment_status         STRING NOT NULL,
    payment_method         STRING NOT NULL,
    transaction_reference  STRING NOT NULL
)
PARTITION BY payment_date
CLUSTER BY payment_status, trip_id, transaction_reference
OPTIONS (
    require_partition_filter = true,
    partition_expiration_days = 365,
    description = 'Deduplicated valid payments linked to existing trips'
);

-- 3. GPS Events (partitioned by event_date, clustered by vehicle_id, trip_id, event_id)
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.citypulse_refined.gps_events` (
    event_id        STRING NOT NULL,
    event_time      TIMESTAMP NOT NULL,
    event_date      DATE NOT NULL,
    schema_version  STRING,
    trip_id         STRING NOT NULL,
    vehicle_id      STRING NOT NULL,
    latitude        FLOAT64 NOT NULL,
    longitude       FLOAT64 NOT NULL,
    speed_kmph      FLOAT64 NOT NULL,
    heading         FLOAT64,
    device_id       STRING
)
PARTITION BY event_date
CLUSTER BY vehicle_id, trip_id, event_id
OPTIONS (
    require_partition_filter = true,
    partition_expiration_days = 365,
    description = 'Clean range-validated deduplicated GPS telemetry'
);

-- 4. Stream Events (partitioned by event_date, clustered by pickup_zone, event_type, trip_id)
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.citypulse_refined.stream_events` (
    event_id               STRING NOT NULL,
    event_type             STRING NOT NULL,
    event_time             TIMESTAMP NOT NULL,
    publish_time           TIMESTAMP NOT NULL,
    event_date             DATE NOT NULL,
    publish_lag_seconds    FLOAT64,
    lateness_bucket        STRING,
    trip_id                STRING,
    vehicle_id             STRING,
    driver_id              STRING,
    pickup_zone            STRING,
    trip_status            STRING,
    source_sequence        INT64,
    payment_id             STRING,
    amount                 NUMERIC(12, 2),
    payment_status         STRING,
    transaction_reference  STRING
)
PARTITION BY event_date
CLUSTER BY pickup_zone, event_type, trip_id
OPTIONS (
    require_partition_filter = true,
    partition_expiration_days = 365,
    description = 'Deduplicated stream envelopes (never summed together with batch totals)'
);

-- 5. Payment Reconciliation Detail (Mission E)
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.citypulse_refined.payment_reconciliation_detail` (
    reconciliation_id      STRING NOT NULL,
    payment_id             STRING,
    trip_id                STRING,
    transaction_reference  STRING,
    reconciliation_date    DATE NOT NULL,
    service_zone           STRING NOT NULL,
    payment_time           TIMESTAMP,
    payment_method         STRING,
    payment_status         STRING,
    trip_status            STRING,
    expected_fare          NUMERIC(12, 2),
    payment_amount         NUMERIC(12, 2),
    fare_variance          NUMERIC(12, 2),
    is_duplicate           BOOL NOT NULL,
    is_invalid_payment     BOOL NOT NULL,
    is_orphan              BOOL NOT NULL,
    reconciliation_status  STRING NOT NULL,
    issue_severity         STRING NOT NULL,
    reconciliation_note    STRING
)
PARTITION BY reconciliation_date
CLUSTER BY service_zone, reconciliation_status, trip_id
OPTIONS (
    require_partition_filter = true,
    partition_expiration_days = 730,
    description = 'Row-level payment reconciliation detail retaining quarantined exceptions'
);

-- 6. Trusted Revenue Daily Mart (protected by Mission E Publication Gate)
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.citypulse_mart.trusted_revenue_daily` (
    revenue_date                DATE NOT NULL,
    service_zone                STRING NOT NULL,
    completed_trips_reconciled  INT64 NOT NULL,
    paid_trips                  INT64 NOT NULL,
    expected_fare_inr           NUMERIC(14, 2) NOT NULL,
    certified_revenue_inr       NUMERIC(14, 2) NOT NULL,
    net_variance_inr            NUMERIC(14, 2) NOT NULL,
    approved_by_run_id          STRING NOT NULL,
    approved_at_utc             TIMESTAMP NOT NULL
)
PARTITION BY revenue_date
CLUSTER BY service_zone
OPTIONS (
    partition_expiration_days = 730,
    description = 'Certified revenue mart updated ONLY after publication gate reports APPROVED'
);
