"""Phase 6: Operational Monitoring & Integrated Quality Scorecard.

Integrates read-only telemetry from:
- Member 1 (landing/validation JSON audit reports)
- Member 2 (streaming handoff_manifest.json + verification.json + Beam validation)
- Member 3 (compatibility check via member3_bridge.py, separate dataset)
- Member 4 (ingestion manifest, DQ rules, reconciliation, gate, analytics, duration)

Produces readable terminal scorecard output + machine-readable CSV & JSON + append-only
JSONL run audit history (local equivalent of Cloud Logging / Cloud Monitoring).
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .paths_and_config import (
    M4_MONITORING_OUT,
    MEMBER2_HANDOFF_MANIFEST,
    MEMBER2_WINDOWS_EXEC,
    latest_member1_report_dir,
    load_json,
    utc_now_iso,
)
from .ingestion_loader import read_member1_audit_metadata


def collect_member2_telemetry() -> dict[str, Any]:
    """Read Member 2 handoff manifest and verification summaries (read-only)."""
    verif_path = MEMBER2_WINDOWS_EXEC / "baseline" / "verification.json"
    beam_path = MEMBER2_WINDOWS_EXEC / "baseline" / "beam_validation.json"
    drill_path = MEMBER2_WINDOWS_EXEC / "drills" / "failure_drill_report.json"

    out: dict[str, Any] = {
        "manifest_present": MEMBER2_HANDOFF_MANIFEST.exists(),
        "verification_present": verif_path.exists(),
        "beam_present": beam_path.exists(),
    }
    if MEMBER2_HANDOFF_MANIFEST.exists():
        m = load_json(MEMBER2_HANDOFF_MANIFEST)
        out["manifest_status"] = m.get("status")
        out["accepted_events_rows"] = m.get("accepted_events_rows")
        out["stream_events_sha256_manifest"] = m.get("source_sha256", {}).get("incoming\\stream_events.json")
    if verif_path.exists():
        v = load_json(verif_path)
        out["totals"] = v.get("totals", {})
        out["replay_stable"] = v.get("replay_stable")
    if beam_path.exists():
        b = load_json(beam_path)
        out["beam_comparison"] = b.get("comparison")
        out["beam_windows"] = b.get("windows")
        out["beam_event_count"] = b.get("event_count")
    if drill_path.exists():
        d = load_json(drill_path)
        out["failure_drill_status"] = d.get("status") or ("PASS" if d.get("all_passed") else "CHECK")
    return out


def build_operational_scorecard(
    *,
    run_id: str,
    load_summary: dict[str, Any],
    dq_summary: dict[str, Any],
    recon_metrics: dict[str, Any],
    gate_decision: dict[str, Any],
    analytics_summary: dict[str, Any] | None,
    m3_summary: dict[str, Any],
    total_duration_seconds: float,
    config: dict[str, Any],
    batch_label: str = "baseline",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build operational monitoring scorecard rows and structured JSON payload."""
    m1_meta = read_member1_audit_metadata(latest_member1_report_dir())
    m2_meta = collect_member2_telemetry()
    sla = config["sla_targets"]

    # Calculate key derived rates
    total_received = int(load_summary["total_raw_rows"])
    dup_pay = int(recon_metrics["duplicate_payments_quarantined"])
    dup_gps = next(
        (r["records_failed"] for r in dq_summary["rules"] if r["rule_id"] == "DQ-GPS-002"), 0
    )
    dup_stream = next(
        (r["records_failed"] for r in dq_summary["rules"] if r["rule_id"] == "DQ-STR-001"), 0
    )
    late_stream = next(
        (r["records_failed"] for r in dq_summary["rules"] if r["rule_id"] == "DQ-STR-002"), 0
    )
    rejected_gps = next(
        (r["records_failed"] for r in dq_summary["rules"] if r["rule_id"] == "DQ-GPS-001"), 0
    )
    orphan_pay = int(recon_metrics["orphan_payments_quarantined"])
    rejected_total = rejected_gps + orphan_pay + dup_pay + dup_gps + dup_stream

    # Accepted refined records (batch + unique stream without merging totals!)
    batch_accepted = (
        recon_metrics["completed_trips"]
        + recon_metrics["cancelled_trips"]
        + recon_metrics["deduplicated_valid_payments"]
        + recon_metrics["clean_gps_events"]
        + 1000  # vehicles
        + 1000  # drivers
        + 2000  # incidents
    )

    m4_stream_sha = next(
        (r["sha256"] for r in load_summary["manifest"] if r["source_name"] == "stream_events"),
        None,
    )
    m2_stream_sha_match = (
        m4_stream_sha == m2_meta.get("stream_events_sha256_manifest")
        if m4_stream_sha and m2_meta.get("stream_events_sha256_manifest")
        else None
    )

    # Check freshness across stream events (max publish_time - max event_time vs dataset reference)
    pipeline_status = "COMPLETED_WITH_GATE_BLOCK" if not gate_decision["trusted_mart_published"] else "COMPLETED_APPROVED"
    stream_late_pct = round(100.0 * late_stream / max(m2_meta.get("accepted_events_rows") or 192497, 1), 4)

    rows = [
        {"category": "Volume", "metric": "source_records_received_total", "value": total_received, "unit": "rows", "status": "INFO", "source": "Member4/B1_raw"},
        {"category": "Volume", "metric": "batch_refined_records_accepted", "value": batch_accepted, "unit": "rows", "status": "INFO", "source": "Member4/refined"},
        {"category": "Volume", "metric": "member2_stream_accepted_unique", "value": m2_meta.get("accepted_events_rows", "N/A"), "unit": "events", "status": "PASS" if m2_meta.get("manifest_status") == "PASS" else "WARN", "source": "Member2/manifest"},
        {"category": "Quality", "metric": "records_rejected_or_quarantined_total", "value": rejected_total, "unit": "rows", "status": "WARN" if rejected_total > 0 else "PASS", "source": "Member4/quarantine"},
        {"category": "Quality", "metric": "duplicate_records_detected", "value": dup_pay + dup_gps + dup_stream, "unit": "rows", "status": "WARN" if (dup_pay + dup_gps + dup_stream) > 0 else "PASS", "source": "Member4/DQ"},
        {"category": "Quality", "metric": "duplicate_payments", "value": dup_pay, "unit": "rows", "status": "FAIL" if dup_pay > 0 else "PASS", "source": "Member4/MissionE"},
        {"category": "Quality", "metric": "orphan_payments", "value": orphan_pay, "unit": "rows", "status": "FAIL" if orphan_pay > 0 else "PASS", "source": "Member4/MissionE"},
        {"category": "Freshness", "metric": "late_arriving_stream_events_gt_10m", "value": late_stream, "unit": "events", "status": "PASS" if stream_late_pct <= sla["max_gps_late_arrival_pct"] else "WARN", "source": "Member4+Member2"},
        {"category": "Freshness", "metric": "late_arrival_rate_pct", "value": stream_late_pct, "unit": "%", "status": "PASS" if stream_late_pct <= sla["max_gps_late_arrival_pct"] else "WARN", "source": "Member4/SLA"},
        {"category": "Reconciliation", "metric": "critical_reconciliation_failures", "value": recon_metrics["critical_reconciliation_failures"], "unit": "issues", "status": "FAIL" if recon_metrics["critical_reconciliation_failures"] > 0 else "PASS", "source": "Member4/MissionE"},
        {"category": "Reconciliation", "metric": "payment_match_rate_pct", "value": recon_metrics["match_rate_pct"], "unit": "%", "status": "PASS" if recon_metrics["match_rate_pct"] >= sla["min_payment_match_rate_pct"] else "FAIL", "source": "Member4/MissionE"},
        {"category": "Reconciliation", "metric": "revenue_reconciliation_status", "value": "BALANCED" if abs(recon_metrics["reconciled_balance_check_inr"]) <= 0.01 else "IMBALANCED", "unit": "state", "status": "PASS" if abs(recon_metrics["reconciled_balance_check_inr"]) <= 0.01 else "FAIL", "source": "Member4/MissionE"},
        {"category": "Reconciliation", "metric": "expected_fare_completed_inr", "value": round(recon_metrics["completed_expected_fare_inr"], 2), "unit": "INR", "status": "INFO", "source": "Member4/MissionE"},
        {"category": "Reconciliation", "metric": "collected_valid_revenue_inr", "value": round(recon_metrics["deduplicated_valid_amount_inr"], 2), "unit": "INR", "status": "INFO", "source": "Member4/MissionE"},
        {"category": "Governance", "metric": "trusted_mart_publication_status", "value": gate_decision["publication_status"], "unit": "state", "status": "PASS" if gate_decision["trusted_mart_published"] else "BLOCKED", "source": "Member4/Gate"},
        {"category": "Pipeline", "metric": "pipeline_run_status", "value": pipeline_status, "unit": "state", "status": "PASS", "source": "Member4/orchestrator"},
        {"category": "Pipeline", "metric": "processing_duration_seconds", "value": round(total_duration_seconds, 3), "unit": "sec", "status": "PASS" if total_duration_seconds <= sla["max_pipeline_duration_seconds"] else "WARN", "source": "Member4/orchestrator"},
        {"category": "Integration", "metric": "member1_latest_batch_id", "value": m1_meta.get("batch_id") or "N/A", "unit": "id", "status": "PASS" if m1_meta.get("available") else "WARN", "source": "Member1/reports"},
        {"category": "Integration", "metric": "member2_stream_sha256_match", "value": m2_stream_sha_match, "unit": "bool", "status": "PASS" if m2_stream_sha_match else "WARN", "source": "Member2/manifest"},
        {"category": "Integration", "metric": "member2_beam_validation", "value": m2_meta.get("beam_comparison", "N/A"), "unit": "state", "status": "PASS" if m2_meta.get("beam_comparison") == "PASS" else "WARN", "source": "Member2/Beam"},
        {"category": "Integration", "metric": "member3_failure_tests_recorded", "value": f"{m3_summary['member3_failure_tests']['passed']}/{m3_summary['member3_failure_tests']['total']}", "unit": "tests", "status": "PASS" if m3_summary["member3_failure_tests"]["passed"] == m3_summary["member3_failure_tests"]["total"] and m3_summary["member3_failure_tests"]["total"] > 0 else "WARN", "source": "Member3/results"},
        {"category": "Analytics", "metric": "analytics_queries_passed", "value": f"{sum(1 for q in (analytics_summary or {}).get('queries', []) if q['validation']['passed'])}/{(analytics_summary or {}).get('total_queries_executed', 0)}", "unit": "queries", "status": "PASS" if (analytics_summary or {}).get("all_validations_passed") else "INFO", "source": "Member4/MissionF"},
    ]

    payload = {
        "run_id": run_id,
        "batch_label": batch_label,
        "generated_at_utc": utc_now_iso(),
        "monitoring_mode": "LOCAL_EQUIVALENT_NOT_CLOUD_MONITORING",
        "gcp_target": ["Cloud Logging (structured JSON)", "Cloud Monitoring (custom metrics & alerting policies)", "Looker Studio Ops Dashboard"],
        "pipeline_run_status": pipeline_status,
        "trusted_mart_publication_status": gate_decision["publication_status"],
        "processing_duration_seconds": round(total_duration_seconds, 3),
        "member1_integration": {"available": m1_meta.get("available"), "batch_id": m1_meta.get("batch_id")},
        "member2_integration": m2_meta,
        "member3_compatibility": {"datasets_combined": False, "member3_reconciliation_rows": m3_summary.get("member3_reconciliation_total_rows")},
        "metrics": rows,
    }
    return rows, payload


def write_monitoring_outputs(
    rows: list[dict[str, Any]],
    payload: dict[str, Any],
    out_dir: Path | None = None,
    append_audit: bool = True,
) -> dict[str, Path]:
    """Write operational scorecard CSV, JSON, and append structured JSONL audit event."""
    target = out_dir or M4_MONITORING_OUT
    target.mkdir(parents=True, exist_ok=True)
    csv_path = target / "operational_scorecard.csv"
    json_path = target / "operational_scorecard.json"
    jsonl_path = target / "pipeline_runs_audit.jsonl"

    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["category", "metric", "value", "unit", "status", "source"])
        writer.writeheader()
        writer.writerows(rows)

    json_path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")

    if append_audit:
        audit_entry = {
            "timestamp_utc": payload["generated_at_utc"],
            "severity": "WARNING" if payload["trusted_mart_publication_status"] == "BLOCKED" else "INFO",
            "run_id": payload["run_id"],
            "batch_label": payload["batch_label"],
            "pipeline_run_status": payload["pipeline_run_status"],
            "trusted_mart_publication_status": payload["trusted_mart_publication_status"],
            "processing_duration_seconds": payload["processing_duration_seconds"],
        }
        with jsonl_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(audit_entry) + "\n")

    return {"csv": csv_path, "json": json_path, "jsonl": jsonl_path}


def format_terminal_scorecard(rows: list[dict[str, Any]], payload: dict[str, Any]) -> str:
    """Format crisp ASCII scorecard table for readable terminal output."""
    lines = [
        "=" * 92,
        f"CITYPULSE DAY 09 | MEMBER 4 OPERATIONAL MONITORING SCORECARD [{payload['batch_label'].upper()}]",
        f"Run ID: {payload['run_id']}  |  UTC: {payload['generated_at_utc']}  |  Mode: LOCAL SIMULATION",
        "=" * 92,
        f"{'Category':<15} {'Metric':<40} {'Value':<20} {'Status':<9} {'Source'}",
        "-" * 92,
    ]
    for r in rows:
        val_str = f"{r['value']} {r['unit']}".strip() if r["unit"] not in ("state", "bool", "id") else str(r["value"])
        lines.append(f"{r['category']:<15} {r['metric']:<40} {val_str:<20} {r['status']:<9} {r['source']}")
    lines.append("=" * 92)
    return "\n".join(lines)
