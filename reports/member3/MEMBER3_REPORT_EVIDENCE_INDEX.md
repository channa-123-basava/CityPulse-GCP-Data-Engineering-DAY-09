# Member 3 Report – Evidence Index

This index maps the Day 09 report claims to evidence present in the workspace.

## Raw Data and Validation

| Claim | Evidence |
|---|---|
| Raw count and quality metrics | `results/raw_validation/raw_data_quality_report.csv` |
| Raw validation summary | `results/raw_validation/raw_validation_summary.txt` |
| Raw table validation logic | `scripts/validate_raw_data.py` |
| Detailed SQL validation | `CityPulse_Synthetic/SQL/02_validate_raw_data.sql` |
| Investigative SQL | `sql/03_investigate_data_quality_issues.sql` |

## Refined Warehouse

| Claim | Evidence |
|---|---|
| Refined table definitions | `sql/04_create_refined_tables.sql` |
| Refined load and quarantine logic | `sql/05_load_refined_data.sql` |
| Refined counts | `results/refined_validation/refined_table_counts.csv` |
| Rejected GPS records | `results/refined_validation/gps_rejected_records.csv` |
| Duplicate-valid GPS records | `results/refined_validation/gps_duplicate_records.csv` |
| Orphan payments | `results/refined_validation/orphan_payments.csv` |

## Lifecycle and Reconciliation

| Claim | Evidence |
|---|---|
| Lifecycle/reconciliation/mart SQL | `sql/06_build_member3_warehouse.sql` |
| Lifecycle output | `results/trip_lifecycle/trip_lifecycle.csv` |
| Lifecycle summary | `results/trip_lifecycle/lifecycle_validation.txt` |
| Reconciliation output | `results/payment_reconciliation/payment_reconciliation.csv` |
| Reconciliation summary | `results/payment_reconciliation/reconciliation_summary.txt` |

## Analytics

| Claim | Evidence |
|---|---|
| Mart SQL | `sql/06_build_member3_warehouse.sql` |
| Mart export summary | `results/analytics/analytics_summary.txt` |
| Individual CSV outputs | `results/analytics/*.csv` |

## Failure and Recovery

| Claim | Evidence |
|---|---|
| Test implementation | `scripts/member3_failure_tests.py` |
| Eight test outcomes | `results/failure_tests/failure_test_results.csv` |
| Test summary | `results/failure_tests/failure_test_summary.txt` |
| Timestamped execution log | `results/execution_logs/member3_failure_tests_20261230_151055.log` |

## Repeatability and Raw Preservation

| Claim | Evidence |
|---|---|
| Pipeline rerun counts | `results/execution_logs/member3_final_audit_evidence_20261230_150924.json` |
| Raw checksum before/after | `results/execution_logs/member3_final_audit_evidence_20261230_150924.json` |
| SQL execution | `results/execution_logs/sql_05_load_refined_data_20261230_150200.log` |
| Mart/lifecycle execution | `results/execution_logs/sql_06_build_member3_warehouse_20261230_150213.log` |

## Security and Git

| Claim | Evidence |
|---|---|
| Environment credential template | `.env.example` |
| Sensitive-file exclusions | `.gitignore` |
| Environment-based import configuration | `scripts/import_citypulse.py` |
| Environment-based validation configuration | `scripts/validate_raw_data.py` |
| Git and credential audit | `results/member3_final_audit_report.md` |

## Documentation

| Document | Path |
|---|---|
| Member 3 README | `docs/MEMBER3_README.md` |
| Architecture | `docs/MEMBER3_ARCHITECTURE.md` |
| Technical notes | `docs/MEMBER3_TECHNICAL_NOTES.md` |
| Previous individual report | `docs/MEMBER3_INDIVIDUAL_CONTRIBUTION_REPORT.md` |
| Final audit report | `results/member3_final_audit_report.md` |

## Missing Evidence

No screenshots were found in the workspace. Figure and screenshot placeholders are included in
the Markdown report. No GCP deployment evidence exists because GCP services were not deployed.
