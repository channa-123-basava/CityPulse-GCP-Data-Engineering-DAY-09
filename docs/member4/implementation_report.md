# Member 4 Implementation Report — Missions E, F, G & Monitoring

## 1. Problem Statement

Urban mobility platforms ingest overlapping batch and streaming feeds across trips, GPS telemetry, payments, fleets, drivers, and service incidents. Without deterministic reconciliation, deduplication, fail-closed quality gates, PII-masked analytical marts, least-privilege IAM, and cost-aware warehouse design, platforms risk double-counting revenue, leaking sensitive identifiers, publishing broken financial reports, and incurring runaway query bills.

## 2. Assigned Responsibilities

1. **Mission E — Payment Reconciliation & Data Quality:** Reconcile expected trip fares against payment events, enforce duplicate & idempotency handling, execute critical/warning DQ rules with quarantine traceability, and gate publication of `mart.trusted_revenue_daily`.
2. **Mission F — BigQuery Analytics:** Deliver 11 business-critical analytical SQL queries (both production BigQuery Standard SQL and executable DuckDB equivalents) validated against refined control totals.
3. **Mission G — Governance, IAM & Cost Optimisation:** Design least-privilege IAM across 4 roles (extending Member 1's `iam.json`), document Secret Manager & PII masking, scan for hardcoded secrets, and benchmark partitioning/clustering pruning against full scans.
4. **Monitoring & Team Integration:** Integrate read-only telemetry from Members 1, 2, and 3 without modifying their modules or mixing incompatible dataset generations.

## 3. Repository Audit & Integration Map

Before implementation, all branches, commits, datasets, contracts, and scripts were audited:

| Area | Existing Team Implementation | Member 4 Action | Integration Strategy |
|---|---|---|---|
| Shared Baseline B1 | `Member_1_Storage_Security/incoming/` (7 files, 294,004 rows, UTC, `expected_fare` present) | Primary input source for Missions E, F, G | Read-only consumption + SHA-256 verification |
| Member 1 Governance | `Member_1_Storage_Security/iam.json` (3 roles), `contracts/*.json`, `reports/<batch>/*.json` | Extend with `governance` role & RBAC checks | Extended in `config/iam_policy_m4.json` (M1 untouched) |
| Member 2 Streaming | `Member_2_Streaming/reports/windows_execution/` (`handoff_manifest.json`, `verification.json`, Beam PASS) | Cross-check stream SHA-256, late arrivals (51), and `5,575,603.00 INR` stream payment metric | Read-only telemetry import in `monitoring.py` |
| Member 3 Warehouse | `sql/04..06*.sql`, `scripts/`, `results/` (local MySQL, 800 veh / 1,200 drv / 22,318 pay) | Verify recorded outputs & failure tests (8/8) | Read-only bridge (`member3_bridge.py`); never merges datasets |

> **Important discovery during audit:** Member 3's `Data/` directory omits `trips.csv`, `vehicles.csv`, and `trip_events.csv` and represents a different synthetic generation (Nov 2026, 800 vehicles, 1,200 drivers, 22,318 payments) than Shared Baseline B1 (Dec 2026, 1,000 vehicles, 1,000 drivers, 22,501 payments). Member 4 intentionally executes on the complete B1 baseline and inspects Member 3's `results/` strictly separately.

## 4. Tools & Technologies

- **Runtime:** Python 3.12.10, DuckDB 2.0.1 (`SET TimeZone = 'UTC'`), pandas 3.1.2, pyarrow 27.0.0, pytest 9.2.0
- **Warehouse SQL Dialects:** BigQuery Standard SQL (`sql/bigquery/00..13*.sql`) + DuckDB SQL (`sql/local_duckdb/01..11*.sql`)
- **Diagrams:** Editable Mermaid (`.mmd`), vector SVG, monochrome PNG rendered via headless Edge & normalized to pure grayscale (`L`)
- **Version Control:** Git branch `day09/siddiq` (fast-forwarded from `origin/main` `0728137`, adding Member 4 commits cleanly)

## 5. Module Inventory (`member4_analytics_quality/`)

| Module | Responsibility |
|---|---|
| `config/quality_config.json` | DQ rules metadata, tolerances, publication gate thresholds, SLAs, partition/cluster specs, pricing assumptions, retention policy |
| `config/iam_policy_m4.json` | Least-privilege 4-role IAM allowlist extending Member 1 `iam.json`, PII classifications, Secret Manager design |
| `src/paths_and_config.py` | Anchor paths, SHA-256 hashing, env-var pseudonymisation salt helper, masking utilities |
| `src/ingestion_loader.py` | Read-only loader for all 7 B1 files into DuckDB `raw.*` + `audit.source_manifest` |
| `src/data_quality.py` | 20 critical & warning DQ rules + `quarantine.rejected_records` retaining original payloads |
| `src/reconciliation.py` | Typed `refined.*`, stream-vs-batch isolation, lifecycle reconstruction (`T1` protected), payment dedup & reconciliation |
| `src/quality_gate.py` | Configurable fail-closed Trusted Revenue Publication Gate (`BLOCKED` vs `APPROVED`) |
| `src/analytics_engine.py` | Executes all 11 DuckDB analytical SQL queries, validates against refined totals, exports CSVs & views |
| `src/governance_cost.py` | 17-scenario IAM RBAC simulation, masked view builder, secret scanner, Hive Parquet pruning benchmark |
| `src/member3_bridge.py` | Read-only compatibility inspector for Member 3 `results/` |
| `src/monitoring.py` | 22-KPI scorecard integrating M1/M2/M3/M4, CSV/JSON/JSONL audit & terminal formatter |
| `src/run_pipeline.py` | Stage-aware CLI orchestrator (`all`, `reconcile`, `gate`, `analytics`, `governance`, `corrected_demo`, `monitoring`) |

## 6. Key Engineering Outcomes

- **294,004 / 294,004** B1 raw rows ingested with SHA-256 checksums and zero silent coercion.
- **Mission E:** All 5 B1 payment anomalies isolated (`P0` dup, `PX` orphan, `T2` unpaid, `T3` partial, `T4` overpaid); baseline gate properly **BLOCKED**; isolated controlled recovery batch flipped gate to **APPROVED** (`22,500` paid, **₹5,575,500.00**, ₹0.00 variance, idempotent rerun verified).
- **Mission F:** **11 / 11** analytical SQL queries executed in **0.41s** total and validated exact against refined control totals.
- **Mission G:** **17 / 17** IAM RBAC scenarios passed (Member 1 allowlist preserved); `rider_id` excluded & `driver_id` pseudonymised in authorized views; **0** secret findings across **41** scanned files; **51.83%** reconciliation / **50.76%** stream single-day local Parquet pruning.
- **Monitoring:** **22 KPIs** generated in **14.8s** end-to-end; Member 2 stream SHA-256 matched (`True`) and Beam comparison confirmed (`PASS`).
- **Testing:** **31 / 31** pytest tests passing (unit + integration + E2E).

## 7. Challenges & Resolutions

| Challenge | Root Cause | Resolution |
|---|---|---|
| DuckDB shifted UTC `Z` timestamps to `Asia/Calcutta` (`+05:30`) | Local OS timezone default during automatic timestamp casting | Explicitly execute `SET TimeZone = 'UTC';` inside `open_warehouse()` so every bucket/day is strictly UTC |
| Member 1 `test_manifest` fails 1 of 8 checks on this Windows checkout | `gps_events.json` SHA-256 (`b22fb5ce...`) differs from M1's recorded report (`8edb8fa2...`) due to line-ending normalization during Git commit/checkout (while `stream_events.json` and `trips.csv` match M2's manifest) | Left Member 1 files untouched and recorded the exact failure truthfully in `testing_report.md` |
| Monetary balance failure initially displayed `affected_records: 147` | Gate helper cast `INR 147.00` variance directly to `int(observed)` | Added `affected_records_override` so `GATE-BAL-001` reports `3` imbalanced trips (`T2`, `T3`, `T4`) instead of `147` |
| Two incompatible synthetic datasets in the same repo | `Member_1_Storage_Security/incoming/` (B1) vs partial `Data/` + `results/` (Member 3) | Built primary pipeline on complete B1 baseline and isolated Member 3 inspection inside read-only `member3_bridge.py` |
| Pytest E2E test overwrote committed demo summary | Default `out_dir` pointed directly to `outputs/trusted_revenue_demo/` | Added optional `out_dir` parameter so pytest passes `tmp_path` |

## 8. Limitations & Future Improvements

- Live GCP services (Cloud Storage, Pub/Sub, Dataflow, BigQuery, Secret Manager, Cloud Monitoring, Looker Studio) are **not deployed** in this workspace.
- In production: deploy Terraform modules for `sql/bigquery/00_ddl_partitioned_clustered.sql`, attach Workload Identity service accounts, enable BigQuery dry-run CI checks, store HMAC salt in Secret Manager with 90-day rotation, and configure Cloud Monitoring alerting policies on gate-block events.
- Add automated CI/CD (GitHub Actions) running `pytest`, secret scanning, and SQL lint checks on every PR.
