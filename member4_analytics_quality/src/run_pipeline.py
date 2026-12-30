"""End-to-end CLI orchestrator for CityPulse Day 09 Member 4.

Usage examples (from repository root):
  python -m member4_analytics_quality.src.run_pipeline --stage all
  python -m member4_analytics_quality.src.run_pipeline --stage reconcile
  python -m member4_analytics_quality.src.run_pipeline --stage gate
  python -m member4_analytics_quality.src.run_pipeline --stage analytics
  python -m member4_analytics_quality.src.run_pipeline --stage analytics --query 07
  python -m member4_analytics_quality.src.run_pipeline --stage governance
  python -m member4_analytics_quality.src.run_pipeline --stage corrected_demo
  python -m member4_analytics_quality.src.run_pipeline --stage monitoring
"""

from __future__ import annotations

import argparse
import csv
import shutil
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from .analytics_engine import run_analytics_queries
from .data_quality import run_data_quality_checks
from .governance_cost import (
    run_cost_optimisation_benchmark,
    run_iam_simulation,
    run_secret_scan,
    verify_pii_masking,
    write_iam_matrix_csv,
)
from .ingestion_loader import load_raw_layer, open_warehouse
from .member3_bridge import inspect_member3_outputs
from .monitoring import build_operational_scorecard, format_terminal_scorecard, write_monitoring_outputs
from .paths_and_config import (
    DEFAULT_DUCKDB_PATH,
    M4_ANALYTICS_OUT,
    M4_DEMO_OUT,
    M4_GOVERNANCE_OUT,
    M4_MONITORING_OUT,
    M4_RECON_OUT,
    M4_RUNTIME_DIR,
    MEMBER1_INCOMING,
    ensure_output_dirs,
    load_quality_config,
    write_json,
)
from .quality_gate import apply_publication_gate, evaluate_publication_gate
from .reconciliation import build_refined_and_reconcile


def export_reconciliation_outputs(con, dq_summary: dict[str, Any], gate_decision: dict[str, Any]) -> dict[str, Path]:
    """Export all Mission E reconciliation & data-quality CSV/JSON deliverables."""
    M4_RECON_OUT.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    queries = {
        "detail": ("payment_reconciliation_detail.csv", "SELECT * FROM refined.payment_reconciliation_detail ORDER BY reconciliation_date, service_zone, reconciliation_id;"),
        "daily": ("daily_reconciliation_summary.csv", "SELECT * FROM refined.daily_reconciliation_summary ORDER BY reconciliation_date;"),
        "duplicates": ("duplicate_payments_report.csv", "SELECT * FROM quarantine.duplicate_payments ORDER BY _source_row_num;"),
        "orphans": ("orphan_payments_report.csv", "SELECT * FROM quarantine.orphan_payments ORDER BY _source_row_num;"),
        "unpaid_partial": (
            "unpaid_partially_paid_report.csv",
            """
            SELECT * FROM refined.payment_reconciliation_detail
            WHERE reconciliation_status IN ('UNPAID_TRIP', 'PARTIALLY_PAID', 'FAILED_PAYMENT')
            ORDER BY reconciliation_status, trip_id;
            """,
        ),
        "overpaid": (
            "overpaid_payments_report.csv",
            """
            SELECT * FROM refined.payment_reconciliation_detail
            WHERE reconciliation_status = 'OVERPAID'
            ORDER BY trip_id;
            """,
        ),
        "revenue_zone": (
            "revenue_by_date_service_zone.csv",
            "SELECT * FROM refined.provisional_revenue_by_date_zone ORDER BY revenue_date, service_zone;",
        ),
        "rejected_audit": (
            "rejected_records_audit.csv",
            """
            SELECT dataset, source_row_num, record_id, trip_id, reason_code, severity, detail, original_payload_json, quarantined_at_utc
            FROM quarantine.rejected_records
            WHERE run_id = (SELECT run_id FROM audit.dq_rule_results ORDER BY evaluated_at_utc DESC LIMIT 1)
            ORDER BY dataset, severity, source_row_num;
            """,
        ),
    }

    for key, (fname, sql) in queries.items():
        df = con.execute(sql).fetchdf()
        p = M4_RECON_OUT / fname
        df.to_csv(p, index=False)
        paths[key] = p

    # Data-quality scorecard CSV + JSON
    dq_csv = M4_RECON_OUT / "data_quality_scorecard.csv"
    with dq_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["rule_id", "dataset", "rule_name", "severity", "category", "records_evaluated", "records_failed", "status", "description"],
        )
        writer.writeheader()
        for r in dq_summary["rules"]:
            writer.writerow({k: r[k] for k in writer.fieldnames})
    paths["dq_csv"] = dq_csv
    paths["dq_json"] = write_json(M4_RECON_OUT / "data_quality_scorecard.json", dq_summary)
    paths["gate_json"] = write_json(M4_RECON_OUT / "publication_gate_decision.json", gate_decision)
    return paths


def create_isolated_corrected_fixture(target_dir: Path) -> dict[str, Any]:
    """Create a SEPARATE corrected batch fixture for the controlled recovery demo.

    Never modifies Member_1_Storage_Security/incoming/.
    Applies documented controlled adjustments to B1 payments:
      1. Remove duplicate replay of P0/REF0 on T0 (keep first valid arrival).
      2. Exclude orphan payment PX (trip T99999) into resolution ledger.
      3. Settle unpaid trip T2 with adjustment payment P2_ADJ (INR 104.00).
      4. Top-up partial trip T3 from 53.00 to 106.00 (correction of INR +53.00).
      5. Refund excess on overpaid trip T4 from 118.00 to 108.00 (correction of INR -10.00).
    """
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    # Copy unchanged baseline files into isolated recovery directory
    for fname in ("trips.csv", "vehicles.csv", "drivers.csv", "service_incidents.csv", "gps_events.json", "stream_events.json"):
        shutil.copy2(MEMBER1_INCOMING / fname, target_dir / fname)

    # Build corrected payments.csv
    src_pay = MEMBER1_INCOMING / "payments.csv"
    dst_pay = target_dir / "payments.csv"
    actions_applied: list[str] = []
    seen_p0 = False

    with src_pay.open(encoding="utf-8") as fin, dst_pay.open("w", newline="", encoding="utf-8") as fout:
        reader = csv.DictReader(fin)
        writer = csv.DictWriter(fout, fieldnames=reader.fieldnames)
        writer.writeheader()
        for row in reader:
            if row["payment_id"] == "P0" and row["transaction_reference"] == "REF0":
                if seen_p0:
                    actions_applied.append("Removed duplicate replay P0 / REF0 on T0 (INR 100.00)")
                    continue
                seen_p0 = True
            if row["payment_id"] == "PX" and row["trip_id"] == "T99999":
                actions_applied.append("Excluded orphan payment PX / T99999 (INR 250.00) to suspense ledger")
                continue
            if row["payment_id"] == "P3" and row["trip_id"] == "T3":
                orig = Decimal(row["amount"])
                row["amount"] = "106.00"
                actions_applied.append(f"Settled T3 partial payment P3 from INR {orig} to INR 106.00 (+53.00)")
            if row["payment_id"] == "P4" and row["trip_id"] == "T4":
                orig = Decimal(row["amount"])
                row["amount"] = "108.00"
                actions_applied.append(f"Refunded T4 overpayment P4 from INR {orig} to INR 108.00 (-10.00)")
            writer.writerow(row)
        # Add missing settlement for T2 (expected_fare = 104.00)
        writer.writerow(
            {
                "payment_id": "P2_ADJ",
                "trip_id": "T2",
                "payment_time": "2026-12-21T00:25:00Z",
                "amount": "104.00",
                "payment_status": "SUCCESS",
                "payment_method": "UPI",
                "transaction_reference": "REF2_ADJ",
            }
        )
        actions_applied.append("Added controlled settlement payment P2_ADJ for unpaid trip T2 (INR 104.00)")

    return {"fixture_dir": str(target_dir), "adjustments": actions_applied}


def run_corrected_demo(
    config: dict[str, Any],
    run_id: str,
    out_dir: Path | None = None,
) -> dict[str, Any]:
    """Run controlled recovery batch in isolated DuckDB & verify gate flips BLOCKED -> APPROVED."""
    demo_out = out_dir or M4_DEMO_OUT
    demo_out.mkdir(parents=True, exist_ok=True)
    fixture_dir = M4_RUNTIME_DIR / "corrected_batch_b1"
    fixture_info = create_isolated_corrected_fixture(fixture_dir)

    demo_db = M4_RUNTIME_DIR / "citypulse_m4_corrected_demo.duckdb"
    if demo_db.exists():
        demo_db.unlink()

    con = open_warehouse(demo_db)
    try:
        load_raw_layer(con, input_dir=fixture_dir, run_id=f"{run_id}_corr")
        dq_summary = run_data_quality_checks(con, config, run_id=f"{run_id}_corr")
        recon_metrics = build_refined_and_reconcile(con, config, run_id=f"{run_id}_corr")
        decision = evaluate_publication_gate(recon_metrics, dq_summary, config, batch_label="corrected_recovery_demo")
        decision = apply_publication_gate(con, decision)

        # Idempotency check: rerun refined & gate and verify zero revenue drift
        recon_rerun = build_refined_and_reconcile(con, config, run_id=f"{run_id}_corr_rerun2")
        decision_rerun = evaluate_publication_gate(recon_rerun, dq_summary, config, batch_label="corrected_recovery_demo_rerun2")
        decision_rerun = apply_publication_gate(con, decision_rerun)

        idempotent_ok = (
            recon_metrics["deduplicated_valid_payments"] == recon_rerun["deduplicated_valid_payments"]
            and recon_metrics["deduplicated_valid_amount_inr"] == recon_rerun["deduplicated_valid_amount_inr"]
            and recon_metrics["status_counts"] == recon_rerun["status_counts"]
        )

        # Export trusted revenue mart CSV if approved
        trusted_csv_rows = 0
        if decision["trusted_mart_published"]:
            df = con.execute("SELECT * FROM mart.trusted_revenue_daily ORDER BY revenue_date, service_zone;").fetchdf()
            trusted_csv_rows = len(df)
            df.to_csv(demo_out / "trusted_revenue_daily_approved.csv", index=False)

        summary = {
            "demo_mode": "ISOLATED_CONTROLLED_CORRECTION_BATCH",
            "baseline_incoming_modified": False,
            "run_id": f"{run_id}_corr",
            "adjustments_applied": fixture_info["adjustments"],
            "publication_status": decision["publication_status"],
            "trusted_mart_published": decision["trusted_mart_published"],
            "trusted_mart_rows": trusted_csv_rows,
            "reconciliation_status_counts": recon_metrics["status_counts"],
            "certified_revenue_inr": recon_metrics["deduplicated_valid_amount_inr"],
            "expected_fare_inr": recon_metrics["completed_expected_fare_inr"],
            "net_variance_inr": recon_metrics["reconciled_balance_check_inr"],
            "idempotent_rerun_verified": idempotent_ok,
            "rerun_revenue_inr": recon_rerun["deduplicated_valid_amount_inr"],
        }
        write_json(demo_out / "publication_gate_decision.json", decision)
        write_json(demo_out / "corrected_batch_summary.json", summary)
        return summary
    finally:
        con.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CityPulse Day 09 Member 4 Pipeline Orchestrator")
    parser.add_argument(
        "--stage",
        choices=["all", "reconcile", "gate", "analytics", "governance", "monitoring", "corrected_demo"],
        default="all",
        help="Pipeline stage to execute (default: all)",
    )
    parser.add_argument("--query", default=None, help="Optional query prefix for --stage analytics (e.g. 07)")
    parser.add_argument("--db-path", default=str(DEFAULT_DUCKDB_PATH), help="Path to local DuckDB warehouse file")
    args = parser.parse_args(argv)

    ensure_output_dirs()
    config = load_quality_config()
    run_id = datetime.now(timezone.utc).strftime("M4_%Y%m%dT%H%M%SZ")
    t_start = time.perf_counter()

    con = open_warehouse(Path(args.db_path))
    try:
        load_summary = load_raw_layer(con, input_dir=MEMBER1_INCOMING, run_id=run_id)
        dq_summary = run_data_quality_checks(con, config, run_id=run_id)
        recon_metrics = build_refined_and_reconcile(con, config, run_id=run_id)
        gate_decision = evaluate_publication_gate(recon_metrics, dq_summary, config, batch_label="baseline_b1")
        gate_decision = apply_publication_gate(con, gate_decision)

        if args.stage in ("all", "reconcile", "gate"):
            export_reconciliation_outputs(con, dq_summary, gate_decision)

        if args.stage == "reconcile":
            print(f"[RECONCILE] Run {run_id} | Raw payments: {recon_metrics['raw_payment_arrivals']} | Valid unique: {recon_metrics['deduplicated_valid_payments']}")
            print(f"[RECONCILE] Status breakdown: {recon_metrics['status_counts']}")
            print(f"[RECONCILE] Expected fare (completed): INR {recon_metrics['completed_expected_fare_inr']:,.2f}")
            print(f"[RECONCILE] Valid collected revenue:   INR {recon_metrics['deduplicated_valid_amount_inr']:,.2f}")
            print(f"[RECONCILE] Duplicate excluded:        INR {recon_metrics['duplicate_amount_inr']:,.2f} ({recon_metrics['duplicate_payments_quarantined']} rows)")
            print(f"[RECONCILE] Orphan excluded:           INR {recon_metrics['orphan_amount_inr']:,.2f} ({recon_metrics['orphan_payments_quarantined']} rows)")
            print(f"[RECONCILE] Outputs written to: {M4_RECON_OUT}")
            return 0

        if args.stage == "gate":
            print(f"[QUALITY GATE] Status: {gate_decision['publication_status']} | Trusted mart published: {gate_decision['trusted_mart_published']}")
            print(f"[QUALITY GATE] Reason: {gate_decision['reason']}")
            for fc in gate_decision["failed_gate_checks"]:
                print(f"  - FAIL {fc['rule_ref']} ({fc['check_name']}): observed={fc['observed']}, threshold={fc['threshold']} | {fc['required_action']}")
            print(f"[QUALITY GATE] Controlled correction required: {gate_decision['controlled_correction_required']}")
            print(f"[QUALITY GATE] Guidance: {gate_decision['remediation_guidance']}")
            return 0

        analytics_summary = None
        if args.stage in ("all", "analytics", "monitoring"):
            analytics_summary = run_analytics_queries(con, out_dir=M4_ANALYTICS_OUT, only_query_id=args.query)
            if not args.query:
                write_json(M4_ANALYTICS_OUT / "analytics_validation_summary.json", analytics_summary)

        if args.stage == "analytics":
            print(f"[ANALYTICS] Engine: {analytics_summary['execution_engine']} (BigQuery deployed: {analytics_summary['bigquery_deployed']})")
            for q in analytics_summary["queries"]:
                v = q["validation"]
                print(f"  [{q['query_id']}] {q['name']:<40} rows={q['row_count']:<5} {q['execution_ms']:>6.2f}ms  validation={'PASS' if v['passed'] else 'FAIL'}")
            print(f"[ANALYTICS] All validations passed: {analytics_summary['all_validations_passed']} | Outputs: {M4_ANALYTICS_OUT}")
            return 0

        if args.stage in ("all", "governance"):
            matrix_rows, sim_res = run_iam_simulation()
            write_iam_matrix_csv(matrix_rows)
            write_json(M4_GOVERNANCE_OUT / "iam_simulation_results.json", sim_res)
            pii_res = verify_pii_masking(con)
            write_json(M4_GOVERNANCE_OUT / "pii_masking_verification.json", pii_res)
            sec_res = run_secret_scan()
            write_json(M4_GOVERNANCE_OUT / "secret_scan_report.json", sec_res)
            cost_res = run_cost_optimisation_benchmark(con, config)
            write_json(M4_GOVERNANCE_OUT / "cost_optimisation_comparison.json", cost_res)
            if args.stage == "governance":
                print(f"[GOVERNANCE] IAM scenarios passed: {sim_res['passed_scenarios']}/{sim_res['total_scenarios']} (Member 1 preserved: {sim_res['member1_allowlist_preserved']})")
                print(f"[GOVERNANCE] PII masking view: {pii_res['authorized_view']} | rider_id excluded: {pii_res['rider_id_excluded']}")
                print(f"[GOVERNANCE] Secret scan: {sec_res['status']} ({sec_res['finding_count']} findings across {sec_res['files_scanned']} files)")
                r_cost = cost_res["reconciliation_table_local_parquet"]
                print(f"[COST BENCHMARK] Recon unpart={r_cost['unpartitioned_bytes']:,}B -> 1-day part={r_cost['single_day_partition_bytes']:,}B ({r_cost['local_disk_bytes_reduction_pct']}% reduction, local Parquet)")
                return 0

        if args.stage == "corrected_demo":
            demo_summary = run_corrected_demo(config, run_id)
            print(f"[RECOVERY DEMO] Status: {demo_summary['publication_status']} | Trusted mart published: {demo_summary['trusted_mart_published']}")
            print(f"[RECOVERY DEMO] Adjustments applied ({len(demo_summary['adjustments_applied'])}):")
            for a in demo_summary["adjustments_applied"]:
                print(f"  * {a}")
            print(f"[RECOVERY DEMO] Certified revenue: INR {demo_summary['certified_revenue_inr']:,.2f} | Expected: INR {demo_summary['expected_fare_inr']:,.2f} | Variance: INR {demo_summary['net_variance_inr']:.2f}")
            print(f"[RECOVERY DEMO] Idempotent rerun verified: {demo_summary['idempotent_rerun_verified']}")
            return 0

        m3_summary = inspect_member3_outputs()
        write_json(M4_MONITORING_OUT / "member3_compatibility_check.json", m3_summary)

        demo_summary = None
        if args.stage == "all":
            demo_summary = run_corrected_demo(config, run_id)

        total_dur = time.perf_counter() - t_start
        rows, payload = build_operational_scorecard(
            run_id=run_id,
            load_summary=load_summary,
            dq_summary=dq_summary,
            recon_metrics=recon_metrics,
            gate_decision=gate_decision,
            analytics_summary=analytics_summary,
            m3_summary=m3_summary,
            total_duration_seconds=total_dur,
            config=config,
            batch_label="baseline_b1",
        )
        write_monitoring_outputs(rows, payload, out_dir=M4_MONITORING_OUT, append_audit=True)
        print(format_terminal_scorecard(rows, payload))
        if demo_summary:
            print(
                f"\n[CONTROLLED RECOVERY DEMO] Baseline gate: {gate_decision['publication_status']} -> "
                f"Corrected batch gate: {demo_summary['publication_status']} | "
                f"Certified Revenue: INR {demo_summary['certified_revenue_inr']:,.2f} | "
                f"Idempotent rerun: {demo_summary['idempotent_rerun_verified']}"
            )
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    raise SystemExit(main())
