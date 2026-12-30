"""Comprehensive unit, integration, and end-to-end tests for Member 4.

Uses pytest (installed in the workspace). Also validates compatibility with
Member 1's iam.json/incoming fixtures, Member 2's handoff manifest, and Member 3's
read-only results/ without mutating any previous member's files.
"""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from member4_analytics_quality.src.analytics_engine import run_analytics_queries
from member4_analytics_quality.src.data_quality import (
    classify_payment_record,
    is_valid_utc_timestamp,
    parse_money,
    run_data_quality_checks,
)
from member4_analytics_quality.src.governance_cost import (
    authorize_m4,
    run_iam_simulation,
    run_secret_scan,
    verify_pii_masking,
)
from member4_analytics_quality.src.ingestion_loader import load_raw_layer, open_warehouse
from member4_analytics_quality.src.member3_bridge import inspect_member3_outputs
from member4_analytics_quality.src.monitoring import build_operational_scorecard
from member4_analytics_quality.src.paths_and_config import (
    M4_ANALYTICS_OUT,
    M4_DEMO_OUT,
    M4_GOVERNANCE_OUT,
    M4_MONITORING_OUT,
    M4_RECON_OUT,
    MEMBER1_IAM_FILE,
    MEMBER1_INCOMING,
    load_iam_policy,
    load_json,
    load_quality_config,
    mask_keep_last4,
    pseudonymise_id,
)
from member4_analytics_quality.src.quality_gate import (
    apply_publication_gate,
    evaluate_publication_gate,
)
from member4_analytics_quality.src.reconciliation import (
    build_refined_and_reconcile,
    classify_reconciliation_status,
)
from member4_analytics_quality.src.run_pipeline import run_corrected_demo


@pytest.fixture(scope="module")
def config():
    return load_quality_config()


@pytest.fixture(scope="module")
def iam_policy():
    return load_iam_policy()


@pytest.fixture(scope="module")
def b1_warehouse(config):
    """Build an isolated in-memory DuckDB warehouse from immutable B1 inputs."""
    con = open_warehouse(Path(":memory:"))
    load_summary = load_raw_layer(con, input_dir=MEMBER1_INCOMING, run_id="TEST_B1")
    dq_summary = run_data_quality_checks(con, config, run_id="TEST_B1")
    recon_metrics = build_refined_and_reconcile(con, config, run_id="TEST_B1")
    gate_decision = evaluate_publication_gate(recon_metrics, dq_summary, config, batch_label="test_b1")
    gate_decision = apply_publication_gate(con, gate_decision)
    yield {
        "con": con,
        "load": load_summary,
        "dq": dq_summary,
        "recon": recon_metrics,
        "gate": gate_decision,
    }
    con.close()


# =============================================================================
# UNIT TESTS - Mission E Payment Reconciliation & Data Quality
# =============================================================================

class TestUnitReconciliationClassification:
    def test_paid_exact_match(self):
        assert classify_reconciliation_status(
            trip_exists=True,
            trip_status="COMPLETED",
            payment_status="SUCCESS",
            payment_amount=Decimal("100.00"),
            expected_fare=Decimal("100.00"),
            is_duplicate=False,
            is_invalid_payment=False,
        ) == "PAID"

    def test_paid_within_tolerance(self):
        assert classify_reconciliation_status(
            trip_exists=True,
            trip_status="COMPLETED",
            payment_status="SUCCESS",
            payment_amount=Decimal("100.01"),
            expected_fare=Decimal("100.00"),
            is_duplicate=False,
            is_invalid_payment=False,
        ) == "PAID"

    def test_unpaid_trip(self):
        assert classify_reconciliation_status(
            trip_exists=True,
            trip_status="COMPLETED",
            payment_status=None,
            payment_amount=Decimal("0.00"),
            expected_fare=Decimal("104.00"),
            is_duplicate=False,
            is_invalid_payment=False,
        ) == "UNPAID_TRIP"

    def test_partial_payment_calculation(self):
        assert classify_reconciliation_status(
            trip_exists=True,
            trip_status="COMPLETED",
            payment_status="SUCCESS",
            payment_amount=Decimal("53.00"),
            expected_fare=Decimal("106.00"),
            is_duplicate=False,
            is_invalid_payment=False,
        ) == "PARTIALLY_PAID"

    def test_overpayment_calculation(self):
        assert classify_reconciliation_status(
            trip_exists=True,
            trip_status="COMPLETED",
            payment_status="SUCCESS",
            payment_amount=Decimal("118.00"),
            expected_fare=Decimal("108.00"),
            is_duplicate=False,
            is_invalid_payment=False,
        ) == "OVERPAID"

    def test_duplicate_takes_precedence(self):
        assert classify_reconciliation_status(
            trip_exists=True,
            trip_status="COMPLETED",
            payment_status="SUCCESS",
            payment_amount=Decimal("100.00"),
            expected_fare=Decimal("100.00"),
            is_duplicate=True,
            is_invalid_payment=False,
        ) == "DUPLICATE_PAYMENT"

    def test_orphan_payment(self):
        assert classify_reconciliation_status(
            trip_exists=False,
            trip_status=None,
            payment_status="SUCCESS",
            payment_amount=Decimal("250.00"),
            expected_fare=None,
            is_duplicate=False,
            is_invalid_payment=False,
        ) == "ORPHAN_PAYMENT"

    def test_invalid_payment(self):
        assert classify_reconciliation_status(
            trip_exists=True,
            trip_status="COMPLETED",
            payment_status="BOGUS",
            payment_amount=Decimal("-50.00"),
            expected_fare=Decimal("100.00"),
            is_duplicate=False,
            is_invalid_payment=True,
        ) == "INVALID_PAYMENT"

    def test_cancelled_trip_payment(self):
        assert classify_reconciliation_status(
            trip_exists=True,
            trip_status="CANCELLED",
            payment_status="SUCCESS",
            payment_amount=Decimal("100.00"),
            expected_fare=Decimal("0.00"),
            is_duplicate=False,
            is_invalid_payment=False,
        ) == "PAYMENT_FOR_CANCELLED_TRIP"

    def test_failed_payment(self):
        assert classify_reconciliation_status(
            trip_exists=True,
            trip_status="COMPLETED",
            payment_status="FAILED",
            payment_amount=Decimal("100.00"),
            expected_fare=Decimal("100.00"),
            is_duplicate=False,
            is_invalid_payment=False,
        ) == "FAILED_PAYMENT"


class TestUnitDataQualityRules:
    def setup_method(self):
        self.trips = {
            "T10": {"trip_status": "COMPLETED", "booking_time": "2026-12-21T00:00:00Z"},
            "T11": {"trip_status": "CANCELLED", "booking_time": "2026-12-21T00:00:00Z"},
        }
        self.statuses = {"SUCCESS", "PARTIAL", "FAILED", "REFUNDED"}
        self.methods = {"CARD", "UPI", "CASH", "WALLET"}

    def test_valid_payment_passes(self):
        rec = {
            "payment_id": "P10",
            "trip_id": "T10",
            "transaction_reference": "REF10",
            "payment_time": "2026-12-21T00:20:00Z",
            "amount": "150.00",
            "payment_status": "SUCCESS",
            "payment_method": "UPI",
        }
        assert classify_payment_record(rec, self.trips, self.statuses, self.methods) == []

    def test_missing_identifiers_critical(self):
        rec = {
            "payment_id": "",
            "trip_id": None,
            "transaction_reference": "   ",
            "payment_time": "2026-12-21T00:20:00Z",
            "amount": "100",
            "payment_status": "SUCCESS",
            "payment_method": "CARD",
        }
        codes = {c for c, sev, _ in classify_payment_record(rec, self.trips, self.statuses, self.methods) if sev == "CRITICAL"}
        assert {"MISSING_PAYMENT_ID", "MISSING_TRIP_ID", "MISSING_TRANSACTION_REFERENCE"}.issubset(codes)

    def test_negative_and_invalid_amounts(self):
        neg = {
            "payment_id": "P1", "trip_id": "T10", "transaction_reference": "R1",
            "payment_time": "2026-12-21T00:20:00Z", "amount": "-25.50",
            "payment_status": "SUCCESS", "payment_method": "CARD",
        }
        codes_neg = {c for c, _, _ in classify_payment_record(neg, self.trips, self.statuses, self.methods)}
        assert "NEGATIVE_PAYMENT_AMOUNT" in codes_neg

        zero = dict(neg, amount="0")
        issues_zero = classify_payment_record(zero, self.trips, self.statuses, self.methods)
        assert ("ZERO_PAYMENT_AMOUNT", "WARNING") in [(c, s) for c, s, _ in issues_zero]

        bad = dict(neg, amount="NaN")
        codes_bad = {c for c, _, _ in classify_payment_record(bad, self.trips, self.statuses, self.methods)}
        assert "INVALID_PAYMENT_AMOUNT" in codes_bad

    def test_bad_timestamp_and_payment_before_booking(self):
        bad_ts = {
            "payment_id": "P2", "trip_id": "T10", "transaction_reference": "R2",
            "payment_time": "2026-12-21 00:20:00", "amount": "100",
            "payment_status": "SUCCESS", "payment_method": "CARD",
        }
        assert "INVALID_PAYMENT_TIMESTAMP" in {c for c, _, _ in classify_payment_record(bad_ts, self.trips, self.statuses, self.methods)}

        early = dict(bad_ts, payment_time="2026-12-20T23:55:00Z")
        assert "PAYMENT_BEFORE_BOOKING" in {c for c, _, _ in classify_payment_record(early, self.trips, self.statuses, self.methods)}

    def test_unsupported_status_and_cancelled_trip(self):
        rec = {
            "payment_id": "P3", "trip_id": "T11", "transaction_reference": "R3",
            "payment_time": "2026-12-21T00:20:00Z", "amount": "100",
            "payment_status": "UNKNOWN_STATE", "payment_method": "CRYPTO",
        }
        codes = {(c, s) for c, s, _ in classify_payment_record(rec, self.trips, self.statuses, self.methods)}
        assert ("UNSUPPORTED_PAYMENT_STATUS", "CRITICAL") in codes
        assert ("UNSUPPORTED_PAYMENT_METHOD", "WARNING") in codes

        canc = dict(rec, payment_status="SUCCESS", payment_method="CARD")
        codes2 = {c for c, _, _ in classify_payment_record(canc, self.trips, self.statuses, self.methods)}
        assert "PAYMENT_FOR_CANCELLED_TRIP" in codes2

    def test_unknown_trip_reference(self):
        rec = {
            "payment_id": "PX", "trip_id": "T99999", "transaction_reference": "REFX",
            "payment_time": "2026-12-21T00:20:00Z", "amount": "250",
            "payment_status": "SUCCESS", "payment_method": "CARD",
        }
        assert "UNKNOWN_TRIP_REFERENCE" in {c for c, _, _ in classify_payment_record(rec, self.trips, self.statuses, self.methods)}

    def test_helpers(self):
        assert is_valid_utc_timestamp("2026-12-21T00:00:00Z") is True
        assert is_valid_utc_timestamp("2026-13-40T00:00:00Z") is False
        assert parse_money("123.45") == Decimal("123.45")
        assert parse_money("abc") is None
        assert mask_keep_last4("REF12345") == "****2345"
        assert mask_keep_last4("REF0") == "****"
        assert pseudonymise_id("D0", "DRV") == pseudonymise_id("D0", "DRV")
        assert pseudonymise_id("D0", "DRV") != pseudonymise_id("D1", "DRV")


class TestUnitPublicationGateAndIAM:
    def test_gate_blocks_on_critical_failure(self, config):
        recon = {
            "run_id": "TEST_BLK",
            "completed_trips": 100,
            "completed_expected_fare_inr": 10000.0,
            "raw_payment_amount_inr": 10250.0,
            "deduplicated_valid_amount_inr": 10000.0,
            "duplicate_amount_inr": 0.0,
            "orphan_amount_inr": 250.0,
            "reconciled_balance_check_inr": 0.0,
            "match_rate_pct": 99.0,
            "critical_reconciliation_failures": 1,
            "status_counts": {"PAID": 99, "ORPHAN_PAYMENT": 1},
        }
        dq = {"rules": [], "warning_failed_records_total": 0}
        dec = evaluate_publication_gate(recon, dq, config, batch_label="unit_blk")
        assert dec["publication_status"] == "BLOCKED"
        assert dec["trusted_mart_published"] is False
        assert dec["controlled_correction_required"] is True
        assert len(dec["failed_gate_checks"]) >= 2

    def test_gate_approves_clean_batch(self, config):
        recon = {
            "run_id": "TEST_OK",
            "completed_trips": 100,
            "completed_expected_fare_inr": 10000.0,
            "raw_payment_amount_inr": 10000.0,
            "deduplicated_valid_amount_inr": 10000.0,
            "duplicate_amount_inr": 0.0,
            "orphan_amount_inr": 0.0,
            "reconciled_balance_check_inr": 0.0,
            "match_rate_pct": 100.0,
            "critical_reconciliation_failures": 0,
            "status_counts": {"PAID": 100},
        }
        dq = {"rules": [], "warning_failed_records_total": 0}
        dec = evaluate_publication_gate(recon, dq, config, batch_label="unit_ok")
        assert dec["publication_status"] == "APPROVED"
        assert dec["trusted_mart_published"] is True
        assert dec["controlled_correction_required"] is False

    def test_iam_least_privilege_scenarios(self, iam_policy):
        _, sim = run_iam_simulation(iam_policy)
        assert sim["all_passed"] is True
        assert sim["member1_allowlist_preserved"] is True
        with pytest.raises(PermissionError):
            authorize_m4("analytics", "raw.create", iam_policy)
        with pytest.raises(PermissionError):
            authorize_m4("analytics", "refined.write", iam_policy)
        assert authorize_m4("analytics", "approved_mart.query", iam_policy) is True

    def test_no_secrets_in_member4_code(self):
        scan = run_secret_scan()
        assert scan["finding_count"] == 0, f"Unexpected secret findings: {scan['findings']}"


# =============================================================================
# INTEGRATION TESTS - B1 Datasets, Reconciliation, Analytics, Gate, M1/M2/M3
# =============================================================================

class TestIntegrationB1Pipeline:
    def test_b1_reconciliation_exact_fixture_counts(self, b1_warehouse):
        m = b1_warehouse["recon"]
        sc = m["status_counts"]
        assert m["raw_payment_arrivals"] == 22501
        assert m["deduplicated_valid_payments"] == 22499  # 22501 - 1 dup P0 - 1 orphan PX
        assert sc["PAID"] == 22497
        assert sc["UNPAID_TRIP"] == 1
        assert sc["PARTIALLY_PAID"] == 1
        assert sc["OVERPAID"] == 1
        assert sc["DUPLICATE_PAYMENT"] == 1
        assert sc["ORPHAN_PAYMENT"] == 1
        assert m["completed_expected_fare_inr"] == 5575500.0
        assert m["deduplicated_valid_amount_inr"] == 5575353.0
        assert m["duplicate_amount_inr"] == 100.0
        assert m["orphan_amount_inr"] == 250.0
        # Cross-check Member 2 stream successful payment incl. orphan = 5,575,603.00
        assert m["stream_successful_payment_incl_orphan_inr"] == 5575603.0
        # Out-of-order T1 protected (DRIVER_ASSIGNED after COMPLETED does not regress)
        assert m["lifecycle_snapshot_mismatches"] == 0
        assert m["out_of_order_trips_protected"] >= 1

    def test_specific_b1_edge_records_in_warehouse(self, b1_warehouse):
        con = b1_warehouse["con"]
        rows = {
            r[0]: r[1]
            for r in con.execute(
                """
                SELECT trip_id, reconciliation_status
                FROM refined.payment_reconciliation_detail
                WHERE trip_id IN ('T0','T2','T3','T4','T99999')
                  AND reconciliation_status <> 'PAID';
                """
            ).fetchall()
        }
        assert rows["T0"] == "DUPLICATE_PAYMENT"
        assert rows["T2"] == "UNPAID_TRIP"
        assert rows["T3"] == "PARTIALLY_PAID"
        assert rows["T4"] == "OVERPAID"
        assert rows["T99999"] == "ORPHAN_PAYMENT"

    def test_baseline_publication_gate_blocks_mart(self, b1_warehouse):
        gate = b1_warehouse["gate"]
        con = b1_warehouse["con"]
        assert gate["publication_status"] == "BLOCKED"
        assert gate["trusted_mart_published"] is False
        tables = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='mart';").fetchall()}
        assert "trusted_revenue_daily" not in tables

    def test_all_11_analytics_queries_validate(self, b1_warehouse, tmp_path):
        summary = run_analytics_queries(b1_warehouse["con"], out_dir=tmp_path)
        assert summary["total_queries_executed"] == 11
        assert summary["all_validations_passed"] is True
        assert summary["execution_engine"] == "DUCKDB_LOCAL_SIMULATION"
        assert summary["bigquery_deployed"] is False

    def test_pii_masking_view_excludes_sensitive_columns(self, b1_warehouse):
        res = verify_pii_masking(b1_warehouse["con"])
        assert res["rider_id_excluded"] is True
        assert res["raw_driver_id_excluded"] is True

    def test_idempotent_reconciliation_rerun(self, b1_warehouse, config):
        con = b1_warehouse["con"]
        first = b1_warehouse["recon"]
        second = build_refined_and_reconcile(con, config, run_id="TEST_B1_RERUN2")
        assert first["deduplicated_valid_payments"] == second["deduplicated_valid_payments"]
        assert first["deduplicated_valid_amount_inr"] == second["deduplicated_valid_amount_inr"]
        assert first["status_counts"] == second["status_counts"]
        detail_count = con.execute("SELECT COUNT(*) FROM refined.payment_reconciliation_detail;").fetchone()[0]
        assert detail_count == 22502  # 22501 raw payment arrivals + 1 unpaid trip T2

    def test_monitoring_scorecard_integrates_m1_m2_m3(self, b1_warehouse, config):
        m3 = inspect_member3_outputs()
        assert m3["datasets_combined"] is False
        assert m3["member3_results_present"] is True
        rows, payload = build_operational_scorecard(
            run_id="TEST_MON",
            load_summary=b1_warehouse["load"],
            dq_summary=b1_warehouse["dq"],
            recon_metrics=b1_warehouse["recon"],
            gate_decision=b1_warehouse["gate"],
            analytics_summary={"total_queries_executed": 11, "all_validations_passed": True, "queries": [{"validation": {"passed": True}}] * 11},
            m3_summary=m3,
            total_duration_seconds=2.5,
            config=config,
            batch_label="test_b1",
        )
        assert len(rows) >= 18
        assert payload["trusted_mart_publication_status"] == "BLOCKED"
        assert payload["member2_integration"]["beam_comparison"] == "PASS"

    def test_member1_iam_compatibility(self, iam_policy):
        m1_iam = load_json(MEMBER1_IAM_FILE)
        for role, actions in m1_iam.items():
            assert set(actions).issubset(set(iam_policy["roles"][role]["allowed_actions"]))


# =============================================================================
# END-TO-END TEST - Controlled Recovery Demo + Generated Output Verification
# =============================================================================

class TestEndToEndRecoveryAndArtifacts:
    def test_controlled_recovery_flips_gate_to_approved(self, config, tmp_path):
        summary = run_corrected_demo(config, run_id="TEST_E2E", out_dir=tmp_path)
        assert summary["baseline_incoming_modified"] is False
        assert summary["publication_status"] == "APPROVED"
        assert summary["trusted_mart_published"] is True
        assert summary["certified_revenue_inr"] == 5575500.0
        assert summary["expected_fare_inr"] == 5575500.0
        assert summary["net_variance_inr"] == 0.0
        assert summary["idempotent_rerun_verified"] is True
        assert summary["rerun_revenue_inr"] == 5575500.0

    def test_pipeline_generated_outputs_exist(self):
        expected_files = [
            M4_RECON_OUT / "payment_reconciliation_detail.csv",
            M4_RECON_OUT / "daily_reconciliation_summary.csv",
            M4_RECON_OUT / "duplicate_payments_report.csv",
            M4_RECON_OUT / "orphan_payments_report.csv",
            M4_RECON_OUT / "unpaid_partially_paid_report.csv",
            M4_RECON_OUT / "overpaid_payments_report.csv",
            M4_RECON_OUT / "revenue_by_date_service_zone.csv",
            M4_RECON_OUT / "data_quality_scorecard.csv",
            M4_RECON_OUT / "data_quality_scorecard.json",
            M4_RECON_OUT / "publication_gate_decision.json",
            M4_ANALYTICS_OUT / "analytics_validation_summary.json",
            M4_GOVERNANCE_OUT / "iam_access_matrix.csv",
            M4_GOVERNANCE_OUT / "iam_simulation_results.json",
            M4_GOVERNANCE_OUT / "cost_optimisation_comparison.json",
            M4_GOVERNANCE_OUT / "secret_scan_report.json",
            M4_MONITORING_OUT / "operational_scorecard.csv",
            M4_MONITORING_OUT / "operational_scorecard.json",
            M4_DEMO_OUT / "corrected_batch_summary.json",
        ]
        for p in expected_files:
            assert p.exists() and p.stat().st_size > 0, f"Missing or empty output: {p}"
