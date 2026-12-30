USE citypulse_refined;

DROP TABLE IF EXISTS trip_lifecycle;
CREATE TABLE trip_lifecycle (
    trip_id VARCHAR(20) PRIMARY KEY,
    trip_status VARCHAR(20),
    booked_at DATETIME,
    driver_assigned_at DATETIME,
    arrived_at DATETIME,
    started_at DATETIME,
    completed_at DATETIME,
    cancelled_at DATETIME,
    source_event_count INT,
    distinct_event_type_count INT,
    duplicate_replay_count INT,
    invalid_transition_count INT,
    missing_required_event_count INT,
    lifecycle_duration_seconds INT,
    lifecycle_status VARCHAR(30)
);

INSERT INTO trip_lifecycle (
    trip_id,
    trip_status,
    booked_at,
    driver_assigned_at,
    arrived_at,
    started_at,
    completed_at,
    cancelled_at,
    source_event_count,
    distinct_event_type_count,
    duplicate_replay_count,
    invalid_transition_count,
    missing_required_event_count,
    lifecycle_duration_seconds,
    lifecycle_status
)
WITH deduped AS (
    SELECT *
    FROM (
        SELECT
            te.*,
            ROW_NUMBER() OVER (
                PARTITION BY te.event_id
                ORDER BY te.event_time, te.source_sequence
            ) AS event_row_number
        FROM trip_events te
    ) ranked
    WHERE event_row_number = 1
),
event_summary AS (
    SELECT
        trip_id,
        COUNT(*) AS source_event_count,
        COUNT(DISTINCT event_type) AS distinct_event_type_count,
        COUNT(*) - COUNT(DISTINCT event_id) AS duplicate_replay_count,
        MAX(CASE WHEN event_type = 'BOOKED' THEN event_time END) AS booked_at,
        MAX(CASE WHEN event_type = 'DRIVER_ASSIGNED' THEN event_time END) AS driver_assigned_at,
        MAX(CASE WHEN event_type = 'ARRIVED' THEN event_time END) AS arrived_at,
        MAX(CASE WHEN event_type = 'STARTED' THEN event_time END) AS started_at,
        MAX(CASE WHEN event_type = 'COMPLETED' THEN event_time END) AS completed_at,
        MAX(CASE WHEN event_type = 'CANCELLED' THEN event_time END) AS cancelled_at
    FROM deduped
    GROUP BY trip_id
),
ordered_events AS (
    SELECT
        trip_id,
        event_id,
        event_time,
        source_sequence,
        LAG(event_time) OVER (
            PARTITION BY trip_id
            ORDER BY source_sequence, event_time, event_id
        ) AS previous_event_time
    FROM deduped
),
transition_issues AS (
    SELECT
        trip_id,
        SUM(CASE WHEN event_time < previous_event_time THEN 1 ELSE 0 END) AS invalid_transition_count
    FROM ordered_events
    GROUP BY trip_id
)
SELECT
    t.trip_id,
    t.trip_status,
    es.booked_at,
    es.driver_assigned_at,
    es.arrived_at,
    es.started_at,
    es.completed_at,
    es.cancelled_at,
    es.source_event_count,
    es.distinct_event_type_count,
    es.duplicate_replay_count,
    COALESCE(ti.invalid_transition_count, 0),
    CASE
        WHEN t.trip_status = 'COMPLETED'
            THEN (
                CASE WHEN es.booked_at IS NULL THEN 1 ELSE 0 END +
                CASE WHEN es.driver_assigned_at IS NULL THEN 1 ELSE 0 END +
                CASE WHEN es.arrived_at IS NULL THEN 1 ELSE 0 END +
                CASE WHEN es.started_at IS NULL THEN 1 ELSE 0 END +
                CASE WHEN es.completed_at IS NULL THEN 1 ELSE 0 END
            )
        WHEN t.trip_status = 'CANCELLED'
            THEN (
                CASE WHEN es.booked_at IS NULL THEN 1 ELSE 0 END +
                CASE WHEN es.cancelled_at IS NULL THEN 1 ELSE 0 END
            )
        ELSE 0
    END,
    CASE
        WHEN t.trip_status = 'COMPLETED' AND es.completed_at IS NOT NULL
            THEN TIMESTAMPDIFF(SECOND, es.started_at, es.completed_at)
        WHEN t.trip_status = 'CANCELLED' AND es.cancelled_at IS NOT NULL
            THEN TIMESTAMPDIFF(SECOND, es.booked_at, es.cancelled_at)
        ELSE NULL
    END,
    CASE
        WHEN COALESCE(ti.invalid_transition_count, 0) > 0
            THEN 'INVALID_TRANSITION'
        WHEN t.trip_status = 'COMPLETED'
             AND es.booked_at IS NOT NULL
             AND es.driver_assigned_at IS NOT NULL
             AND es.arrived_at IS NOT NULL
             AND es.started_at IS NOT NULL
             AND es.completed_at IS NOT NULL
             AND es.completed_at >= es.started_at
            THEN 'COMPLETED'
        WHEN t.trip_status = 'CANCELLED'
             AND es.booked_at IS NOT NULL
             AND es.cancelled_at IS NOT NULL
             AND es.cancelled_at >= es.booked_at
            THEN 'CANCELLED'
        ELSE 'INCOMPLETE_LIFECYCLE'
    END
FROM trips t
LEFT JOIN event_summary es ON es.trip_id = t.trip_id
LEFT JOIN transition_issues ti ON ti.trip_id = t.trip_id;

DROP TABLE IF EXISTS payment_reconciliation;
CREATE TABLE payment_reconciliation (
    reconciliation_id VARCHAR(60) PRIMARY KEY,
    trip_id VARCHAR(20),
    payment_id VARCHAR(30),
    payment_time DATETIME,
    payment_status VARCHAR(20),
    payment_method VARCHAR(30),
    transaction_reference VARCHAR(80),
    payment_amount DECIMAL(12,2),
    estimated_fare DECIMAL(12,2),
    fare_difference DECIMAL(12,2),
    payment_count_for_trip INT,
    trip_status VARCHAR(20),
    reconciliation_status VARCHAR(40)
);

INSERT INTO payment_reconciliation
WITH valid_payments AS (
    SELECT
        p.*,
        t.trip_status,
        t.estimated_fare,
        COUNT(*) OVER (PARTITION BY p.trip_id) AS payment_count_for_trip,
        COUNT(*) OVER (PARTITION BY p.transaction_reference) AS transaction_reference_count
    FROM payments p
    JOIN trips t ON t.trip_id = p.trip_id
),
orphan_payments AS (
    SELECT
        p.*,
        NULL AS trip_status,
        NULL AS estimated_fare,
        0 AS payment_count_for_trip,
        COUNT(*) OVER (PARTITION BY p.transaction_reference) AS transaction_reference_count
    FROM payments_orphaned p
),
payment_rows AS (
    SELECT * FROM valid_payments
    UNION ALL
    SELECT * FROM orphan_payments
),
classified_payments AS (
    SELECT
        pr.*,
        CASE
            WHEN trip_status IS NULL THEN 'ORPHAN_PAYMENT'
            WHEN transaction_reference_count > 1 THEN 'POTENTIAL_DUPLICATE_TRANSACTION'
            WHEN payment_count_for_trip > 1 THEN 'MULTIPLE_PAYMENTS_FOR_TRIP'
            WHEN payment_status = 'SUCCESS' AND ABS(payment_amount - estimated_fare) <= 0.01
                THEN 'SUCCESS_FARE_MATCH'
            WHEN payment_status = 'SUCCESS'
                THEN 'SUCCESS_FARE_MISMATCH'
            WHEN payment_status = 'FAILED'
                THEN 'FAILED_PAYMENT'
            WHEN payment_status = 'PARTIAL'
                THEN 'PARTIAL_PAYMENT'
            ELSE 'UNKNOWN_PAYMENT_STATUS'
        END AS reconciliation_status
    FROM (
        SELECT
            payment_id,
            trip_id,
            payment_time,
            payment_status,
            payment_method,
            transaction_reference,
            amount AS payment_amount,
            estimated_fare,
            CASE WHEN estimated_fare IS NULL THEN NULL ELSE amount - estimated_fare END AS fare_difference,
            payment_count_for_trip,
            trip_status,
            transaction_reference_count
        FROM payment_rows
    ) pr
),
unpaid_completed AS (
    SELECT
        CONCAT('UNPAID:', t.trip_id) AS reconciliation_id,
        t.trip_id,
        NULL AS payment_id,
        NULL AS payment_time,
        NULL AS payment_status,
        NULL AS payment_method,
        NULL AS transaction_reference,
        NULL AS payment_amount,
        t.estimated_fare,
        NULL AS fare_difference,
        0 AS payment_count_for_trip,
        t.trip_status,
        'UNPAID_COMPLETED_TRIP' AS reconciliation_status
    FROM trips t
    LEFT JOIN payments p ON p.trip_id = t.trip_id
    WHERE t.trip_status = 'COMPLETED'
      AND p.payment_id IS NULL
)
SELECT
    payment_id AS reconciliation_id,
    trip_id,
    payment_id,
    payment_time,
    payment_status,
    payment_method,
    transaction_reference,
    payment_amount,
    estimated_fare,
    fare_difference,
    payment_count_for_trip,
    trip_status,
    reconciliation_status
FROM classified_payments
UNION ALL
SELECT * FROM unpaid_completed;

USE citypulse_mart;

DROP TABLE IF EXISTS daily_trip_volume;
CREATE TABLE daily_trip_volume AS
SELECT DATE(booking_time) AS trip_date, COUNT(*) AS trip_count,
       SUM(trip_status='COMPLETED') AS completed_count,
       SUM(trip_status='CANCELLED') AS cancelled_count
FROM citypulse_refined.trips GROUP BY DATE(booking_time);

DROP TABLE IF EXISTS trips_by_pickup_zone;
CREATE TABLE trips_by_pickup_zone AS
SELECT pickup_zone, COUNT(*) AS trip_count,
       SUM(trip_status='COMPLETED') AS completed_count,
       SUM(trip_status='CANCELLED') AS cancelled_count
FROM citypulse_refined.trips GROUP BY pickup_zone;

DROP TABLE IF EXISTS trips_by_drop_zone;
CREATE TABLE trips_by_drop_zone AS
SELECT drop_zone, COUNT(*) AS trip_count,
       SUM(trip_status='COMPLETED') AS completed_count,
       SUM(trip_status='CANCELLED') AS cancelled_count
FROM citypulse_refined.trips GROUP BY drop_zone;

DROP TABLE IF EXISTS revenue_by_date;
CREATE TABLE revenue_by_date AS
SELECT DATE(p.payment_time) AS payment_date,
       COUNT(*) AS payment_count,
       SUM(p.amount) AS total_payment_amount,
       SUM(CASE WHEN p.payment_status='SUCCESS' THEN p.amount ELSE 0 END) AS successful_amount,
       SUM(CASE WHEN p.payment_status='PARTIAL' THEN p.amount ELSE 0 END) AS partial_amount
FROM citypulse_refined.payments p GROUP BY DATE(p.payment_time);

DROP TABLE IF EXISTS revenue_by_payment_status;
CREATE TABLE revenue_by_payment_status AS
SELECT payment_status,
       COUNT(*) AS payment_count,
       SUM(amount) AS total_amount,
       AVG(amount) AS average_amount,
       MIN(amount) AS minimum_amount,
       MAX(amount) AS maximum_amount
FROM citypulse_refined.payments GROUP BY payment_status;

DROP TABLE IF EXISTS driver_performance;
CREATE TABLE driver_performance AS
SELECT d.driver_id, d.driver_type, d.home_zone,
       COUNT(t.trip_id) AS trip_count,
       SUM(t.trip_status='COMPLETED') AS completed_count,
       SUM(t.trip_status='CANCELLED') AS cancelled_count,
       AVG(t.estimated_fare) AS average_estimated_fare
FROM citypulse_refined.drivers d
LEFT JOIN citypulse_refined.trips t ON t.driver_id=d.driver_id
GROUP BY d.driver_id, d.driver_type, d.home_zone;

DROP TABLE IF EXISTS vehicle_utilization;
CREATE TABLE vehicle_utilization AS
SELECT v.vehicle_id, v.vehicle_type, v.service_zone,
       COUNT(DISTINCT t.trip_id) AS trip_count,
       COUNT(g.event_id) AS gps_event_count,
       AVG(g.speed_kmph) AS average_gps_speed
FROM citypulse_refined.vehicles v
LEFT JOIN citypulse_refined.trips t ON t.vehicle_id=v.vehicle_id
LEFT JOIN citypulse_refined.gps_events g ON g.vehicle_id=v.vehicle_id
GROUP BY v.vehicle_id, v.vehicle_type, v.service_zone;

DROP TABLE IF EXISTS completion_cancellation_rates;
CREATE TABLE completion_cancellation_rates AS
SELECT
    COUNT(*) AS total_trips,
    SUM(trip_status='COMPLETED') AS completed_trips,
    SUM(trip_status='CANCELLED') AS cancelled_trips,
    ROUND(100 * SUM(trip_status='COMPLETED') / COUNT(*), 2) AS completion_rate_pct,
    ROUND(100 * SUM(trip_status='CANCELLED') / COUNT(*), 2) AS cancellation_rate_pct
FROM citypulse_refined.trips;

DROP TABLE IF EXISTS average_trip_duration;
CREATE TABLE average_trip_duration AS
SELECT
    AVG(TIMESTAMPDIFF(SECOND, trip_start_time, trip_end_time)) AS average_duration_seconds,
    AVG(TIMESTAMPDIFF(MINUTE, trip_start_time, trip_end_time)) AS average_duration_minutes,
    MIN(TIMESTAMPDIFF(SECOND, trip_start_time, trip_end_time)) AS minimum_duration_seconds,
    MAX(TIMESTAMPDIFF(SECOND, trip_start_time, trip_end_time)) AS maximum_duration_seconds
FROM citypulse_refined.trips
WHERE trip_status='COMPLETED';

DROP TABLE IF EXISTS gps_event_quality;
CREATE TABLE gps_event_quality AS
SELECT 'valid_clean' AS quality_category, COUNT(*) AS record_count
FROM citypulse_refined.gps_events
UNION ALL
SELECT 'invalid_coordinates', COUNT(*) FROM citypulse_refined.gps_events_rejected
UNION ALL
SELECT 'duplicate_valid', COUNT(*) FROM citypulse_refined.gps_events_duplicate;

DROP TABLE IF EXISTS demand_by_time_window;
CREATE TABLE demand_by_time_window AS
SELECT
    CASE
        WHEN HOUR(booking_time) BETWEEN 0 AND 5 THEN '00-05'
        WHEN HOUR(booking_time) BETWEEN 6 AND 11 THEN '06-11'
        WHEN HOUR(booking_time) BETWEEN 12 AND 17 THEN '12-17'
        ELSE '18-23'
    END AS time_window,
    COUNT(*) AS trip_count,
    SUM(trip_status='COMPLETED') AS completed_count,
    SUM(trip_status='CANCELLED') AS cancelled_count
FROM citypulse_refined.trips
GROUP BY time_window;

DROP TABLE IF EXISTS incident_analysis;
CREATE TABLE incident_analysis AS
SELECT incident_type, severity, resolution_status,
       COUNT(*) AS incident_count,
       COUNT(DISTINCT trip_id) AS affected_trip_count
FROM citypulse_refined.service_incidents
GROUP BY incident_type, severity, resolution_status;
