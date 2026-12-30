# Monitoring & Integrated Operational Scorecard Report

> **Deployment Disclosure:** Cloud Logging and Cloud Monitoring are **not deployed** in this workspace. Member 4 provides a reproducible local equivalent outputting a formatted terminal scorecard, `operational_scorecard.csv`, `operational_scorecard.json`, and an append-only structured log `pipeline_runs_audit.jsonl`.

## 1. Cross-Member Telemetry Integration

| Team Member | Artifact Read (Read-Only) | Verification Signal |
|---|---|---|
| **Member 1** | `Member_1_Storage_Security/reports/20261230T045419389909Z/*.json` | Batch ID `20261230T045419389909Z` linked; `iam.json` preserved |
| **Member 2** | `Member_2_Streaming/reports/windows_execution/handoff_manifest.json` + `baseline/{verification,beam_validation}.json` | Stream SHA-256 matches (`True`), `192,497` accepted unique events, Beam comparison **`PASS`** (`3,025` windows) |
| **Member 3** | `results/refined_validation/refined_table_counts.csv` + `results/payment_reconciliation/payment_reconciliation.csv` + `results/failure_tests/failure_test_results.csv` | `8/8` recorded failure tests; dataset strictly **not merged** (`datasets_combined = false`) |
| **Member 4** | DuckDB warehouse, DQ engine, reconciliation, gate, analytics | 20 DQ rules, 11/11 SQL queries, baseline gate `BLOCKED`, isolated recovery `APPROVED` |

## 2. Live Baseline B1 Scorecard Output (22 KPIs)

Captured from run `M4_20261230T114722Z` (**13.417 seconds** end-to-end):

| Category | Metric | Value | Status | Source |
|---|---|---|---|---|
| Volume | `source_records_received_total` | 294,004 rows | INFO | Member4/B1_raw |
| Volume | `batch_refined_records_accepted` | 101,496 rows | INFO | Member4/refined |
| Volume | `member2_stream_accepted_unique` | 192,497 events | PASS | Member2/manifest |
| Quality | `records_rejected_or_quarantined_total` | 8 rows | WARN | Member4/quarantine |
| Quality | `duplicate_records_detected` | 4 rows | WARN | Member4/DQ |
| Quality | `duplicate_payments` | 1 row | FAIL | Member4/MissionE |
| Quality | `orphan_payments` | 1 row | FAIL | Member4/MissionE |
| Freshness | `late_arriving_stream_events_gt_10m` | 51 events | PASS | Member4+Member2 |
| Freshness | `late_arrival_rate_pct` | 0.0265% | PASS | Member4/SLA |
| Reconciliation | `critical_reconciliation_failures` | 5 issues | FAIL | Member4/MissionE |
| Reconciliation | `payment_match_rate_pct` | 99.9867% | PASS | Member4/MissionE |
| Reconciliation | `revenue_reconciliation_status` | `IMBALANCED` | FAIL | Member4/MissionE |
| Reconciliation | `expected_fare_completed_inr` | ₹5,575,500.00 | INFO | Member4/MissionE |
| Reconciliation | `collected_valid_revenue_inr` | ₹5,575,353.00 | INFO | Member4/MissionE |
| Governance | `trusted_mart_publication_status` | **`BLOCKED`** | BLOCKED | Member4/Gate |
| Pipeline | `pipeline_run_status` | `COMPLETED_WITH_GATE_BLOCK` | PASS | Member4/orchestrator |
| Pipeline | `processing_duration_seconds` | 13.417 sec | PASS | Member4/orchestrator |
| Integration | `member1_latest_batch_id` | `20261230T045419389909Z` | PASS | Member1/reports |
| Integration | `member2_stream_sha256_match` | `True` | PASS | Member2/manifest |
| Integration | `member2_beam_validation` | `PASS` | PASS | Member2/Beam |
| Integration | `member3_failure_tests_recorded` | `8/8 tests` | PASS | Member3/results |
| Analytics | `analytics_queries_passed` | `11/11 queries` | PASS | Member4/MissionF |

> Note: `records_rejected_or_quarantined_total = 8` counts unique physical bad/dup/orphan rows (`G0`, `G1`, `G2`, `G8` batch GPS, `G8`+`EP0` stream dupes, `P0` payment dup, `PX` orphan), while `rejected_records_audit.csv` contains **9 audit rows** because `P0` violates **both** `DUPLICATE_PAYMENT_ID` and `DUPLICATE_TRANSACTION_REF`.

## 3. Target GCP Monitoring & Alerting Mapping

| Local Output | Target GCP Service | Alerting Policy Threshold |
|---|---|---|
| `pipeline_runs_audit.jsonl` | Cloud Logging (structured JSON sink) | Alert on `severity >= WARNING` (gate `BLOCKED`) |
| `operational_scorecard.csv` / `.json` | Cloud Monitoring custom metrics | `critical_reconciliation_failures > 0` → Page Finance/Data Eng |
| `late_arrival_rate_pct` | Cloud Monitoring time-series | `> 1.0%` over 15 min → Dataflow lag alert |
| `processing_duration_seconds` | Cloud Run / Workflow SLA | `> 60s` batch duration → SLA warning |
| `mart.trusted_revenue_daily` | Looker Studio Ops Dashboard | Display `approved_by_run_id` & `approved_at_utc` watermark |

Output files: [operational_scorecard.csv](../../member4_analytics_quality/outputs/monitoring/operational_scorecard.csv), [operational_scorecard.json](../../member4_analytics_quality/outputs/monitoring/operational_scorecard.json), [pipeline_runs_audit.jsonl](../../member4_analytics_quality/outputs/monitoring/pipeline_runs_audit.jsonl), and [member3_compatibility_check.json](../../member4_analytics_quality/outputs/monitoring/member3_compatibility_check.json).
