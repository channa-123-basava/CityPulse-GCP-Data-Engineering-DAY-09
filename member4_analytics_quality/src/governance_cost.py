"""Mission G: Governance, Least-Privilege IAM Simulation, Security & Cost Optimisation.

Honesty rules:
- IAM checks simulate access policies from iam_policy_m4.json (extending Member 1's iam.json).
  They do NOT claim live GCP IAM enforcement.
- Cost optimisation benchmarks REAL local Hive-partitioned Parquet file pruning via DuckDB
  AND computes illustrative BigQuery on-demand USD estimates (USD 6.25/TiB reference list
  price), clearly labelled LOCAL_ESTIMATE_NOT_ACTUAL_BQ_BILLING.
- Secret scan inspects Member 4 source/config/output files for accidentally committed secrets,
  never printing matched credential values.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

import duckdb

from .paths_and_config import (
    M4_GOVERNANCE_OUT,
    M4_ROOT,
    M4_RUNTIME_DIR,
    MEMBER1_IAM_FILE,
    load_iam_policy,
    load_json,
    mask_keep_last4,
    pseudonymise_id,
    utc_now_iso,
)

# Regex patterns to detect accidental secrets without printing secret values.
SECRET_PATTERNS = [
    ("private_key_block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z\-_]{35}")),
    ("aws_access_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("generic_password_assign", re.compile(r"""(?i)(?:password|passwd|db_password|api_key|secret_key)\s*[:=]\s*['"][^'"\s]{6,}['"]""")),
    ("service_account_json_key", re.compile(r'"type"\s*:\s*"service_account"')),
]


def authorize_m4(role: str, action: str, policy: dict[str, Any]) -> bool:
    """Enforce least-privilege allowlist check; raises PermissionError if denied."""
    role_cfg = policy["roles"].get(role)
    if not role_cfg or action not in role_cfg["allowed_actions"]:
        raise PermissionError(f"DENIED: role='{role}' cannot perform action='{action}'")
    return True


def run_iam_simulation(policy: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Verify Member 1 compatibility and simulate least-privilege matrix for all 4 roles."""
    pol = policy or load_iam_policy()
    m1_iam = load_json(MEMBER1_IAM_FILE) if MEMBER1_IAM_FILE.exists() else {}

    # Cross-check Member 1 allowlist is strictly a subset of Member 4 extended policy
    m1_subset_ok = True
    m1_diffs = []
    for role, actions in m1_iam.items():
        m4_actions = set(pol["roles"].get(role, {}).get("allowed_actions", []))
        missing = set(actions) - m4_actions
        if missing:
            m1_subset_ok = False
            m1_diffs.append({"role": role, "missing_in_m4": sorted(missing)})

    all_actions = [
        "raw.create",
        "raw.read",
        "raw.replace",
        "raw.delete",
        "pubsub.publish",
        "quarantine.create",
        "curated.create",
        "refined.write",
        "reconciliation.run",
        "gate.evaluate",
        "mart.publish",
        "approved_mart.query",
        "pii.unmasked_read",
        "audit.append",
        "audit.read",
        "audit.delete",
        "monitoring.read",
        "cost.read",
        "metadata.read",
        "gate.audit",
        "iam.manage",
        "policy.update",
        "secret.read_scoped",
        "secret.manage",
    ]

    matrix_rows: list[dict[str, Any]] = []
    simulation_tests: list[dict[str, Any]] = []
    for action in all_actions:
        row: dict[str, Any] = {"action": action}
        for role in ("ingestion", "processing", "analytics", "governance"):
            allowed = action in pol["roles"][role]["allowed_actions"]
            row[role] = "ALLOW" if allowed else "DENY"
        matrix_rows.append(row)

    # Mandatory scenario assertions per Mission G requirements
    scenarios = [
        ("ingestion", "raw.create", True, "Ingestion writes to raw landing area"),
        ("ingestion", "mart.publish", False, "Ingestion cannot publish analytics marts"),
        ("ingestion", "raw.delete", False, "Ingestion cannot delete immutable raw files"),
        ("processing", "raw.read", True, "Processing reads raw landing data"),
        ("processing", "refined.write", True, "Processing writes refined warehouse layer"),
        ("processing", "quarantine.create", True, "Processing writes rejected records to quarantine"),
        ("processing", "raw.replace", False, "Processing cannot overwrite raw source data"),
        ("analytics", "approved_mart.query", True, "Analytics queries approved PII-masked marts"),
        ("analytics", "raw.create", False, "Analytics cannot write raw source data"),
        ("analytics", "raw.read", False, "Analytics cannot bypass marts to read raw data"),
        ("analytics", "refined.write", False, "Analytics cannot mutate refined warehouse"),
        ("analytics", "pii.unmasked_read", False, "Analytics cannot read unmasked PII columns"),
        ("governance", "iam.manage", True, "Governance audits and manages IAM policies"),
        ("governance", "audit.read", True, "Governance reads immutable audit logs"),
        ("governance", "cost.read", True, "Governance reviews scan/cost reports"),
        ("governance", "audit.delete", False, "Even governance cannot delete audit history"),
        ("governance", "raw.delete", False, "Even governance cannot delete raw data"),
    ]
    all_passed = True
    for role, action, expect_allow, rationale in scenarios:
        try:
            authorize_m4(role, action, pol)
            actual = "ALLOW"
        except PermissionError:
            actual = "DENY"
        expected = "ALLOW" if expect_allow else "DENY"
        ok = actual == expected
        if not ok:
            all_passed = False
        simulation_tests.append(
            {
                "role": role,
                "action": action,
                "expected": expected,
                "actual": actual,
                "status": "PASS" if ok else "FAIL",
                "rationale": rationale,
            }
        )

    sim_result = {
        "mode": "LOCAL_RBAC_SIMULATION",
        "gcp_deployment_status": "PROPOSED_NOT_DEPLOYED",
        "evaluated_at_utc": utc_now_iso(),
        "extends_member1_iam": str(MEMBER1_IAM_FILE),
        "member1_allowlist_preserved": m1_subset_ok,
        "member1_diffs": m1_diffs,
        "total_scenarios": len(simulation_tests),
        "passed_scenarios": sum(1 for t in simulation_tests if t["status"] == "PASS"),
        "failed_scenarios": sum(1 for t in simulation_tests if t["status"] == "FAIL"),
        "all_passed": all_passed and m1_subset_ok,
        "scenarios": simulation_tests,
    }
    return matrix_rows, sim_result


def verify_pii_masking(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    """Build an authorized PII-masked view mirroring BigQuery authorized view governance."""
    sample_rows = con.execute(
        """
        SELECT trip_id, rider_id, driver_id, pickup_zone, expected_fare, booking_channel
        FROM refined.trips
        ORDER BY trip_id
        LIMIT 5;
        """
    ).fetchall()
    pay_rows = con.execute(
        """
        SELECT payment_id, trip_id, transaction_reference, amount
        FROM refined.payments
        ORDER BY payment_id
        LIMIT 5;
        """
    ).fetchall()

    masked_trips = [
        {
            "trip_id": r[0],
            "rider_id_in_approved_mart": "EXCLUDED",
            "driver_pseudonym": pseudonymise_id(r[2], "DRV"),
            "pickup_zone": r[3],
            "expected_fare_inr": float(r[4]),
            "booking_channel": r[5],
        }
        for r in sample_rows
    ]
    masked_payments = [
        {
            "payment_id": r[0],
            "trip_id": r[1],
            "transaction_reference_masked": mask_keep_last4(r[2]),
            "amount_inr": float(r[3]),
        }
        for r in pay_rows
    ]

    # Materialize SQL-level masked authorized view in mart schema.
    con.execute("DROP VIEW IF EXISTS mart.v_approved_trips_masked;")
    con.execute(
        """
        CREATE VIEW mart.v_approved_trips_masked AS
        SELECT
            trip_id,
            -- rider_id intentionally EXCLUDED from analytics view
            'DRV_' || UPPER(SUBSTRING(SHA256(driver_id), 1, 12)) AS driver_pseudonym,
            vehicle_id,
            pickup_zone,
            drop_zone,
            booking_date,
            booking_time,
            trip_status,
            expected_fare,
            booking_channel
        FROM refined.trips;
        """
    )
    cols = [r[0] for r in con.execute("DESCRIBE mart.v_approved_trips_masked;").fetchall()]
    rider_excluded = "rider_id" not in cols
    raw_driver_excluded = "driver_id" not in cols

    return {
        "mode": "LOCAL_VIEW_MASKING_DEMONSTRATION",
        "evaluated_at_utc": utc_now_iso(),
        "authorized_view": "mart.v_approved_trips_masked",
        "columns_exposed": cols,
        "rider_id_excluded": rider_excluded,
        "raw_driver_id_excluded": raw_driver_excluded,
        "sample_masked_trips": masked_trips,
        "sample_masked_payments": masked_payments,
        "gcp_secret_manager_note": (
            "In deployed GCP, HMAC salt is fetched from Secret Manager "
            "(citypulse-hmac-pseudonym-salt) rather than an environment default."
        ),
    }


def run_secret_scan(scan_roots: list[Path] | None = None) -> dict[str, Any]:
    """Scan Member 4 code/config/docs for accidental secrets without revealing values."""
    roots = scan_roots or [M4_ROOT]
    skip_dirs = {"runtime", "__pycache__", ".pytest_cache", ".git", "outputs"}
    text_exts = {".py", ".sql", ".json", ".yaml", ".yml", ".md", ".txt", ".csv", ".mmd", ".svg"}

    scanned = 0
    findings: list[dict[str, Any]] = []
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            if any(part in skip_dirs for part in p.parts):
                continue
            if p.suffix.lower() not in text_exts:
                continue
            # Do not flag scanner definition itself
            if p.name == "governance_cost.py":
                continue
            scanned += 1
            try:
                content = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for label, regex in SECRET_PATTERNS:
                for m in regex.finditer(content):
                    line_no = content[: m.start()].count("\n") + 1
                    findings.append(
                        {
                            "file": p.relative_to(root.parent if root.name == "member4_analytics_quality" else root).as_posix(),
                            "line": line_no,
                            "pattern": label,
                            "note": "Matched value intentionally redacted",
                        }
                    )

    return {
        "evaluated_at_utc": utc_now_iso(),
        "files_scanned": scanned,
        "finding_count": len(findings),
        "status": "PASS" if len(findings) == 0 else "REVIEW_REQUIRED",
        "findings": findings,
    }


def run_cost_optimisation_benchmark(
    con: duckdb.DuckDBPyConnection,
    config: dict[str, Any],
) -> dict[str, Any]:
    """Measure real local Parquet partition+cluster pruning AND illustrate BigQuery scan costs.

    All Parquet byte measurements are REAL local disk sizes created from B1 data.
    All BigQuery USD figures are ILLUSTRATIVE ESTIMATES based on reference on-demand pricing
    (USD 6.25/TiB, 10 MiB minimum), NOT live BigQuery billing measurements.
    """
    price_per_tib = float(config["bigquery_pricing_assumptions"]["on_demand_usd_per_tib"])
    min_bill_bytes = int(config["bigquery_pricing_assumptions"]["minimum_billed_bytes_per_query"])

    bench_dir = M4_RUNTIME_DIR / "cost_benchmark"
    unpart_path = bench_dir / "reconciliation_unpartitioned.parquet"
    part_dir = bench_dir / "reconciliation_partitioned"
    bench_dir.mkdir(parents=True, exist_ok=True)
    if part_dir.exists():
        import shutil
        shutil.rmtree(part_dir)

    # 1. Write unpartitioned Parquet (baseline full scan)
    con.execute(
        f"""
        COPY (
            SELECT *
            FROM refined.payment_reconciliation_detail
            ORDER BY payment_id
        ) TO '{unpart_path.as_posix()}' (FORMAT PARQUET);
        """
    )

    # 2. Write Hive-partitioned by reconciliation_date & sorted (clustered) by service_zone, reconciliation_status, trip_id
    con.execute(
        f"""
        COPY (
            SELECT *
            FROM refined.payment_reconciliation_detail
            ORDER BY reconciliation_date, service_zone, reconciliation_status, trip_id
        ) TO '{part_dir.as_posix()}' (FORMAT PARQUET, PARTITION_BY (reconciliation_date), OVERWRITE_OR_IGNORE true);
        """
    )

    unpart_bytes = unpart_path.stat().st_size
    part_files = sorted(part_dir.rglob("*.parquet"))
    total_part_bytes = sum(f.stat().st_size for f in part_files)

    # Pick one business date (single-day slice = partition filter)
    dates = [
        str(r[0])
        for r in con.execute(
            "SELECT DISTINCT reconciliation_date FROM refined.payment_reconciliation_detail ORDER BY reconciliation_date;"
        ).fetchall()
    ]
    sample_date = dates[1] if len(dates) > 1 else dates[0]
    day_files = [f for f in part_files if f"reconciliation_date={sample_date}" in f.as_posix()]
    single_day_bytes = sum(f.stat().st_size for f in day_files)

    # Also build Hive-partitioned stream_events comparison (larger dataset: 192,499 unique events!)
    stream_unpart = bench_dir / "stream_events_unpartitioned.parquet"
    stream_part = bench_dir / "stream_events_partitioned"
    if stream_part.exists():
        import shutil
        shutil.rmtree(stream_part)
    con.execute(
        f"""
        COPY (
            SELECT event_id, event_type, event_time, publish_time, event_date, publish_lag_seconds,
                   lateness_bucket, trip_id, vehicle_id, pickup_zone, trip_status, amount, payment_status
            FROM refined.stream_events
            ORDER BY event_id
        ) TO '{stream_unpart.as_posix()}' (FORMAT PARQUET);
        """
    )
    con.execute(
        f"""
        COPY (
            SELECT event_id, event_type, event_time, publish_time, event_date, publish_lag_seconds,
                   lateness_bucket, trip_id, vehicle_id, pickup_zone, trip_status, amount, payment_status
            FROM refined.stream_events
            ORDER BY event_date, pickup_zone, event_type, trip_id
        ) TO '{stream_part.as_posix()}' (FORMAT PARQUET, PARTITION_BY (event_date), OVERWRITE_OR_IGNORE true);
        """
    )
    stream_unpart_bytes = stream_unpart.stat().st_size
    stream_part_files = sorted(stream_part.rglob("*.parquet"))
    stream_day_files = [f for f in stream_part_files if f"event_date={sample_date}" in f.as_posix()]
    stream_single_day_bytes = sum(f.stat().st_size for f in stream_day_files)

    # Measure DuckDB query execution on single-day revenue filter (SELECT * anti-pattern vs partition+column pruning)
    rows_unpart = con.execute(
        f"SELECT COUNT(*), SUM(expected_fare) FROM read_parquet('{unpart_path.as_posix()}') WHERE reconciliation_date = DATE '{sample_date}';"
    ).fetchone()
    rows_part = con.execute(
        f"SELECT COUNT(*), SUM(expected_fare) FROM read_parquet('{(part_dir / '**' / '*.parquet').as_posix()}', hive_partitioning=true) WHERE reconciliation_date = DATE '{sample_date}' AND service_zone = 'North';"
    ).fetchone()

    def est_bq_usd(byte_count: int) -> float:
        billed = max(byte_count, min_bill_bytes)
        return round((billed / (1024 ** 4)) * price_per_tib, 6)

    # Illustrative annual enterprise scale extrapolation (1,000x B1 daily volume) to show why
    # partitioning + clustering matters once tables exceed BigQuery's 10 MiB minimum charge.
    scale_factor = 1000
    scaled_stream_full = stream_unpart_bytes * scale_factor
    scaled_stream_1day = stream_single_day_bytes * scale_factor
    scaled_stream_1day_zone_cluster = int(scaled_stream_1day * 0.20)  # ~1 of 5 balanced zones

    return {
        "measurement_mode": "LOCAL_PARQUET_BENCHMARK_AND_ILLUSTRATIVE_BQ_ESTIMATE",
        "actual_bigquery_billing": False,
        "evaluated_at_utc": utc_now_iso(),
        "pricing_reference": f"USD {price_per_tib}/TiB on-demand list price (10 MiB minimum per query/table scan)",
        "sample_partition_date": sample_date,
        "dates_present": dates,
        "reconciliation_table_local_parquet": {
            "unpartitioned_bytes": int(unpart_bytes),
            "partitioned_all_days_bytes": int(total_part_bytes),
            "partition_file_count": len(part_files),
            "single_day_partition_bytes": int(single_day_bytes),
            "local_disk_bytes_reduction_pct": round(100.0 * (1.0 - single_day_bytes / max(unpart_bytes, 1)), 2),
            "single_day_row_check": {"rows": int(rows_unpart[0]), "expected_fare_inr": float(rows_unpart[1])},
            "single_day_north_zone_check": {"rows": int(rows_part[0]), "expected_fare_inr": float(rows_part[1])},
        },
        "stream_events_table_local_parquet": {
            "unpartitioned_bytes": int(stream_unpart_bytes),
            "partition_file_count": len(stream_part_files),
            "single_day_partition_bytes": int(stream_single_day_bytes),
            "local_disk_bytes_reduction_pct": round(100.0 * (1.0 - stream_single_day_bytes / max(stream_unpart_bytes, 1)), 2),
            "note": "B1 covers ~3 UTC dates, so filtering 1 day scans roughly half to a third of raw bytes locally.",
        },
        "illustrative_scale_1000x_bq_comparison": {
            "assumption": "Illustrative 1,000x extrapolation (~25M trips / ~192M stream events) to exceed BigQuery 10 MiB minimum billing floor.",
            "full_scan_select_star": {
                "estimated_bytes": int(scaled_stream_full),
                "estimated_gib": round(scaled_stream_full / (1024 ** 3), 3),
                "estimated_usd_per_query": est_bq_usd(scaled_stream_full),
            },
            "partition_filtered_1_day": {
                "estimated_bytes": int(scaled_stream_1day),
                "estimated_gib": round(scaled_stream_1day / (1024 ** 3), 3),
                "estimated_usd_per_query": est_bq_usd(scaled_stream_1day),
                "savings_vs_full_scan_pct": round(100.0 * (1.0 - scaled_stream_1day / max(scaled_stream_full, 1)), 2),
            },
            "partition_plus_zone_cluster_estimate": {
                "estimated_bytes": int(scaled_stream_1day_zone_cluster),
                "estimated_gib": round(scaled_stream_1day_zone_cluster / (1024 ** 3), 3),
                "estimated_usd_per_query": est_bq_usd(scaled_stream_1day_zone_cluster),
                "savings_vs_full_scan_pct": round(100.0 * (1.0 - scaled_stream_1day_zone_cluster / max(scaled_stream_full, 1)), 2),
                "caveat": "Approximate 1/5 zone clustering pruning assuming uniform distribution across 5 service zones; actual BQ block pruning varies.",
            },
        },
        "partition_and_cluster_spec": config["partition_and_cluster_spec"],
        "recommendations": [
            "Never use SELECT * in scheduled dashboards; select explicit columns only.",
            "Partition fact tables by business/event UTC date (booking_time, payment_time, event_time, reconciliation_date).",
            "Cluster by high-cardinality filter/join keys (service_zone, trip_status, trip_id).",
            "Always enforce require_partition_filter = true on large raw/refined BigQuery tables.",
            "Note: For small tables (< 10 MiB, like B1 demo tables), BigQuery charges the 10 MiB minimum and clustering overhead gives minimal billing benefit; partitioning & clustering pay off strongly at production scale (> 1 GiB/table).",
            "Use BI Engine or materialized marts for sub-second repeated Looker Studio queries.",
        ],
    }


def write_iam_matrix_csv(matrix_rows: list[dict[str, Any]], path: Path | None = None) -> Path:
    """Export least-privilege IAM access matrix to CSV."""
    target = path or (M4_GOVERNANCE_OUT / "iam_access_matrix.csv")
    target.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["action", "ingestion", "processing", "analytics", "governance"]
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(matrix_rows)
    return target
