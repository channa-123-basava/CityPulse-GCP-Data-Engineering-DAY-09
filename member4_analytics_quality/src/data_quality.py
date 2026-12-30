"""Mission E: Data Quality rule engine (critical and warning rules).

Evaluates comprehensive checks on payments, trips, GPS events, and trip lifecycle
events while preserving original record payloads, reason codes, severity, and audit
metadata in quarantine.rejected_records and audit.dq_rule_results.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, asdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import duckdb

from .paths_and_config import utc_now_iso

ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


@dataclass
class DQRuleResult:
    """Single data-quality rule evaluation outcome."""

    rule_id: str
    dataset: str
    rule_name: str
    severity: str  # CRITICAL or WARNING
    category: str
    records_evaluated: int
    records_failed: int
    status: str  # PASS, FAIL, WARN
    description: str
    sample_ids: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def is_valid_utc_timestamp(value: Any) -> bool:
    """Validate strict UTC ISO-8601 timestamp format YYYY-MM-DDTHH:MM:SSZ."""
    if value is None:
        return False
    s = str(value).strip()
    if not ISO_UTC_RE.match(s):
        return False
    try:
        datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")
        return True
    except ValueError:
        return False


def parse_money(value: Any) -> Decimal | None:
    """Parse non-empty numeric string into Decimal, returning None if invalid."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        d = Decimal(s)
        if not d.is_finite():
            return None
        return d
    except InvalidOperation:
        return None


def classify_payment_record(
    record: dict[str, Any],
    known_trips: dict[str, dict[str, Any]],
    allowed_statuses: set[str],
    allowed_methods: set[str],
    id_pattern: str = r"^[A-Za-z0-9_-]+$",
) -> list[tuple[str, str, str]]:
    """Validate a single payment record.

    Returns a list of (reason_code, severity, detail) tuples. Empty list means valid.
    """
    issues: list[tuple[str, str, str]] = []
    id_re = re.compile(id_pattern)

    pid = record.get("payment_id")
    tid = record.get("trip_id")
    tref = record.get("transaction_reference")
    ptime = record.get("payment_time")
    amount_raw = record.get("amount")
    status = record.get("payment_status")
    method = record.get("payment_method")

    # 1. Missing or malformed identifiers
    for field_name, val in (
        ("payment_id", pid),
        ("trip_id", tid),
        ("transaction_reference", tref),
    ):
        if val is None or str(val).strip() == "":
            issues.append((f"MISSING_{field_name.upper()}", "CRITICAL", f"{field_name} is null or blank"))
        elif not id_re.fullmatch(str(val).strip()):
            issues.append((f"INVALID_{field_name.upper()}_FORMAT", "CRITICAL", f"{field_name}={val!r}"))

    # 2. Invalid payment timestamp
    if not is_valid_utc_timestamp(ptime):
        issues.append(("INVALID_PAYMENT_TIMESTAMP", "CRITICAL", f"payment_time={ptime!r} is not valid UTC ISO-8601"))

    # 3. Negative or invalid monetary value
    amt = parse_money(amount_raw)
    if amt is None:
        issues.append(("INVALID_PAYMENT_AMOUNT", "CRITICAL", f"amount={amount_raw!r} is not numeric"))
    elif amt < 0:
        issues.append(("NEGATIVE_PAYMENT_AMOUNT", "CRITICAL", f"amount={amt} is negative"))
    elif amt == 0:
        issues.append(("ZERO_PAYMENT_AMOUNT", "WARNING", f"amount={amt} is zero"))

    # 4. Unsupported payment status / method
    status_norm = (str(status).strip().upper() if status is not None else "")
    if status_norm not in allowed_statuses:
        issues.append(("UNSUPPORTED_PAYMENT_STATUS", "CRITICAL", f"payment_status={status!r}"))

    method_norm = (str(method).strip().upper() if method is not None else "")
    if method_norm not in allowed_methods:
        issues.append(("UNSUPPORTED_PAYMENT_METHOD", "WARNING", f"payment_method={method!r}"))

    # 5. Unknown trip reference / invalid payment-to-trip relationship
    if tid is not None and str(tid).strip() != "":
        trip = known_trips.get(str(tid).strip())
        if trip is None:
            issues.append(("UNKNOWN_TRIP_REFERENCE", "CRITICAL", f"trip_id={tid!r} does not exist in trips"))
        else:
            if trip.get("trip_status") == "CANCELLED" and status_norm == "SUCCESS" and amt is not None and amt > 0:
                issues.append(
                    (
                        "PAYMENT_FOR_CANCELLED_TRIP",
                        "CRITICAL",
                        f"payment_id={pid} succeeded ({amt}) for CANCELLED trip {tid}",
                    )
                )
            # Payment before booking time is an impossible event sequence
            booking_time = trip.get("booking_time")
            if is_valid_utc_timestamp(ptime) and is_valid_utc_timestamp(booking_time):
                if str(ptime) < str(booking_time):
                    issues.append(
                        (
                            "PAYMENT_BEFORE_BOOKING",
                            "CRITICAL",
                            f"payment_time={ptime} < booking_time={booking_time}",
                        )
                    )

    return issues


def run_data_quality_checks(
    con: duckdb.DuckDBPyConnection,
    config: dict[str, Any],
    run_id: str,
) -> dict[str, Any]:
    """Execute SQL + row-level DQ checks across raw tables and write audit/quarantine outputs."""
    allowed_statuses = {s.upper() for s in config["allowed_payment_statuses"]}
    allowed_methods = {m.upper() for m in config["allowed_payment_methods"]}
    lat_min, lat_max = config["valid_lat_range"]
    lon_min, lon_max = config["valid_lon_range"]
    spd_min, spd_max = config["valid_speed_kmph_range"]
    late_thresh = int(config["late_arrival_threshold_seconds"])
    evaluated_at = utc_now_iso()

    # Ensure audit & quarantine tables exist (idempotent per run_id).
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS quarantine.rejected_records (
            run_id VARCHAR,
            dataset VARCHAR,
            source_row_num BIGINT,
            record_id VARCHAR,
            trip_id VARCHAR,
            reason_code VARCHAR,
            severity VARCHAR,
            detail VARCHAR,
            original_payload_json VARCHAR,
            quarantined_at_utc VARCHAR
        );
        """
    )
    con.execute("DELETE FROM quarantine.rejected_records WHERE run_id = ?;", [run_id])

    con.execute(
        """
        CREATE TABLE IF NOT EXISTS audit.dq_rule_results (
            run_id VARCHAR,
            rule_id VARCHAR,
            dataset VARCHAR,
            rule_name VARCHAR,
            severity VARCHAR,
            category VARCHAR,
            records_evaluated BIGINT,
            records_failed BIGINT,
            status VARCHAR,
            description VARCHAR,
            sample_ids_json VARCHAR,
            evaluated_at_utc VARCHAR
        );
        """
    )
    con.execute("DELETE FROM audit.dq_rule_results WHERE run_id = ?;", [run_id])

    # Build lookup of known trips for relationship validation.
    trip_rows = con.execute(
        "SELECT trip_id, trip_status, booking_time, trip_start_time, trip_end_time FROM raw.trips;"
    ).fetchall()
    known_trips = {
        r[0]: {
            "trip_status": r[1],
            "booking_time": r[2],
            "trip_start_time": r[3],
            "trip_end_time": r[4],
        }
        for r in trip_rows
        if r[0] is not None
    }

    rules: list[DQRuleResult] = []
    quarantine_inserts: list[tuple[Any, ...]] = []

    def add_rule(
        rule_id: str,
        dataset: str,
        rule_name: str,
        severity: str,
        category: str,
        evaluated: int,
        failed: int,
        description: str,
        samples: list[str],
    ) -> None:
        if failed == 0:
            status = "PASS"
        else:
            status = "FAIL" if severity == "CRITICAL" else "WARN"
        rules.append(
            DQRuleResult(
                rule_id=rule_id,
                dataset=dataset,
                rule_name=rule_name,
                severity=severity,
                category=category,
                records_evaluated=int(evaluated),
                records_failed=int(failed),
                status=status,
                description=description,
                sample_ids=samples[:10],
            )
        )

    # ---------- PAYMENTS ----------
    pay_cols = [
        "_source_row_num",
        "payment_id",
        "trip_id",
        "payment_time",
        "amount",
        "payment_status",
        "payment_method",
        "transaction_reference",
    ]
    pay_rows = con.execute(f"SELECT {', '.join(pay_cols)} FROM raw.payments ORDER BY _source_row_num;").fetchall()
    pay_total = len(pay_rows)

    reason_buckets: dict[str, list[tuple[str, str]]] = {}
    seen_payment_ids: dict[str, int] = {}
    seen_txn_refs: dict[str, int] = {}

    for row in pay_rows:
        rec = dict(zip(pay_cols, row))
        row_num = rec["_source_row_num"]
        pid = rec["payment_id"]
        tid = rec["trip_id"]
        tref = rec["transaction_reference"]
        payload_json = json.dumps({k: v for k, v in rec.items() if k != "_source_row_num"})

        issues = classify_payment_record(
            rec,
            known_trips=known_trips,
            allowed_statuses=allowed_statuses,
            allowed_methods=allowed_methods,
            id_pattern=config.get("id_pattern", r"^[A-Za-z0-9_-]+$"),
        )

        # Duplicate payment_id / transaction_reference detection
        if pid is not None and str(pid).strip() != "":
            p_key = str(pid).strip()
            if p_key in seen_payment_ids:
                issues.append(
                    (
                        "DUPLICATE_PAYMENT_ID",
                        "CRITICAL",
                        f"Duplicate payment_id={p_key} (first seen at row {seen_payment_ids[p_key]})",
                    )
                )
            else:
                seen_payment_ids[p_key] = int(row_num)

        if tref is not None and str(tref).strip() != "":
            r_key = str(tref).strip()
            if r_key in seen_txn_refs:
                issues.append(
                    (
                        "DUPLICATE_TRANSACTION_REF",
                        "CRITICAL",
                        f"Duplicate transaction_reference={r_key} (first seen at row {seen_txn_refs[r_key]})",
                    )
                )
            else:
                seen_txn_refs[r_key] = int(row_num)

        for reason_code, severity, detail in issues:
            reason_buckets.setdefault(reason_code, []).append((str(pid or f"ROW_{row_num}"), detail))
            quarantine_inserts.append(
                (
                    run_id,
                    "payments",
                    int(row_num),
                    str(pid) if pid is not None else None,
                    str(tid) if tid is not None else None,
                    reason_code,
                    severity,
                    detail,
                    payload_json,
                    evaluated_at,
                )
            )

    def _bucket_count(codes: list[str]) -> tuple[int, list[str]]:
        ids: list[str] = []
        total = 0
        for code in codes:
            entries = reason_buckets.get(code, [])
            total += len(entries)
            ids.extend([e[0] for e in entries])
        return total, ids

    cnt, smp = _bucket_count(
        [
            "MISSING_PAYMENT_ID",
            "MISSING_TRIP_ID",
            "MISSING_TRANSACTION_REFERENCE",
            "INVALID_PAYMENT_ID_FORMAT",
            "INVALID_TRIP_ID_FORMAT",
            "INVALID_TRANSACTION_REFERENCE_FORMAT",
        ]
    )
    add_rule("DQ-PAY-001", "payments", "Missing or malformed identifiers", "CRITICAL", "Completeness", pay_total, cnt, "payment_id, trip_id, and transaction_reference must be present and match allowed ID pattern.", smp)

    cnt, smp = _bucket_count(["UNKNOWN_TRIP_REFERENCE"])
    add_rule("DQ-PAY-002", "payments", "Unknown trip references (orphan payments)", "CRITICAL", "Referential Integrity", pay_total, cnt, "Every payment trip_id must reference an existing trip in raw.trips.", smp)

    cnt, smp = _bucket_count(["INVALID_PAYMENT_TIMESTAMP"])
    add_rule("DQ-PAY-003", "payments", "Invalid payment event timestamps", "CRITICAL", "Validity", pay_total, cnt, "payment_time must parse strictly as UTC ISO-8601 (YYYY-MM-DDTHH:MM:SSZ).", smp)

    cnt, smp = _bucket_count(["INVALID_PAYMENT_AMOUNT", "NEGATIVE_PAYMENT_AMOUNT"])
    add_rule("DQ-PAY-004", "payments", "Negative or invalid monetary values", "CRITICAL", "Validity", pay_total, cnt, "Payment amount must be finite numeric and non-negative.", smp)

    cnt, smp = _bucket_count(["ZERO_PAYMENT_AMOUNT"])
    add_rule("DQ-PAY-005", "payments", "Zero-value payment transactions", "WARNING", "Validity", pay_total, cnt, "Zero-amount payment events warrant analyst review.", smp)

    cnt, smp = _bucket_count(["DUPLICATE_PAYMENT_ID"])
    add_rule("DQ-PAY-006", "payments", "Duplicate payment_id events", "CRITICAL", "Uniqueness", pay_total, cnt, "Duplicate payment_id replays must be quarantined before revenue aggregation.", smp)

    cnt, smp = _bucket_count(["DUPLICATE_TRANSACTION_REF"])
    add_rule("DQ-PAY-007", "payments", "Duplicate transaction_reference events", "CRITICAL", "Uniqueness", pay_total, cnt, "Duplicate transaction_reference replays must be quarantined before revenue aggregation.", smp)

    cnt, smp = _bucket_count(["UNSUPPORTED_PAYMENT_STATUS"])
    add_rule("DQ-PAY-008", "payments", "Unsupported payment status", "CRITICAL", "Conformity", pay_total, cnt, f"payment_status must be one of {sorted(allowed_statuses)}.", smp)

    cnt, smp = _bucket_count(["UNSUPPORTED_PAYMENT_METHOD"])
    add_rule("DQ-PAY-009", "payments", "Unsupported payment method", "WARNING", "Conformity", pay_total, cnt, f"payment_method must be one of {sorted(allowed_methods)}.", smp)

    cnt, smp = _bucket_count(["PAYMENT_FOR_CANCELLED_TRIP"])
    add_rule("DQ-PAY-010", "payments", "Invalid payment-to-trip relationship (cancelled trip)", "CRITICAL", "Business Rule", pay_total, cnt, "Successful positive payments must not attach to CANCELLED trips.", smp)

    cnt, smp = _bucket_count(["PAYMENT_BEFORE_BOOKING"])
    add_rule("DQ-PAY-011", "payments", "Impossible payment sequence (before booking)", "CRITICAL", "Consistency", pay_total, cnt, "payment_time must not precede trip booking_time.", smp)

    # ---------- TRIPS ----------
    trip_total = con.execute("SELECT COUNT(*) FROM raw.trips;").fetchone()[0]
    bad_trip_seq = con.execute(
        """
        SELECT _source_row_num, trip_id, booking_time, trip_start_time, trip_end_time, trip_status
        FROM raw.trips
        WHERE (trip_status = 'COMPLETED' AND (
            booking_time IS NULL OR trip_start_time IS NULL OR trip_end_time IS NULL
            OR TRY_CAST(trip_start_time AS TIMESTAMPTZ) < TRY_CAST(booking_time AS TIMESTAMPTZ)
            OR TRY_CAST(trip_end_time AS TIMESTAMPTZ) < TRY_CAST(trip_start_time AS TIMESTAMPTZ)
        ))
        OR (trip_status = 'CANCELLED' AND (trip_start_time IS NOT NULL OR trip_end_time IS NOT NULL));
        """
    ).fetchall()
    add_rule(
        "DQ-TRP-001",
        "trips",
        "Trip timestamp sequence consistency",
        "CRITICAL",
        "Consistency",
        trip_total,
        len(bad_trip_seq),
        "COMPLETED trips require booking <= start <= end; CANCELLED trips must have blank start/end.",
        [str(r[1]) for r in bad_trip_seq[:10]],
    )
    for r in bad_trip_seq:
        quarantine_inserts.append(
            (run_id, "trips", int(r[0]), str(r[1]), str(r[1]), "INVALID_TRIP_SEQUENCE", "CRITICAL", f"status={r[5]} booking={r[2]} start={r[3]} end={r[4]}", json.dumps({"trip_id": r[1], "trip_status": r[5], "booking_time": r[2], "trip_start_time": r[3], "trip_end_time": r[4]}), evaluated_at)
        )

    bad_trip_fare = con.execute(
        """
        SELECT _source_row_num, trip_id, expected_fare, trip_status
        FROM raw.trips
        WHERE TRY_CAST(expected_fare AS DOUBLE) IS NULL
           OR TRY_CAST(expected_fare AS DOUBLE) < 0
           OR (trip_status = 'COMPLETED' AND TRY_CAST(expected_fare AS DOUBLE) <= 0);
        """
    ).fetchall()
    add_rule(
        "DQ-TRP-002",
        "trips",
        "Valid non-negative expected_fare",
        "CRITICAL",
        "Validity",
        trip_total,
        len(bad_trip_fare),
        "expected_fare must be numeric, non-negative, and > 0 for COMPLETED trips.",
        [str(r[1]) for r in bad_trip_fare[:10]],
    )

    bad_trip_fk = con.execute(
        """
        SELECT t.trip_id
        FROM raw.trips t
        LEFT JOIN raw.drivers d ON t.driver_id = d.driver_id
        LEFT JOIN raw.vehicles v ON t.vehicle_id = v.vehicle_id
        WHERE d.driver_id IS NULL OR v.vehicle_id IS NULL;
        """
    ).fetchall()
    add_rule(
        "DQ-TRP-003",
        "trips",
        "Trip driver/vehicle referential integrity",
        "CRITICAL",
        "Referential Integrity",
        trip_total,
        len(bad_trip_fk),
        "Every trip must reference existing driver_id and vehicle_id master rows.",
        [str(r[0]) for r in bad_trip_fk[:10]],
    )

    # ---------- GPS EVENTS ----------
    gps_total = con.execute("SELECT COUNT(*) FROM raw.gps_events;").fetchone()[0]
    bad_gps = con.execute(
        f"""
        SELECT _source_row_num, event_id, trip_id, latitude, longitude, speed_kmph,
               CASE
                   WHEN TRY_CAST(latitude AS DOUBLE) IS NULL OR TRY_CAST(latitude AS DOUBLE) NOT BETWEEN {lat_min} AND {lat_max} THEN 'RANGE_LATITUDE'
                   WHEN TRY_CAST(longitude AS DOUBLE) IS NULL OR TRY_CAST(longitude AS DOUBLE) NOT BETWEEN {lon_min} AND {lon_max} THEN 'RANGE_LONGITUDE'
                   WHEN TRY_CAST(speed_kmph AS DOUBLE) IS NULL OR TRY_CAST(speed_kmph AS DOUBLE) NOT BETWEEN {spd_min} AND {spd_max} THEN 'RANGE_SPEED_KMPH'
                   ELSE 'UNKNOWN_GPS_ERROR'
               END AS reason_code
        FROM raw.gps_events
        WHERE TRY_CAST(latitude AS DOUBLE) IS NULL OR TRY_CAST(latitude AS DOUBLE) NOT BETWEEN {lat_min} AND {lat_max}
           OR TRY_CAST(longitude AS DOUBLE) IS NULL OR TRY_CAST(longitude AS DOUBLE) NOT BETWEEN {lon_min} AND {lon_max}
           OR TRY_CAST(speed_kmph AS DOUBLE) IS NULL OR TRY_CAST(speed_kmph AS DOUBLE) NOT BETWEEN {spd_min} AND {spd_max};
        """
    ).fetchall()
    add_rule(
        "DQ-GPS-001",
        "gps_events",
        "Valid GPS coordinates and speed range",
        "WARNING",
        "Validity",
        gps_total,
        len(bad_gps),
        f"Latitude in [{lat_min}, {lat_max}], longitude in [{lon_min}, {lon_max}], speed_kmph in [{spd_min}, {spd_max}]. Quarantined from GPS analytics.",
        [str(r[1]) for r in bad_gps[:10]],
    )
    for r in bad_gps:
        quarantine_inserts.append(
            (
                run_id,
                "gps_events",
                int(r[0]),
                str(r[1]),
                str(r[2]),
                str(r[6]),
                "WARNING",
                f"lat={r[3]} lon={r[4]} speed={r[5]}",
                json.dumps({"event_id": r[1], "trip_id": r[2], "latitude": r[3], "longitude": r[4], "speed_kmph": r[5]}),
                evaluated_at,
            )
        )

    dup_gps = con.execute(
        """
        SELECT _source_row_num, event_id, trip_id
        FROM (
            SELECT _source_row_num, event_id, trip_id,
                   ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY _source_row_num) AS rn
            FROM raw.gps_events
        )
        WHERE rn > 1;
        """
    ).fetchall()
    add_rule(
        "DQ-GPS-002",
        "gps_events",
        "Duplicate GPS event_id replays",
        "WARNING",
        "Uniqueness",
        gps_total,
        len(dup_gps),
        "Duplicate GPS event_id entries are quarantined so speed/activity metrics are not double counted.",
        [str(r[1]) for r in dup_gps[:10]],
    )
    for r in dup_gps:
        quarantine_inserts.append(
            (run_id, "gps_events", int(r[0]), str(r[1]), str(r[2]), "DUPLICATE_GPS_EVENT_ID", "WARNING", f"Duplicate event_id={r[1]}", json.dumps({"event_id": r[1], "trip_id": r[2]}), evaluated_at)
        )

    # ---------- STREAM EVENTS (late arrivals & out-of-order lifecycle) ----------
    stream_total = con.execute("SELECT COUNT(*) FROM raw.stream_events;").fetchone()[0]
    dup_stream = con.execute(
        """
        SELECT _source_row_num, event_id, event_type, trip_id
        FROM (
            SELECT _source_row_num, event_id, event_type, trip_id,
                   ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY _source_row_num) AS rn
            FROM raw.stream_events
        )
        WHERE rn > 1;
        """
    ).fetchall()
    add_rule(
        "DQ-STR-001",
        "stream_events",
        "Duplicate stream event_id replays",
        "WARNING",
        "Uniqueness",
        stream_total,
        len(dup_stream),
        "Stream replay events share event_id and are deduplicated before lifecycle/window aggregation.",
        [str(r[1]) for r in dup_stream[:10]],
    )
    for r in dup_stream:
        quarantine_inserts.append(
            (run_id, "stream_events", int(r[0]), str(r[1]), str(r[3]), "DUPLICATE_STREAM_EVENT_ID", "WARNING", f"Duplicate stream event_id={r[1]} type={r[2]}", json.dumps({"event_id": r[1], "event_type": r[2], "trip_id": r[3]}), evaluated_at)
        )

    late_stream = con.execute(
        f"""
        SELECT event_id, event_type,
               EPOCH(TRY_CAST(publish_time AS TIMESTAMPTZ)) - EPOCH(TRY_CAST(event_time AS TIMESTAMPTZ)) AS lag_sec
        FROM (
            SELECT DISTINCT ON (event_id) event_id, event_type, event_time, publish_time
            FROM raw.stream_events
            ORDER BY event_id, _source_row_num
        )
        WHERE EPOCH(TRY_CAST(publish_time AS TIMESTAMPTZ)) - EPOCH(TRY_CAST(event_time AS TIMESTAMPTZ)) > {late_thresh};
        """
    ).fetchall()
    add_rule(
        "DQ-STR-002",
        "stream_events",
        f"Late-arriving events (publish lag > {late_thresh}s)",
        "WARNING",
        "Timeliness",
        stream_total,
        len(late_stream),
        f"Unique events arriving more than {late_thresh}s after event_time; retained for event-time backfill.",
        [str(r[0]) for r in late_stream[:10]],
    )

    out_of_order_trips = con.execute(
        """
        WITH ordered_pub AS (
            SELECT
                trip_id, event_id, trip_status,
                CAST(source_sequence AS INT) AS seq,
                _source_row_num,
                MAX(CAST(source_sequence AS INT)) OVER (
                    PARTITION BY trip_id
                    ORDER BY _source_row_num
                    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
                ) AS max_prev_seq
            FROM (
                SELECT DISTINCT ON (event_id) trip_id, event_id, trip_status, source_sequence, _source_row_num
                FROM raw.stream_events
                WHERE event_type = 'TRIP'
                ORDER BY event_id, _source_row_num
            )
        )
        SELECT DISTINCT trip_id, event_id, trip_status, seq, max_prev_seq
        FROM ordered_pub
        WHERE max_prev_seq IS NOT NULL AND seq < max_prev_seq;
        """
    ).fetchall()
    add_rule(
        "DQ-STR-003",
        "stream_events",
        "Out-of-order TRIP lifecycle deliveries",
        "WARNING",
        "Consistency",
        con.execute("SELECT COUNT(DISTINCT event_id) FROM raw.stream_events WHERE event_type = 'TRIP';").fetchone()[0],
        len(out_of_order_trips),
        "TRIP events delivered out of source_sequence order (e.g., T1 DRIVER_ASSIGNED after COMPLETED); reordered by event_time + source_sequence.",
        [f"{r[0]}:{r[1]}" for r in out_of_order_trips[:10]],
    )

    early_pub = con.execute(
        """
        SELECT event_id
        FROM raw.stream_events
        WHERE TRY_CAST(publish_time AS TIMESTAMPTZ) < TRY_CAST(event_time AS TIMESTAMPTZ);
        """
    ).fetchall()
    add_rule(
        "DQ-STR-004",
        "stream_events",
        "Impossible publish_time < event_time",
        "CRITICAL",
        "Consistency",
        stream_total,
        len(early_pub),
        "A message cannot be published prior to the event occurring.",
        [str(r[0]) for r in early_pub[:10]],
    )

    # Persist quarantine and rule audit rows.
    if quarantine_inserts:
        con.executemany(
            """
            INSERT INTO quarantine.rejected_records
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            quarantine_inserts,
        )

    con.executemany(
        """
        INSERT INTO audit.dq_rule_results
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        [
            (
                run_id,
                r.rule_id,
                r.dataset,
                r.rule_name,
                r.severity,
                r.category,
                r.records_evaluated,
                r.records_failed,
                r.status,
                r.description,
                json.dumps(r.sample_ids),
                evaluated_at,
            )
            for r in rules
        ],
    )

    critical_failed_rules = [r.to_dict() for r in rules if r.severity == "CRITICAL" and r.records_failed > 0]
    warning_failed_rules = [r.to_dict() for r in rules if r.severity == "WARNING" and r.records_failed > 0]
    passed_rules = [r.to_dict() for r in rules if r.records_failed == 0]

    return {
        "run_id": run_id,
        "evaluated_at_utc": evaluated_at,
        "total_rules": len(rules),
        "passed_rules": len(passed_rules),
        "critical_failed_rule_count": len(critical_failed_rules),
        "critical_failed_records_total": sum(r["records_failed"] for r in critical_failed_rules),
        "warning_failed_rule_count": len(warning_failed_rules),
        "warning_failed_records_total": sum(r["records_failed"] for r in warning_failed_rules),
        "quarantine_records_logged": len(quarantine_inserts),
        "rules": [r.to_dict() for r in rules],
    }
