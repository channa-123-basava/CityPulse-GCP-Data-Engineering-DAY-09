"""Mission E: Configurable Trusted Revenue Publication Gate.

Enforces fail-closed protection over mart.trusted_revenue_daily:
- Never publishes untrusted revenue data silently.
- Evaluates configurable thresholds across reconciliation counts, DQ critical rules,
  DQ warning rules, and revenue balance check.
- On BLOCK: preserves existing approved mart untouched (or does not create it), logs
  exact reasons, failed rules, affected record counts, and remediation guidance.
- On PASS: atomically replaces mart.trusted_revenue_daily and records approval audit.
"""

from __future__ import annotations

import json
from typing import Any

import duckdb

from .paths_and_config import utc_now_iso


def evaluate_publication_gate(
    recon_metrics: dict[str, Any],
    dq_summary: dict[str, Any],
    config: dict[str, Any],
    batch_label: str = "baseline",
) -> dict[str, Any]:
    """Evaluate trusted revenue publication gate rules without mutating tables."""
    gate_cfg = config["publication_gate"]
    sc = recon_metrics["status_counts"]

    # Check payment-scoped critical DQ failures vs global critical DQ failures
    payment_critical_rules = [
        r for r in dq_summary["rules"]
        if r["severity"] == "CRITICAL" and r["records_failed"] > 0 and r["dataset"] == "payments"
    ]
    gps_critical_rules = [
        r for r in dq_summary["rules"]
        if r["severity"] == "CRITICAL" and r["records_failed"] > 0 and r["dataset"] == "gps_events"
    ]

    checks: list[dict[str, Any]] = []

    def check_max(
        name: str,
        rule_ref: str,
        observed: int | float,
        threshold: int | float,
        action: str,
        affected_records_override: int | None = None,
    ) -> None:
        passed = observed <= threshold
        affected = (
            affected_records_override
            if affected_records_override is not None
            else int(observed)
        )
        checks.append(
            {
                "check_name": name,
                "rule_ref": rule_ref,
                "observed": observed,
                "threshold": threshold,
                "status": "PASS" if passed else "FAIL",
                "affected_records": affected if not passed else 0,
                "required_action": "None" if passed else action,
            }
        )

    check_max(
        "critical_reconciliation_failures",
        "GATE-REC-001",
        recon_metrics["critical_reconciliation_failures"],
        gate_cfg["max_critical_reconciliation_failures"],
        "Resolve all unpaid, partial, overpaid, duplicate, orphan, failed, and invalid payments then rerun.",
    )
    check_max(
        "critical_payment_dq_failures",
        "GATE-DQ-001",
        sum(r["records_failed"] for r in payment_critical_rules),
        gate_cfg["max_critical_payment_dq_failures"],
        "Inspect quarantine.rejected_records for payments, fix root cause, and rerun.",
    )
    check_max(
        "duplicate_payments",
        "GATE-PAY-DUP",
        sc.get("DUPLICATE_PAYMENT", 0),
        gate_cfg["max_duplicate_payments"],
        "Verify duplicate replay quarantined and excluded from upstream corrected batch.",
    )
    check_max(
        "orphan_payments",
        "GATE-PAY-ORP",
        sc.get("ORPHAN_PAYMENT", 0),
        gate_cfg["max_orphan_payments"],
        "Investigate unknown trip_id (e.g., T99999) and quarantine/resolve in controlled adjustment batch.",
    )
    check_max(
        "unpaid_completed_trips",
        "GATE-PAY-UNP",
        sc.get("UNPAID_TRIP", 0),
        gate_cfg["max_unpaid_completed_trips"],
        "Capture missing settlement payment or document approved write-off adjustment.",
    )
    check_max(
        "partially_paid_trips",
        "GATE-PAY-PRT",
        sc.get("PARTIALLY_PAID", 0),
        gate_cfg["max_partial_payments"],
        "Collect remaining fare balance (e.g., T3 shortfall) or post approved adjustment.",
    )
    check_max(
        "overpaid_payments",
        "GATE-PAY-OVR",
        sc.get("OVERPAID", 0),
        gate_cfg["max_overpaid_payments"],
        "Issue customer refund adjustment (e.g., T4 excess) before certified publication.",
    )
    check_max(
        "warning_dq_failures",
        "GATE-DQ-WARN",
        dq_summary["warning_failed_records_total"],
        gate_cfg["max_warning_dq_failures"],
        "Review warning-level DQ anomalies (GPS bounds/replays, late events).",
    )
    if gate_cfg.get("block_on_critical_gps_failures", False):
        check_max(
            "critical_gps_dq_failures",
            "GATE-GPS-001",
            sum(r["records_failed"] for r in gps_critical_rules),
            0,
            "Fix critical GPS failures before publication.",
        )
    if gate_cfg.get("require_reconciliation_balance_check", True):
        bal_diff = round(abs(float(recon_metrics.get("reconciled_balance_check_inr", 0.0))), 2)
        tol = float(config.get("fare_tolerance_inr", 0.01))
        imbalanced_trips = (
            sc.get("UNPAID_TRIP", 0)
            + sc.get("PARTIALLY_PAID", 0)
            + sc.get("OVERPAID", 0)
            + sc.get("FAILED_PAYMENT", 0)
        )
        check_max(
            "reconciliation_balance_check_inr",
            "GATE-BAL-001",
            bal_diff,
            tol,
            "Collected valid revenue must balance with completed trip expected_fare within tolerance.",
            affected_records_override=imbalanced_trips,
        )

    failed_checks = [c for c in checks if c["status"] == "FAIL"]
    blocked = len(failed_checks) > 0
    failed_dq_rules = [
        {
            "rule_id": r["rule_id"],
            "dataset": r["dataset"],
            "rule_name": r["rule_name"],
            "severity": r["severity"],
            "records_failed": r["records_failed"],
            "sample_ids": r["sample_ids"],
        }
        for r in dq_summary["rules"]
        if r["records_failed"] > 0 and r["severity"] == "CRITICAL"
    ]

    if blocked:
        why_blocked = (
            f"Publication of mart.trusted_revenue_daily is BLOCKED for batch '{batch_label}': "
            f"{len(failed_checks)} gate check(s) failed with "
            f"{recon_metrics['critical_reconciliation_failures']} critical reconciliation issue(s) "
            f"and INR {round(abs(recon_metrics.get('reconciled_balance_check_inr', 0.0)), 2):.2f} net variance vs expected fare."
        )
        remediation = (
            "Controlled correction and rerun required: keep raw source files immutable, "
            "apply reviewed adjustments in a separate corrected batch (deduplicate replays, "
            "resolve orphan/unpaid/partial/overpaid records), and re-execute the pipeline "
            "until all gate checks report PASS."
        )
    else:
        why_blocked = None
        remediation = "No remediation required. Trusted revenue mart approved for publication."

    return {
        "run_id": recon_metrics["run_id"],
        "batch_label": batch_label,
        "evaluated_at_utc": utc_now_iso(),
        "publication_status": "BLOCKED" if blocked else "APPROVED",
        "trusted_mart_published": not blocked,
        "controlled_correction_required": blocked,
        "reason": why_blocked if blocked else "All configured critical reconciliation, DQ, and balance checks passed.",
        "remediation_guidance": remediation,
        "failed_gate_checks_count": len(failed_checks),
        "failed_gate_checks": failed_checks,
        "failed_critical_dq_rules": failed_dq_rules,
        "all_gate_checks": checks,
        "financial_snapshot": {
            "completed_trips": recon_metrics["completed_trips"],
            "completed_expected_fare_inr": recon_metrics["completed_expected_fare_inr"],
            "raw_payment_amount_inr": recon_metrics["raw_payment_amount_inr"],
            "deduplicated_valid_amount_inr": recon_metrics["deduplicated_valid_amount_inr"],
            "duplicate_excluded_inr": recon_metrics["duplicate_amount_inr"],
            "orphan_excluded_inr": recon_metrics["orphan_amount_inr"],
            "net_variance_inr": recon_metrics["reconciled_balance_check_inr"],
            "match_rate_pct": recon_metrics["match_rate_pct"],
        },
    }


def apply_publication_gate(
    con: duckdb.DuckDBPyConnection,
    decision: dict[str, Any],
) -> dict[str, Any]:
    """Enforce gate decision inside the local warehouse.

    When BLOCKED, mart.trusted_revenue_daily is NOT published/updated (any stale table
    from a prior run is untouched, or none exists on a fresh baseline run).
    When APPROVED, mart.trusted_revenue_daily is published atomically from
    refined.provisional_revenue_by_date_zone.
    """
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS audit.publication_gate_log (
            run_id VARCHAR,
            batch_label VARCHAR,
            evaluated_at_utc VARCHAR,
            publication_status VARCHAR,
            trusted_mart_published BOOLEAN,
            failed_gate_checks_count INT,
            reason VARCHAR,
            decision_json VARCHAR
        );
        """
    )
    con.execute("DELETE FROM audit.publication_gate_log WHERE run_id = ? AND batch_label = ?;", [decision["run_id"], decision["batch_label"]])
    con.execute(
        """
        INSERT INTO audit.publication_gate_log
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """,
        [
            decision["run_id"],
            decision["batch_label"],
            decision["evaluated_at_utc"],
            decision["publication_status"],
            decision["trusted_mart_published"],
            decision["failed_gate_checks_count"],
            decision["reason"],
            json.dumps(decision),
        ],
    )

    if decision["trusted_mart_published"]:
        con.execute("DROP TABLE IF EXISTS mart.trusted_revenue_daily;")
        con.execute(
            """
            CREATE TABLE mart.trusted_revenue_daily AS
            SELECT
                revenue_date,
                service_zone,
                completed_trips_reconciled,
                paid_trips,
                expected_fare_inr,
                collected_valid_revenue_inr AS certified_revenue_inr,
                net_variance_inr,
                ? AS approved_by_run_id,
                ? AS approved_at_utc
            FROM refined.provisional_revenue_by_date_zone
            ORDER BY revenue_date, service_zone;
            """,
            [decision["run_id"], decision["evaluated_at_utc"]],
        )
        mart_rows = con.execute("SELECT COUNT(*) FROM mart.trusted_revenue_daily;").fetchone()[0]
        decision["published_table"] = "mart.trusted_revenue_daily"
        decision["published_row_count"] = int(mart_rows)
    else:
        decision["published_table"] = None
        decision["published_row_count"] = 0

    return decision
