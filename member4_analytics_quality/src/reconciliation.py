"""Mission E: Refined layer build, lifecycle reconstruction, and payment reconciliation.

Key guarantees:
- Reuses Member 1 Shared Baseline B1 expected_fare directly from trips.csv (never invented).
- Deduplicates payments by BOTH payment_id and transaction_reference (preserving all
  duplicate replays in quarantine.duplicate_payments).
- Deduplicates stream events by event_id, reconstructs trip lifecycle strictly ordered by
  (event_time, source_sequence, event_id) so delayed T1 DRIVER_ASSIGNED never regresses
  COMPLETED.
- Never adds batch and stream payment totals together.
- Idempotent: repeated runs replace derived refined/reconciliation tables cleanly and
  produce identical row counts and monetary totals.
"""

from __future__ import annotations

import json
import time
from decimal import Decimal
from typing import Any

import duckdb

from .paths_and_config import utc_now_iso


def classify_reconciliation_status(
    *,
    trip_exists: bool,
    trip_status: str | None,
    payment_status: str | None,
    payment_amount: Decimal | None,
    expected_fare: Decimal | None,
    is_duplicate: bool,
    is_invalid_payment: bool,
    tolerance: Decimal = Decimal("0.01"),
) -> str:
    """Pure classification function (also directly unit-tested).

    Priority order ensures critical anomalies are never masked as PAID:
    1. DUPLICATE_PAYMENT
    2. INVALID_PAYMENT
    3. ORPHAN_PAYMENT (unknown trip_id)
    4. UNPAID_TRIP (completed trip with no valid payment)
    5. PAYMENT_FOR_CANCELLED_TRIP
    6. FAILED_PAYMENT / REFUNDED_PAYMENT
    7. PAID / PARTIALLY_PAID / OVERPAID
    """
    if is_duplicate:
        return "DUPLICATE_PAYMENT"
    if is_invalid_payment:
        return "INVALID_PAYMENT"
    if not trip_exists:
        return "ORPHAN_PAYMENT"
    if payment_status is None:
        return "UNPAID_TRIP"
    if trip_status == "CANCELLED":
        return "PAYMENT_FOR_CANCELLED_TRIP"

    status_norm = payment_status.strip().upper()
    if status_norm == "FAILED":
        return "FAILED_PAYMENT"
    if status_norm == "REFUNDED":
        return "REFUNDED_PAYMENT"

    if payment_amount is None or expected_fare is None:
        return "INVALID_PAYMENT"

    diff = payment_amount - expected_fare
    if status_norm == "PARTIAL" or diff < -tolerance:
        return "PARTIALLY_PAID"
    if diff > tolerance:
        return "OVERPAID"
    return "PAID"


def build_refined_and_reconcile(
    con: duckdb.DuckDBPyConnection,
    config: dict[str, Any],
    run_id: str,
) -> dict[str, Any]:
    """Build refined layer tables, trip lifecycle cross-check, and full payment reconciliation."""
    t0 = time.perf_counter()
    tol = float(config.get("fare_tolerance_inr", 0.01))
    lat_min, lat_max = config["valid_lat_range"]
    lon_min, lon_max = config["valid_lon_range"]
    spd_min, spd_max = config["valid_speed_kmph_range"]
    late_thresh = int(config["late_arrival_threshold_seconds"])
    allowed_statuses_sql = ", ".join(f"'{s.upper()}'" for s in config["allowed_payment_statuses"])

    # 1. Refined master tables (typed UTC timestamps & numeric types)
    con.execute("DROP TABLE IF EXISTS refined.vehicles;")
    con.execute(
        """
        CREATE TABLE refined.vehicles AS
        SELECT
            vehicle_id,
            vehicle_type,
            CAST(capacity AS INT) AS capacity,
            service_zone,
            CAST(active_flag AS INT) AS active_flag
        FROM raw.vehicles;
        """
    )

    con.execute("DROP TABLE IF EXISTS refined.drivers;")
    con.execute(
        """
        CREATE TABLE refined.drivers AS
        SELECT
            driver_id,
            driver_type,
            home_zone,
            CAST(active_flag AS INT) AS active_flag
        FROM raw.drivers;
        """
    )

    con.execute("DROP TABLE IF EXISTS refined.trips;")
    con.execute(
        """
        CREATE TABLE refined.trips AS
        SELECT
            trip_id,
            booking_id,
            rider_id,
            driver_id,
            vehicle_id,
            pickup_zone,
            drop_zone,
            TRY_CAST(booking_time AS TIMESTAMPTZ) AS booking_time,
            TRY_CAST(trip_start_time AS TIMESTAMPTZ) AS trip_start_time,
            TRY_CAST(trip_end_time AS TIMESTAMPTZ) AS trip_end_time,
            CAST(TRY_CAST(booking_time AS TIMESTAMPTZ) AS DATE) AS booking_date,
            UPPER(trip_status) AS trip_status,
            CAST(expected_fare AS DECIMAL(12,2)) AS expected_fare,
            booking_channel,
            CASE
                WHEN UPPER(trip_status) = 'COMPLETED'
                     AND TRY_CAST(trip_start_time AS TIMESTAMPTZ) IS NOT NULL
                     AND TRY_CAST(booking_time AS TIMESTAMPTZ) IS NOT NULL
                THEN EPOCH(TRY_CAST(trip_start_time AS TIMESTAMPTZ)) - EPOCH(TRY_CAST(booking_time AS TIMESTAMPTZ))
                ELSE NULL
            END AS pickup_wait_seconds,
            CASE
                WHEN UPPER(trip_status) = 'COMPLETED'
                     AND TRY_CAST(trip_end_time AS TIMESTAMPTZ) IS NOT NULL
                     AND TRY_CAST(trip_start_time AS TIMESTAMPTZ) IS NOT NULL
                THEN EPOCH(TRY_CAST(trip_end_time AS TIMESTAMPTZ)) - EPOCH(TRY_CAST(trip_start_time AS TIMESTAMPTZ))
                ELSE NULL
            END AS trip_duration_seconds
        FROM raw.trips;
        """
    )

    con.execute("DROP TABLE IF EXISTS refined.service_incidents;")
    con.execute(
        """
        CREATE TABLE refined.service_incidents AS
        SELECT
            i.incident_id,
            i.trip_id,
            TRY_CAST(i.incident_time AS TIMESTAMPTZ) AS incident_time,
            CAST(TRY_CAST(i.incident_time AS TIMESTAMPTZ) AS DATE) AS incident_date,
            i.incident_type,
            UPPER(i.severity) AS severity,
            UPPER(i.resolution_status) AS resolution_status,
            TRY_CAST(i.resolution_time AS TIMESTAMPTZ) AS resolution_time,
            CASE
                WHEN TRY_CAST(i.resolution_time AS TIMESTAMPTZ) IS NOT NULL
                     AND TRY_CAST(i.incident_time AS TIMESTAMPTZ) IS NOT NULL
                THEN (EPOCH(TRY_CAST(i.resolution_time AS TIMESTAMPTZ)) - EPOCH(TRY_CAST(i.incident_time AS TIMESTAMPTZ))) / 60.0
                ELSE NULL
            END AS resolution_time_minutes,
            COALESCE(t.pickup_zone, 'UNKNOWN') AS service_zone
        FROM raw.service_incidents i
        LEFT JOIN refined.trips t ON t.trip_id = i.trip_id;
        """
    )

    # 2. Refined clean GPS events (deduplicated by event_id + valid range)
    con.execute("DROP TABLE IF EXISTS refined.gps_events;")
    con.execute(
        f"""
        CREATE TABLE refined.gps_events AS
        WITH ranked AS (
            SELECT
                event_id,
                TRY_CAST(event_time AS TIMESTAMPTZ) AS event_time,
                schema_version,
                trip_id,
                vehicle_id,
                TRY_CAST(latitude AS DOUBLE) AS latitude,
                TRY_CAST(longitude AS DOUBLE) AS longitude,
                TRY_CAST(speed_kmph AS DOUBLE) AS speed_kmph,
                TRY_CAST(heading AS DOUBLE) AS heading,
                device_id,
                ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY _source_row_num) AS rn
            FROM raw.gps_events
            WHERE TRY_CAST(latitude AS DOUBLE) BETWEEN {lat_min} AND {lat_max}
              AND TRY_CAST(longitude AS DOUBLE) BETWEEN {lon_min} AND {lon_max}
              AND TRY_CAST(speed_kmph AS DOUBLE) BETWEEN {spd_min} AND {spd_max}
        )
        SELECT
            event_id,
            event_time,
            CAST(event_time AS DATE) AS event_date,
            schema_version,
            trip_id,
            vehicle_id,
            latitude,
            longitude,
            speed_kmph,
            heading,
            device_id
        FROM ranked
        WHERE rn = 1;
        """
    )

    # 3. Refined deduplicated stream events + freshness metadata (kept SEPARATE from batch!)
    con.execute("DROP TABLE IF EXISTS refined.stream_events;")
    con.execute(
        f"""
        CREATE TABLE refined.stream_events AS
        WITH ranked AS (
            SELECT
                *,
                ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY _source_row_num) AS rn
            FROM raw.stream_events
            WHERE event_id IS NOT NULL
        )
        SELECT
            event_id,
            event_type,
            TRY_CAST(event_time AS TIMESTAMPTZ) AS event_time,
            TRY_CAST(publish_time AS TIMESTAMPTZ) AS publish_time,
            CAST(TRY_CAST(event_time AS TIMESTAMPTZ) AS DATE) AS event_date,
            EPOCH(TRY_CAST(publish_time AS TIMESTAMPTZ)) - EPOCH(TRY_CAST(event_time AS TIMESTAMPTZ)) AS publish_lag_seconds,
            CASE
                WHEN EPOCH(TRY_CAST(publish_time AS TIMESTAMPTZ)) - EPOCH(TRY_CAST(event_time AS TIMESTAMPTZ)) <= 60 THEN 'ON_TIME_LT_1M'
                WHEN EPOCH(TRY_CAST(publish_time AS TIMESTAMPTZ)) - EPOCH(TRY_CAST(event_time AS TIMESTAMPTZ)) <= {late_thresh} THEN 'MINOR_DELAY_1M_10M'
                WHEN EPOCH(TRY_CAST(publish_time AS TIMESTAMPTZ)) - EPOCH(TRY_CAST(event_time AS TIMESTAMPTZ)) <= 1800 THEN 'LATE_10M_30M'
                ELSE 'SEVERE_LATE_GT_30M'
            END AS lateness_bucket,
            schema_version,
            trip_id,
            vehicle_id,
            driver_id,
            pickup_zone,
            trip_status,
            TRY_CAST(source_sequence AS INT) AS source_sequence,
            device_id,
            TRY_CAST(latitude AS DOUBLE) AS latitude,
            TRY_CAST(longitude AS DOUBLE) AS longitude,
            TRY_CAST(speed_kmph AS DOUBLE) AS speed_kmph,
            TRY_CAST(heading AS DOUBLE) AS heading,
            payment_id,
            TRY_CAST(payment_time AS TIMESTAMPTZ) AS payment_time,
            TRY_CAST(amount AS DECIMAL(12,2)) AS amount,
            UPPER(payment_status) AS payment_status,
            UPPER(payment_method) AS payment_method,
            transaction_reference,
            _source_row_num
        FROM ranked
        WHERE rn = 1;
        """
    )

    # 4. Reconstructed trip lifecycle from stream TRIP events (ordered by event_time, source_sequence, event_id)
    con.execute("DROP TABLE IF EXISTS refined.trip_lifecycle;")
    con.execute(
        """
        CREATE TABLE refined.trip_lifecycle AS
        WITH trip_ev AS (
            SELECT
                trip_id,
                event_id,
                trip_status,
                event_time,
                publish_time,
                source_sequence,
                _source_row_num,
                ROW_NUMBER() OVER (
                    PARTITION BY trip_id
                    ORDER BY event_time DESC, source_sequence DESC, event_id DESC
                ) AS latest_event_rn,
                ROW_NUMBER() OVER (
                    PARTITION BY trip_id
                    ORDER BY _source_row_num DESC
                ) AS latest_publish_rn
            FROM refined.stream_events
            WHERE event_type = 'TRIP'
        ),
        piv AS (
            SELECT
                trip_id,
                COUNT(*) AS lifecycle_event_count,
                MAX(CASE WHEN trip_status = 'BOOKED' THEN event_time END) AS booked_at,
                MAX(CASE WHEN trip_status = 'DRIVER_ASSIGNED' THEN event_time END) AS driver_assigned_at,
                MAX(CASE WHEN trip_status = 'ARRIVED' THEN event_time END) AS arrived_at,
                MAX(CASE WHEN trip_status = 'STARTED' THEN event_time END) AS started_at,
                MAX(CASE WHEN trip_status = 'COMPLETED' THEN event_time END) AS completed_at,
                MAX(CASE WHEN trip_status = 'CANCELLED' THEN event_time END) AS cancelled_at,
                MAX(CASE WHEN latest_event_rn = 1 THEN trip_status END) AS reconstructed_final_status,
                MAX(CASE WHEN latest_publish_rn = 1 THEN trip_status END) AS naive_arrival_final_status,
                MAX(CASE WHEN latest_event_rn = 1 THEN event_time END) AS latest_event_time
            FROM trip_ev
            GROUP BY trip_id
        )
        SELECT
            t.trip_id,
            t.pickup_zone,
            t.booking_channel,
            t.trip_status AS snapshot_trip_status,
            p.reconstructed_final_status,
            p.naive_arrival_final_status,
            (p.reconstructed_final_status = t.trip_status) AS matches_trip_snapshot,
            (p.reconstructed_final_status <> p.naive_arrival_final_status) AS out_of_order_protected,
            p.lifecycle_event_count,
            p.booked_at,
            p.driver_assigned_at,
            p.arrived_at,
            p.started_at,
            p.completed_at,
            p.cancelled_at,
            CASE
                WHEN t.trip_status = 'CANCELLED' AND p.driver_assigned_at IS NULL THEN 'CANCELLED_BEFORE_ASSIGN'
                WHEN t.trip_status = 'CANCELLED' AND p.arrived_at IS NULL THEN 'CANCELLED_AFTER_ASSIGN_BEFORE_ARRIVAL'
                WHEN t.trip_status = 'CANCELLED' AND p.started_at IS NULL THEN 'CANCELLED_AFTER_ARRIVAL_BEFORE_START'
                WHEN t.trip_status = 'CANCELLED' THEN 'CANCELLED_AFTER_START'
                ELSE 'COMPLETED'
            END AS cancellation_lifecycle_stage
        FROM refined.trips t
        LEFT JOIN piv p ON p.trip_id = t.trip_id;
        """
    )

    # 5. Payments deduplication & quarantine (dedup on BOTH payment_id AND transaction_reference)
    con.execute("DROP TABLE IF EXISTS quarantine.duplicate_payments;")
    con.execute("DROP TABLE IF EXISTS quarantine.orphan_payments;")
    con.execute("DROP TABLE IF EXISTS refined.payments;")
    con.execute("DROP TABLE IF EXISTS refined.payment_reconciliation_detail;")

    con.execute(
        f"""
        CREATE TEMP TABLE _staged_payments AS
        WITH typed AS (
            SELECT
                _source_row_num,
                TRIM(payment_id) AS payment_id,
                TRIM(trip_id) AS trip_id,
                TRY_CAST(payment_time AS TIMESTAMPTZ) AS payment_time,
                payment_time AS payment_time_raw,
                TRY_CAST(amount AS DECIMAL(12,2)) AS amount,
                amount AS amount_raw,
                UPPER(TRIM(payment_status)) AS payment_status,
                UPPER(TRIM(payment_method)) AS payment_method,
                TRIM(transaction_reference) AS transaction_reference,
                ROW_NUMBER() OVER (PARTITION BY TRIM(payment_id) ORDER BY _source_row_num) AS pid_rn,
                ROW_NUMBER() OVER (PARTITION BY TRIM(transaction_reference) ORDER BY _source_row_num) AS tref_rn,
                COUNT(*) OVER (PARTITION BY TRIM(payment_id)) AS pid_total_count,
                COUNT(*) OVER (PARTITION BY TRIM(transaction_reference)) AS tref_total_count
            FROM raw.payments
        )
        SELECT
            *,
            (pid_rn > 1 OR tref_rn > 1) AS is_duplicate,
            CASE
                WHEN payment_id IS NULL OR payment_id = ''
                  OR trip_id IS NULL OR trip_id = ''
                  OR transaction_reference IS NULL OR transaction_reference = ''
                  OR payment_time IS NULL
                  OR amount IS NULL
                  OR amount < 0
                  OR payment_status NOT IN ({allowed_statuses_sql})
                THEN TRUE
                ELSE FALSE
            END AS is_invalid_payment
        FROM typed;
        """
    )

    con.execute(
        """
        CREATE TABLE quarantine.duplicate_payments AS
        SELECT
            payment_id,
            trip_id,
            payment_time,
            amount,
            payment_status,
            payment_method,
            transaction_reference,
            pid_rn,
            tref_rn,
            pid_total_count,
            tref_total_count,
            CASE
                WHEN pid_rn > 1 AND tref_rn > 1 THEN 'DUPLICATE_PAYMENT_ID_AND_TXN_REF'
                WHEN pid_rn > 1 THEN 'DUPLICATE_PAYMENT_ID'
                ELSE 'DUPLICATE_TRANSACTION_REF'
            END AS duplicate_reason,
            _source_row_num
        FROM _staged_payments
        WHERE is_duplicate
        ORDER BY _source_row_num;
        """
    )

    con.execute(
        """
        CREATE TABLE quarantine.orphan_payments AS
        SELECT
            sp.payment_id,
            sp.trip_id,
            sp.payment_time,
            sp.amount,
            sp.payment_status,
            sp.payment_method,
            sp.transaction_reference,
            'UNKNOWN_TRIP_REFERENCE' AS reason_code,
            sp._source_row_num
        FROM _staged_payments sp
        LEFT JOIN refined.trips t ON t.trip_id = sp.trip_id
        WHERE NOT sp.is_duplicate
          AND NOT sp.is_invalid_payment
          AND t.trip_id IS NULL
        ORDER BY sp._source_row_num;
        """
    )

    # Refined valid payments (deduplicated, valid format, existing trip_id)
    con.execute(
        """
        CREATE TABLE refined.payments AS
        SELECT
            sp.payment_id,
            sp.trip_id,
            sp.payment_time,
            CAST(sp.payment_time AS DATE) AS payment_date,
            sp.amount,
            sp.payment_status,
            sp.payment_method,
            sp.transaction_reference,
            sp._source_row_num
        FROM _staged_payments sp
        JOIN refined.trips t ON t.trip_id = sp.trip_id
        WHERE NOT sp.is_duplicate
          AND NOT sp.is_invalid_payment
        ORDER BY sp.payment_time, sp.payment_id;
        """
    )

    # 6. Full Payment Reconciliation Detail (every completed trip, cancelled trip w/ payment,
    #    deduplicated payment, duplicate replay, orphan payment, and invalid payment!)
    con.execute(
        f"""
        CREATE TABLE refined.payment_reconciliation_detail AS
        WITH valid_trip_pay_agg AS (
            SELECT
                trip_id,
                COUNT(*) AS valid_payment_count,
                SUM(CASE WHEN payment_status IN ('SUCCESS', 'PARTIAL') THEN amount ELSE 0 END) AS total_paid_amount
            FROM refined.payments
            GROUP BY trip_id
        ),
        -- A. Active (non-duplicate) payments joined to trips (covers PAID, PARTIALLY_PAID, OVERPAID, FAILED, CANCELLED-paid, ORPHAN, INVALID)
        active_payment_rows AS (
            SELECT
                'PAY:' || COALESCE(sp.payment_id, 'ROW_' || CAST(sp._source_row_num AS VARCHAR)) AS reconciliation_id,
                sp.payment_id,
                sp.trip_id,
                sp.transaction_reference,
                COALESCE(t.booking_date, CAST(sp.payment_time AS DATE)) AS reconciliation_date,
                COALESCE(t.pickup_zone, 'UNKNOWN') AS service_zone,
                sp.payment_time,
                sp.payment_method,
                sp.payment_status,
                t.trip_status,
                COALESCE(t.expected_fare, CAST(0 AS DECIMAL(12,2))) AS expected_fare,
                sp.amount AS payment_amount,
                CASE
                    WHEN t.trip_id IS NOT NULL AND sp.amount IS NOT NULL
                    THEN CAST(sp.amount - t.expected_fare AS DECIMAL(12,2))
                    ELSE NULL
                END AS fare_variance,
                sp.is_duplicate,
                sp.is_invalid_payment,
                (t.trip_id IS NULL) AS is_orphan,
                CASE
                    WHEN sp.is_duplicate THEN 'DUPLICATE_PAYMENT'
                    WHEN sp.is_invalid_payment THEN 'INVALID_PAYMENT'
                    WHEN t.trip_id IS NULL THEN 'ORPHAN_PAYMENT'
                    WHEN t.trip_status = 'CANCELLED' AND sp.payment_status = 'SUCCESS' AND sp.amount > 0 THEN 'PAYMENT_FOR_CANCELLED_TRIP'
                    WHEN sp.payment_status = 'FAILED' THEN 'FAILED_PAYMENT'
                    WHEN sp.payment_status = 'REFUNDED' THEN 'REFUNDED_PAYMENT'
                    WHEN sp.payment_status = 'PARTIAL' OR (sp.amount - t.expected_fare) < -{tol} THEN 'PARTIALLY_PAID'
                    WHEN (sp.amount - t.expected_fare) > {tol} THEN 'OVERPAID'
                    ELSE 'PAID'
                END AS reconciliation_status,
                CASE
                    WHEN sp.is_duplicate THEN 'CRITICAL'
                    WHEN sp.is_invalid_payment THEN 'CRITICAL'
                    WHEN t.trip_id IS NULL THEN 'CRITICAL'
                    WHEN t.trip_status = 'CANCELLED' AND sp.payment_status = 'SUCCESS' AND sp.amount > 0 THEN 'CRITICAL'
                    WHEN sp.payment_status = 'FAILED' THEN 'CRITICAL'
                    WHEN sp.payment_status = 'PARTIAL' OR (sp.amount - t.expected_fare) < -{tol} THEN 'CRITICAL'
                    WHEN (sp.amount - t.expected_fare) > {tol} THEN 'CRITICAL'
                    ELSE 'NONE'
                END AS issue_severity,
                CASE
                    WHEN sp.is_duplicate THEN 'Quarantined duplicate replay; excluded from revenue total.'
                    WHEN sp.is_invalid_payment THEN 'Invalid payment record; missing/bad ID, time, amount, or status.'
                    WHEN t.trip_id IS NULL THEN 'Unknown trip_id; quarantined as orphan payment pending investigation.'
                    WHEN t.trip_status = 'CANCELLED' AND sp.payment_status = 'SUCCESS' AND sp.amount > 0 THEN 'Unexpected successful payment attached to cancelled trip.'
                    WHEN sp.payment_status = 'FAILED' THEN 'Payment failed; trip remains unpaid.'
                    WHEN sp.payment_status = 'REFUNDED' THEN 'Payment refunded.'
                    WHEN sp.payment_status = 'PARTIAL' OR (sp.amount - t.expected_fare) < -{tol} THEN 'Underpayment vs expected_fare; shortfall recovery required.'
                    WHEN (sp.amount - t.expected_fare) > {tol} THEN 'Overpayment vs expected_fare; refund adjustment required.'
                    ELSE 'Exact match with expected_fare.'
                END AS reconciliation_note,
                sp._source_row_num
            FROM _staged_payments sp
            LEFT JOIN refined.trips t ON t.trip_id = sp.trip_id
        ),
        -- B. Completed trips with NO valid payment record (UNPAID_TRIP)
        unpaid_trip_rows AS (
            SELECT
                'UNPAID:' || t.trip_id AS reconciliation_id,
                CAST(NULL AS VARCHAR) AS payment_id,
                t.trip_id,
                CAST(NULL AS VARCHAR) AS transaction_reference,
                t.booking_date AS reconciliation_date,
                t.pickup_zone AS service_zone,
                CAST(NULL AS TIMESTAMPTZ) AS payment_time,
                CAST(NULL AS VARCHAR) AS payment_method,
                CAST(NULL AS VARCHAR) AS payment_status,
                t.trip_status,
                t.expected_fare,
                CAST(0.00 AS DECIMAL(12,2)) AS payment_amount,
                CAST(-t.expected_fare AS DECIMAL(12,2)) AS fare_variance,
                FALSE AS is_duplicate,
                FALSE AS is_invalid_payment,
                FALSE AS is_orphan,
                'UNPAID_TRIP' AS reconciliation_status,
                'CRITICAL' AS issue_severity,
                'Completed trip has no matching payment event.' AS reconciliation_note,
                CAST(NULL AS BIGINT) AS _source_row_num
            FROM refined.trips t
            LEFT JOIN valid_trip_pay_agg vpa ON vpa.trip_id = t.trip_id
            WHERE t.trip_status = 'COMPLETED'
              AND COALESCE(vpa.valid_payment_count, 0) = 0
        )
        SELECT
            reconciliation_id,
            payment_id,
            trip_id,
            transaction_reference,
            reconciliation_date,
            service_zone,
            payment_time,
            payment_method,
            payment_status,
            trip_status,
            expected_fare,
            payment_amount,
            fare_variance,
            is_duplicate,
            is_invalid_payment,
            is_orphan,
            reconciliation_status,
            issue_severity,
            reconciliation_note
        FROM active_payment_rows
        UNION ALL
        SELECT
            reconciliation_id,
            payment_id,
            trip_id,
            transaction_reference,
            reconciliation_date,
            service_zone,
            payment_time,
            payment_method,
            payment_status,
            trip_status,
            expected_fare,
            payment_amount,
            fare_variance,
            is_duplicate,
            is_invalid_payment,
            is_orphan,
            reconciliation_status,
            issue_severity,
            reconciliation_note
        FROM unpaid_trip_rows
        ORDER BY reconciliation_date, service_zone, reconciliation_id;
        """
    )

    # 7. Daily reconciliation summary & revenue by date + service_zone (provisional mart)
    con.execute("DROP TABLE IF EXISTS refined.daily_reconciliation_summary;")
    con.execute(
        """
        CREATE TABLE refined.daily_reconciliation_summary AS
        SELECT
            reconciliation_date,
            COUNT(*)::BIGINT AS total_reconciliation_rows,
            SUM(CASE WHEN reconciliation_status = 'PAID' THEN 1 ELSE 0 END)::BIGINT AS paid_count,
            SUM(CASE WHEN reconciliation_status = 'UNPAID_TRIP' THEN 1 ELSE 0 END)::BIGINT AS unpaid_trip_count,
            SUM(CASE WHEN reconciliation_status = 'PARTIALLY_PAID' THEN 1 ELSE 0 END)::BIGINT AS partially_paid_count,
            SUM(CASE WHEN reconciliation_status = 'OVERPAID' THEN 1 ELSE 0 END)::BIGINT AS overpaid_count,
            SUM(CASE WHEN reconciliation_status = 'DUPLICATE_PAYMENT' THEN 1 ELSE 0 END)::BIGINT AS duplicate_payment_count,
            SUM(CASE WHEN reconciliation_status = 'ORPHAN_PAYMENT' THEN 1 ELSE 0 END)::BIGINT AS orphan_payment_count,
            SUM(CASE WHEN reconciliation_status = 'INVALID_PAYMENT' THEN 1 ELSE 0 END)::BIGINT AS invalid_payment_count,
            SUM(CASE WHEN reconciliation_status = 'FAILED_PAYMENT' THEN 1 ELSE 0 END)::BIGINT AS failed_payment_count,
            SUM(CASE WHEN reconciliation_status = 'PAYMENT_FOR_CANCELLED_TRIP' THEN 1 ELSE 0 END)::BIGINT AS cancelled_trip_payment_count,
            CAST(SUM(CASE WHEN NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment THEN expected_fare ELSE 0 END) AS DECIMAL(14,2)) AS expected_fare_inr,
            CAST(SUM(CASE WHEN NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment AND payment_status IN ('SUCCESS', 'PARTIAL') THEN payment_amount ELSE 0 END) AS DECIMAL(14,2)) AS collected_valid_revenue_inr,
            CAST(SUM(CASE WHEN is_duplicate THEN payment_amount ELSE 0 END) AS DECIMAL(14,2)) AS duplicate_excluded_inr,
            CAST(SUM(CASE WHEN is_orphan THEN payment_amount ELSE 0 END) AS DECIMAL(14,2)) AS orphan_excluded_inr,
            CAST(SUM(CASE WHEN NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment THEN COALESCE(fare_variance, 0) ELSE 0 END) AS DECIMAL(14,2)) AS net_variance_inr
        FROM refined.payment_reconciliation_detail
        GROUP BY reconciliation_date
        ORDER BY reconciliation_date;
        """
    )

    con.execute("DROP TABLE IF EXISTS refined.provisional_revenue_by_date_zone;")
    con.execute(
        """
        CREATE TABLE refined.provisional_revenue_by_date_zone AS
        SELECT
            reconciliation_date AS revenue_date,
            service_zone,
            SUM(CASE WHEN trip_status = 'COMPLETED' AND NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment THEN 1 ELSE 0 END) AS completed_trips_reconciled,
            SUM(CASE WHEN reconciliation_status = 'PAID' THEN 1 ELSE 0 END) AS paid_trips,
            SUM(CASE WHEN reconciliation_status = 'UNPAID_TRIP' THEN 1 ELSE 0 END) AS unpaid_trips,
            SUM(CASE WHEN reconciliation_status = 'PARTIALLY_PAID' THEN 1 ELSE 0 END) AS partially_paid_trips,
            SUM(CASE WHEN reconciliation_status = 'OVERPAID' THEN 1 ELSE 0 END) AS overpaid_trips,
            SUM(CASE WHEN reconciliation_status = 'ORPHAN_PAYMENT' THEN 1 ELSE 0 END) AS orphan_payments,
            SUM(CASE WHEN reconciliation_status = 'DUPLICATE_PAYMENT' THEN 1 ELSE 0 END) AS duplicate_payments,
            CAST(SUM(CASE WHEN NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment THEN expected_fare ELSE 0 END) AS DECIMAL(14,2)) AS expected_fare_inr,
            CAST(SUM(CASE WHEN NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment AND payment_status IN ('SUCCESS', 'PARTIAL') THEN payment_amount ELSE 0 END) AS DECIMAL(14,2)) AS collected_valid_revenue_inr,
            CAST(SUM(CASE WHEN reconciliation_status = 'PAID' THEN payment_amount ELSE 0 END) AS DECIMAL(14,2)) AS exact_matched_revenue_inr,
            CAST(SUM(CASE WHEN is_orphan THEN payment_amount ELSE 0 END) AS DECIMAL(14,2)) AS orphan_amount_excluded_inr,
            CAST(SUM(CASE WHEN is_duplicate THEN payment_amount ELSE 0 END) AS DECIMAL(14,2)) AS duplicate_amount_excluded_inr,
            CAST(SUM(CASE WHEN NOT is_duplicate AND NOT is_orphan AND NOT is_invalid_payment THEN COALESCE(fare_variance, 0) ELSE 0 END) AS DECIMAL(14,2)) AS net_variance_inr
        FROM refined.payment_reconciliation_detail
        GROUP BY reconciliation_date, service_zone
        ORDER BY reconciliation_date, service_zone;
        """
    )

    con.execute("DROP TABLE IF EXISTS _staged_payments;")

    # Collect summary statistics for gate & reporting.
    status_counts = {
        r[0]: int(r[1])
        for r in con.execute(
            "SELECT reconciliation_status, COUNT(*) FROM refined.payment_reconciliation_detail GROUP BY 1 ORDER BY 1;"
        ).fetchall()
    }
    totals = con.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM raw.payments) AS raw_payment_arrivals,
            (SELECT COALESCE(SUM(TRY_CAST(amount AS DECIMAL(14,2))), 0) FROM raw.payments) AS raw_payment_amount_inr,
            (SELECT COUNT(*) FROM refined.payments) AS deduplicated_valid_payments,
            (SELECT COALESCE(SUM(amount), 0) FROM refined.payments) AS deduplicated_valid_amount_inr,
            (SELECT COUNT(*) FROM quarantine.duplicate_payments) AS duplicate_payments_quarantined,
            (SELECT COALESCE(SUM(amount), 0) FROM quarantine.duplicate_payments) AS duplicate_amount_inr,
            (SELECT COUNT(*) FROM quarantine.orphan_payments) AS orphan_payments_quarantined,
            (SELECT COALESCE(SUM(amount), 0) FROM quarantine.orphan_payments) AS orphan_amount_inr,
            (SELECT COALESCE(SUM(expected_fare), 0) FROM refined.trips WHERE trip_status = 'COMPLETED') AS completed_expected_fare_inr,
            (SELECT COUNT(*) FROM refined.trips WHERE trip_status = 'COMPLETED') AS completed_trips,
            (SELECT COUNT(*) FROM refined.trips WHERE trip_status = 'CANCELLED') AS cancelled_trips,
            (SELECT COUNT(*) FROM refined.trip_lifecycle WHERE NOT matches_trip_snapshot) AS lifecycle_snapshot_mismatches,
            (SELECT COUNT(*) FROM refined.trip_lifecycle WHERE out_of_order_protected) AS out_of_order_trips_protected,
            (SELECT COUNT(*) FROM refined.gps_events) AS clean_gps_events
        """
    ).fetchone()

    keys = [
        "raw_payment_arrivals",
        "raw_payment_amount_inr",
        "deduplicated_valid_payments",
        "deduplicated_valid_amount_inr",
        "duplicate_payments_quarantined",
        "duplicate_amount_inr",
        "orphan_payments_quarantined",
        "orphan_amount_inr",
        "completed_expected_fare_inr",
        "completed_trips",
        "cancelled_trips",
        "lifecycle_snapshot_mismatches",
        "out_of_order_trips_protected",
        "clean_gps_events",
    ]
    metrics: dict[str, Any] = {}
    for k, v in zip(keys, totals):
        metrics[k] = float(v) if isinstance(v, Decimal) else int(v)

    metrics["status_counts"] = status_counts
    metrics["critical_reconciliation_failures"] = sum(
        status_counts.get(s, 0)
        for s in (
            "UNPAID_TRIP",
            "PARTIALLY_PAID",
            "OVERPAID",
            "DUPLICATE_PAYMENT",
            "ORPHAN_PAYMENT",
            "INVALID_PAYMENT",
            "FAILED_PAYMENT",
            "PAYMENT_FOR_CANCELLED_TRIP",
        )
    )
    metrics["stream_successful_payment_incl_orphan_inr"] = float(
        con.execute(
            """
            SELECT COALESCE(SUM(amount), 0)
            FROM refined.stream_events
            WHERE event_type = 'PAYMENT' AND payment_status = 'SUCCESS';
            """
        ).fetchone()[0]
    )
    metrics["reconciled_balance_check_inr"] = round(
        metrics["deduplicated_valid_amount_inr"]
        - metrics["completed_expected_fare_inr"],
        2,
    )
    metrics["match_rate_pct"] = round(
        100.0 * status_counts.get("PAID", 0) / max(metrics["completed_trips"], 1),
        4,
    )
    metrics["run_id"] = run_id
    metrics["duration_seconds"] = round(time.perf_counter() - t0, 3)
    metrics["evaluated_at_utc"] = utc_now_iso()

    # Persist run reconciliation audit log
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS audit.reconciliation_runs (
            run_id VARCHAR,
            evaluated_at_utc VARCHAR,
            raw_payment_arrivals BIGINT,
            deduplicated_valid_payments BIGINT,
            paid_count BIGINT,
            critical_failures BIGINT,
            expected_fare_inr DOUBLE,
            collected_valid_revenue_inr DOUBLE,
            duplicate_excluded_inr DOUBLE,
            orphan_excluded_inr DOUBLE,
            status_counts_json VARCHAR
        );
        """
    )
    con.execute("DELETE FROM audit.reconciliation_runs WHERE run_id = ?;", [run_id])
    con.execute(
        """
        INSERT INTO audit.reconciliation_runs
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        [
            run_id,
            metrics["evaluated_at_utc"],
            metrics["raw_payment_arrivals"],
            metrics["deduplicated_valid_payments"],
            status_counts.get("PAID", 0),
            metrics["critical_reconciliation_failures"],
            metrics["completed_expected_fare_inr"],
            metrics["deduplicated_valid_amount_inr"],
            metrics["duplicate_amount_inr"],
            metrics["orphan_amount_inr"],
            json.dumps(status_counts),
        ],
    )

    return metrics
