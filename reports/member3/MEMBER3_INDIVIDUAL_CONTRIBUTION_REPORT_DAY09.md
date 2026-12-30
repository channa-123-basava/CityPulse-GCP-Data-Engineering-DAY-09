# CityPulse – Real-Time Mobility Intelligence & BigQuery Analytics Platform

## Individual Contribution Report – Day 09

**Member:** Member 3  
**Name:** Yedoti Premchand  
**College ID:** 23BTRCT074  
**HCL ID:** HCLTFP2260962  
**Department:** Computer Science and Engineering (CSE)  
**Role:** BigQuery Warehouse, SQL Transformations & Trip Lifecycle Engineer  
**Technology used locally:** Python, SQL, MySQL, MySQL Workbench, VS Code, PowerShell, Git  
**Project date:** 30 December 2026

---

> **Implementation scope:** This report documents the locally implemented Member 3 contribution.
> MySQL databases named `citypulse_raw`, `citypulse_refined`, and `citypulse_mart` were used as
> local equivalents to demonstrate warehouse, transformation, lifecycle, reconciliation, mart,
> quality, recovery, and reporting logic. BigQuery, Cloud Storage, Pub/Sub, Dataflow, Cloud
> Scheduler, Workflows, IAM, Secret Manager, and Cloud Monitoring were **not deployed**.

[Insert screenshot: CityPulse project folder structure]

## Table of Contents

1. Project Introduction
2. Project Objectives
3. Importance of Real-Time Mobility Data Integration
4. Member 3 Responsibility
5. Assigned Role and Responsibility Matrix
6. Project Architecture and Workflow
7. Input Dataset Exploration
8. Local Database Design
9. Raw Data Import and Loading
10. Raw Data Validation
11. Refined Transformation and Data Quality
12. GPS Deduplication and Invalid-Record Quarantine
13. Payment Orphan Identification and Quarantine
14. Trip Lifecycle Reconstruction
15. Payment Reconciliation
16. Analytics Mart Implementation
17. Failure and Recovery Testing
18. Repeatability, Idempotency and Raw-Data Preservation
19. Results and Evidence Folder Structure
20. Security Remediation and Environment Configuration
21. Git Initialization and Staging Verification
22. Challenges and Resolutions
23. Technologies and Tools
24. Learning Outcomes
25. Current Limitations and Future Improvements
26. Actual GCP Target Architecture — NOT DEPLOYED
27. Conclusion
28. Appendices

## 1. Project Introduction

CityPulse is a mobility intelligence platform designed to integrate trip, GPS, driver, vehicle,
payment, incident, and trip-event data into a warehouse-oriented analytical environment. The
intended target is a real-time Google Cloud architecture, while this contribution was implemented
locally using MySQL to provide a demonstrable and testable warehouse equivalent.

The local implementation separates source, refined, and analytical layers:

- `citypulse_raw`: imported source records.
- `citypulse_refined`: cleaned, deduplicated, quarantined, lifecycle, and reconciliation outputs.
- `citypulse_mart`: analytical tables for reporting and decision support.

This separation preserves source data, makes transformations repeatable, isolates rejected records,
and enables downstream analytics without changing raw source tables.

## 2. Project Objectives

Member 3's objectives were to:

1. Validate imported raw datasets and identify quality issues.
2. Create repeatable refined warehouse tables.
3. Separate valid, invalid, duplicate, and orphan records.
4. Preserve raw data while rebuilding derived data.
5. Reconstruct trip lifecycles from event sequences.
6. Reconcile payments to trips and estimated fares.
7. Create useful analytical marts.
8. Execute failure/recovery tests.
9. Produce persistent CSV, text, and timestamped log evidence.
10. Replace hardcoded database credentials with environment variables.
11. Initialize Git and verify the intended project assets and sensitive-file exclusions.

## 3. Importance of Real-Time Mobility Data Integration

Mobility platforms produce events at different rates and arrival times. A trip can generate booking,
assignment, arrival, start, completion or cancellation events, while GPS devices produce location
telemetry and payment systems produce independent payment outcomes.

Integration is important because:

- Raw operational events are not directly suitable for management reporting.
- Duplicate replays can inflate trip, GPS, and payment metrics.
- Invalid coordinates can distort maps and location analytics.
- Orphan payments can indicate missing or corrupted trip references.
- Out-of-order events can produce incorrect lifecycle durations.
- Late arrivals require deterministic rebuild/reprocessing behavior.
- Reconciled payments support revenue and exception reporting.
- Analytics marts must be derived from stable, validated refined records.

## 4. Member 3 Responsibility

My responsibility was the Member 3 warehouse and SQL engineering contribution. This includes raw
validation, refined loading, cleaning, deduplication, quarantine, lifecycle reconstruction,
payment reconciliation, analytics marts, failure testing, repeatability, evidence generation,
documentation, secure database configuration, and Git setup.

I did not implement or deploy GCP services. The GCP architecture described later is a future
target mapping of the local MySQL design.

## 5. Assigned Role and Responsibility Matrix

| Responsibility | Implementation | Evidence |
|---|---|---|
| Raw validation | Python and SQL checks for counts, duplicates, malformed coordinates, orphan records | `scripts/validate_raw_data.py`, `results/raw_validation/raw_data_quality_report.csv` |
| Refined table creation | Ten refined tables in `citypulse_refined` | `sql/04_create_refined_tables.sql`, `sql/05_load_refined_data.sql` |
| Cleaning and quarantine | Invalid GPS, duplicate valid GPS, orphan payments | `sql/05_load_refined_data.sql` |
| Trip lifecycle | Event deduplication, sequence ordering, timestamps, status and transition checks | `sql/06_build_member3_warehouse.sql`, `trip_lifecycle.csv` |
| Payment reconciliation | Status, fare, orphan, duplicate reference, multiple-payment and unpaid-trip classification | `sql/06_build_member3_warehouse.sql`, `payment_reconciliation.csv` |
| Analytics | Twelve analytical tables in `citypulse_mart` | `sql/06_build_member3_warehouse.sql`, `results/analytics/` |
| Failure/recovery | Eight synthetic tests and rerun checks | `scripts/member3_failure_tests.py`, `failure_test_results.csv` |
| Reporting | CSV/text outputs and timestamped logs | `scripts/member3_reporting.py`, `results/` |
| Security and Git | Environment variables, `.env.example`, `.gitignore`, Git initialization/staging | `.env.example`, `.gitignore`, final audit report |

## 6. Project Architecture and Workflow

### 6.1 Local Implemented Architecture

```text
CSV datasets
    |
    v
citypulse_raw
    |
    +--> Raw validation
    |
    v
sql/05_load_refined_data.sql
    |
    +--> Clean master/fact records
    +--> gps_events_rejected
    +--> gps_events_duplicate
    +--> payments_orphaned
    |
    v
citypulse_refined
    |
    +--> trip_lifecycle
    +--> payment_reconciliation
    |
    v
sql/06_build_member3_warehouse.sql
    |
    v
citypulse_mart
    |
    v
CSV/text reports and timestamped logs
```

### 6.2 Execution Workflow

1. Import CSV files into `citypulse_raw`.
2. Validate raw counts and quality conditions.
3. Create refined tables.
4. Clear derived refined records.
5. Load source tables and create quarantine outputs.
6. Build lifecycle and reconciliation outputs.
7. Build twelve analytical tables.
8. Export reports.
9. Run failure/recovery tests.
10. Re-run the pipeline and compare counts.

[Insert figure: local raw-to-refined-to-mart data flow]

## 7. Input Dataset Exploration

Seven CSV datasets were imported and inspected.

| Dataset | Raw table | Confirmed rows | Primary role |
|---|---|---:|---|
| `trips.csv` | `trips` | 25,000 | Trip master and booking lifecycle metadata |
| `gps_events.csv` | `gps_events` | 74,908 | Vehicle location and GPS telemetry |
| `payments.csv` | `payments` | 22,318 | Payment outcomes and transaction references |
| `drivers.csv` | `drivers` | 1,200 | Driver dimension |
| `vehicles.csv` | `vehicles` | 800 | Vehicle dimension |
| `service_incidents.csv` | `service_incidents` | 934 | Incident and resolution records |
| `trip_events.csv` | `trip_events` | 119,156 | Trip lifecycle event stream |
| **Total** | | **244,316** | |

The JSON inputs were inspected:

- `gps_events.json` contains the same GPS event payload shape as the CSV.
- `stream_events.json` contains trip-status events and publish-time metadata not present in the
  imported `trip_events.csv`.

The JSON files were not integrated as additional source loads. The CSV remained the authoritative
imported raw source to avoid duplicate ingestion and to preserve a single source of truth in the
local pipeline.

## 8. Local Database Design

### 8.1 `citypulse_raw`

This database contains the imported source tables and is not modified by the refined pipeline.

### 8.2 `citypulse_refined`

The ten refined tables are:

| Table | Purpose |
|---|---|
| `trips` | Loaded trip records |
| `vehicles` | Loaded vehicle records |
| `drivers` | Loaded driver records |
| `payments` | Valid payments linked to trips |
| `gps_events` | Valid, deduplicated GPS events |
| `gps_events_rejected` | Invalid-coordinate GPS quarantine |
| `gps_events_duplicate` | Later valid copies of duplicate event IDs |
| `payments_orphaned` | Payments whose trip reference does not exist |
| `service_incidents` | Loaded incident records |
| `trip_events` | Loaded lifecycle events |

The lifecycle and reconciliation build adds:

- `trip_lifecycle`
- `payment_reconciliation`

### 8.3 `citypulse_mart`

The mart database contains twelve analytical tables described in Section 16.

[Insert screenshot: MySQL Workbench databases citypulse_raw, citypulse_refined and citypulse_mart]

## 9. Raw Data Import and Loading

The existing import process loads each CSV into a corresponding raw table and skips a table if it
already contains records, preventing accidental duplicate imports.

Primary script:

- `scripts/import_citypulse.py`

The final local test showed all seven raw tables already contained their expected counts. The
script processed all datasets and reported a total of 244,316 records.

## 10. Raw Data Validation

### 10.1 Method

Validation covered:

- Table record counts.
- Duplicate GPS event IDs.
- Invalid GPS coordinates.
- Negative GPS speed.
- Orphan payments.
- Orphan GPS records.
- Orphan trip events.
- Negative payment amounts.

### 10.2 Confirmed Results

| Validation | Result |
|---|---:|
| Raw trips | 25,000 |
| Raw GPS events | 74,908 |
| Raw payments | 22,318 |
| Raw drivers | 1,200 |
| Raw vehicles | 800 |
| Raw incidents | 934 |
| Raw trip events | 119,156 |
| Duplicate GPS event IDs | 2 IDs |
| Excess duplicate GPS rows | 3 |
| Invalid GPS coordinates | 111 |
| Negative GPS speed | 0 |
| Orphan payments | 100 |
| Orphan GPS records | 0 |
| Orphan trip events | 0 |
| Negative payment amounts | 0 |

Relevant evidence:

- `scripts/validate_raw_data.py`
- `CityPulse_Synthetic/SQL/02_validate_raw_data.sql`
- `sql/03_investigate_data_quality_issues.sql`
- `results/raw_validation/raw_data_quality_report.csv`
- `results/raw_validation/raw_validation_summary.txt`

## 11. Refined Transformation and Data Quality

The refined loading process is implemented in:

- `sql/05_load_refined_data.sql`

The process:

1. Deletes derived rows from refined tables.
2. Loads trips, vehicles, drivers, incidents, and trip events.
3. Quarantines invalid GPS coordinates.
4. Quarantines later copies of duplicate valid GPS event IDs.
5. Loads one valid record per event ID.
6. Quarantines payments without matching trips.
7. Loads valid payments.
8. Produces refined table counts.

The reset operations only target derived refined tables. Raw source tables are not deleted or
modified.

## 12. GPS Deduplication and Invalid-Record Quarantine

Raw GPS contained 74,908 records. The refined result is:

- 74,794 clean GPS events.
- 111 invalid-coordinate records quarantined.
- 3 duplicate valid rows quarantined.

The arithmetic distinction is:

```text
74,908 raw
= 74,794 clean
+ 111 invalid
+ 3 duplicate valid copies
```

There were 2 duplicated event IDs, not 2 duplicate-row records. `GPS000004_03` occurred three
times and `GPS000035_04` occurred twice. The clean table retained one row per event ID and the
quarantine table preserved the later copies.

The invalid-coordinate rule was:

- Latitude and longitude must not be null.
- Latitude must be between -90 and 90.
- Longitude must be between -180 and 180.

The SQL uses `ROW_NUMBER()` partitioned by `event_id`, ordered by `event_time`, to retain the
first valid occurrence and quarantine later copies.

Evidence:

- `sql/05_load_refined_data.sql`
- `results/refined_validation/gps_rejected_records.csv`
- `results/refined_validation/gps_duplicate_records.csv`
- `results/refined_validation/refined_table_counts.csv`

[Insert screenshot: MySQL Workbench refined GPS counts]

## 13. Payment Orphan Identification and Quarantine

Of 22,318 raw payments, 100 did not reference an existing trip. They were preserved in
`payments_orphaned`. The remaining 22,218 payments were loaded into `payments`.

The orphan rule is implemented with `NOT EXISTS` against `citypulse_raw.trips`. Valid payments are
loaded with `EXISTS`, ensuring only trip-linked records enter the refined payment table.

Evidence:

- `sql/05_load_refined_data.sql`
- `results/refined_validation/orphan_payments.csv`
- `results/refined_validation/refined_table_counts.csv`

## 14. Trip Lifecycle Reconstruction

### 14.1 Observed Event Types

The actual event types in `trip_events` were:

- `BOOKED`
- `DRIVER_ASSIGNED`
- `ARRIVED`
- `STARTED`
- `COMPLETED`
- `CANCELLED`

### 14.2 Method

`sql/06_build_member3_warehouse.sql` creates `citypulse_refined.trip_lifecycle` using:

- `event_id` deduplication with `ROW_NUMBER()`.
- `source_sequence` and event time ordering.
- `LAG(event_time)` for transition checks.
- `MAX(CASE ...)` timestamp extraction.
- `TIMESTAMPDIFF(SECOND, ...)` for duration.
- Status-based required-event checks.

Completed trips require `BOOKED`, `DRIVER_ASSIGNED`, `ARRIVED`, `STARTED`, and `COMPLETED`.
Cancelled trips require `BOOKED` and `CANCELLED`; assignment and arrival are optional because
observed cancelled sequences included 2 to 4 events.

Invalid transitions are identified when a later event in source-sequence order has an earlier
timestamp than the previous event.

### 14.3 Results

| Lifecycle result | Count |
|---|---:|
| Lifecycle rows | 25,000 |
| Completed | 22,081 |
| Cancelled | 2,453 |
| Incomplete | 0 |
| Invalid transition | 466 |

The lifecycle status count does not imply every trip event sequence has no quality concern:
466 rows were classified as `INVALID_TRANSITION`, while completed/cancelled status matches the
trip-status totals for completed and cancelled rows.

Evidence:

- `sql/06_build_member3_warehouse.sql`
- `results/trip_lifecycle/trip_lifecycle.csv`
- `results/trip_lifecycle/lifecycle_validation.txt`

## 15. Payment Reconciliation

### 15.1 Rules Implemented

The reconciliation table combines valid and orphan payments and classifies them as:

- `ORPHAN_PAYMENT`
- `SUCCESS_FARE_MATCH`
- `SUCCESS_FARE_MISMATCH`
- `FAILED_PAYMENT`
- `PARTIAL_PAYMENT`
- `POTENTIAL_DUPLICATE_TRANSACTION`
- `MULTIPLE_PAYMENTS_FOR_TRIP`
- `UNPAID_COMPLETED_TRIP`
- `UNKNOWN_PAYMENT_STATUS`

The fare rule uses `ABS(payment_amount - estimated_fare) <= 0.01`.

### 15.2 Results

| Reconciliation category | Count |
|---|---:|
| Reconciliation rows | 22,318 |
| Orphan payments | 100 |
| Successful fare matches | 19,985 |
| Successful fare mismatches | 0 |
| Failed payments | 895 |
| Partial payments | 1,064 |
| Potential duplicate transaction references | 274 |
| Unpaid completed trips | 0 |

The result data shows successful payments in this dataset matched estimated fares under the
implemented tolerance. The fare comparison is a dataset reconciliation rule rather than a claim
that estimated fare must always equal actual payment in every possible business context.

Evidence:

- `sql/06_build_member3_warehouse.sql`
- `results/payment_reconciliation/payment_reconciliation.csv`
- `results/payment_reconciliation/reconciliation_summary.txt`

## 16. Analytics Mart Implementation

All twelve actual marts created by `sql/06_build_member3_warehouse.sql` are listed below.

| Mart table | Purpose | Exported rows |
|---|---|---:|
| `daily_trip_volume` | Daily trip, completed, and cancelled volumes | 60 |
| `trips_by_pickup_zone` | Trip volume and outcomes by pickup zone | 8 |
| `trips_by_drop_zone` | Trip volume and outcomes by drop zone | 8 |
| `revenue_by_date` | Payment counts and amount totals by date | 61 |
| `revenue_by_payment_status` | Payment count and amount statistics by status | 3 |
| `driver_performance` | Trip, outcome and estimated-fare metrics by driver | 1,200 |
| `vehicle_utilization` | Trip count, GPS event count and average GPS speed by vehicle | 800 |
| `completion_cancellation_rates` | Overall completion and cancellation rates | 1 |
| `average_trip_duration` | Completed-trip duration statistics | 1 |
| `gps_event_quality` | Clean, rejected and duplicate-valid GPS category counts | 3 |
| `demand_by_time_window` | Demand grouped into 00-05, 06-11, 12-17, and 18-23 | 4 |
| `incident_analysis` | Incident counts and affected trips by type, severity and resolution | 48 |

Evidence:

- `sql/06_build_member3_warehouse.sql`
- `results/analytics/*.csv`
- `results/analytics/analytics_summary.txt`

[Insert screenshot: MySQL Workbench citypulse_mart tables]

## 17. Failure and Recovery Testing

The actual eight tests are implemented in `scripts/member3_failure_tests.py` and saved in
`results/failure_tests/failure_test_results.csv`.

| Test | Objective | Actual outcome | Status |
|---|---|---|---|
| Duplicate event replay | Keep one event per event ID | 2 unique event rows | PASS |
| Out-of-order trip events | Reconstruct in source-sequence order | Sequence `1,4,5` | PASS |
| Late GPS event | Retain late event with prior events | 2 events retained | PASS |
| Poison or malformed record | Quarantine invalid coordinate | 1 invalid record rejected | PASS |
| Partial warehouse load | Detect missing refined tables | All required tables present | PASS |
| Payment mismatch | Flag fare/payment mismatch | `Mismatch=True` | PASS |
| Repeated pipeline execution | Confirm rerun is idempotent | Counts unchanged | PASS |
| Recovery without duplicate records | Rebuild clean GPS and verify no duplicate event IDs | 74,794 clean rows, 0 duplicate groups | PASS |

The tests are synthetic or local checks. They do not simulate an actual GCP Pub/Sub/Dataflow
deployment.

Evidence:

- `scripts/member3_failure_tests.py`
- `results/failure_tests/failure_test_results.csv`
- `results/failure_tests/failure_test_summary.txt`
- `results/execution_logs/member3_failure_tests_20261230_151055.log`

[Insert screenshot: failure test results CSV]

## 18. Repeatability, Idempotency and Raw-Data Preservation

The refined and warehouse pipelines were rerun. Counts before and after repeated execution were:

| Table | Before rerun | After rerun |
|---|---:|---:|
| Trips | 25,000 | 25,000 |
| Clean GPS | 74,794 | 74,794 |
| Payments | 22,218 | 22,218 |
| Trip events | 119,156 | 119,156 |

Raw-table `CHECKSUM TABLE` values were identical before and after the pipeline rerun for all seven
raw tables. This provides evidence that the pipeline did not modify raw source data.

## 19. Results and Evidence Folder Structure

```text
results/
├── raw_validation/
├── refined_validation/
├── trip_lifecycle/
├── payment_reconciliation/
├── analytics/
├── failure_tests/
├── execution_logs/
└── member3_final_audit_report.md
```

Key evidence files:

- `results/refined_validation/refined_table_counts.csv`
- `results/refined_validation/gps_rejected_records.csv`
- `results/refined_validation/gps_duplicate_records.csv`
- `results/refined_validation/orphan_payments.csv`
- `results/trip_lifecycle/trip_lifecycle.csv`
- `results/trip_lifecycle/lifecycle_validation.txt`
- `results/payment_reconciliation/payment_reconciliation.csv`
- `results/payment_reconciliation/reconciliation_summary.txt`
- `results/analytics/analytics_summary.txt`
- `results/failure_tests/failure_test_results.csv`
- `results/failure_tests/failure_test_summary.txt`
- `results/member3_final_audit_report.md`

Timestamped SQL, reporting, failure-test, and audit evidence files are stored in
`results/execution_logs/`.

[Insert screenshot: results folder structure]

## 20. Security Remediation and Environment Configuration

The pre-existing hardcoded database password was removed from:

- `scripts/import_citypulse.py`
- `scripts/validate_raw_data.py`

Database credentials are now read from:

- `CITYPULSE_DB_HOST`
- `CITYPULSE_DB_PORT`
- `CITYPULSE_DB_USER`
- `CITYPULSE_DB_PASSWORD`
- `CITYPULSE_DB_DATABASE`

Local configuration is documented through:

- `.env.example`

Sensitive/local files are excluded through:

- `.gitignore`

Both Python scripts were executed successfully against MySQL using `CITYPULSE_DB_PASSWORD`
supplied by the process environment.

No real credential was found in the staged-file credential scan. The report does not claim that
the repository was committed or pushed.

## 21. Git Initialization and Staging Verification

Git was initialized in the project root. The staged index contained 77 added files and no deleted
files at the time of the audit.

The staged set included:

- SQL files.
- Python scripts.
- Documentation.
- Results and evidence.
- `.env.example`.
- `.gitignore`.

The ignored set includes:

- `.env`
- `.env.*` except `.env.example`
- Python virtual environments
- `__pycache__`
- secret/key/certificate-style files

No Git commit or push is claimed.

## 22. Challenges and Resolutions

| Challenge | Resolution |
|---|---|
| SQL runner split statements on every semicolon | Implemented comment-, quote-, and delimiter-aware parsing |
| Query results remained uncommitted in MySQL | Consumed result sets and committed each statement |
| Duplicate GPS records could inflate analytics | Retained one event ID and quarantined later copies |
| Invalid coordinates could enter clean GPS | Applied range/null validation to quarantine |
| Orphan payments lacked matching trips | Preserved in orphan table and excluded from valid payments |
| Out-of-order lifecycle events | Ordered by source sequence and checked timestamps |
| Late arrivals and replay risk | Rebuilt derived tables and deduplicated event IDs |
| Hardcoded passwords | Switched to environment variables and `.env.example` |
| Git workspace absent | Initialized Git and reviewed staged set |

## 23. Technologies and Tools

- Python 3.14
- pandas
- mysql-connector-python
- MySQL Server
- MySQL Workbench
- SQL
- VS Code
- PowerShell
- Git
- Markdown
- Local CSV and JSON inputs

## 24. Learning Outcomes

This contribution provided practical experience in:

- Designing raw/refined/mart database layers.
- Creating repeatable SQL loads.
- Handling malformed and duplicate records without deleting source data.
- Applying window functions for deduplication and ordering.
- Reconstructing event lifecycles.
- Designing reconciliation classifications.
- Building analytical marts.
- Running failure and recovery tests.
- Preserving evidence as CSV, text, JSON and timestamped logs.
- Securing database configuration.
- Reviewing Git staging and sensitive-file exclusions.

## 25. Current Limitations and Future Improvements

Current limitations:

- The implementation is local MySQL, not deployed BigQuery.
- JSON stream inputs were inspected but not integrated.
- The local pipeline is batch-oriented rather than continuously streaming.
- Lifecycle late-arrival handling is rebuild-based, not publish-time based.
- GCP IAM, Secret Manager, monitoring and alerting are not deployed.
- No screenshot evidence is included in the repository.
- The initial Git repository has no commit history; it was initialized and staged only.

Future improvements:

- Add BigQuery raw/refined/mart datasets.
- Implement scheduled MERGE/upsert logic.
- Integrate Cloud Storage ingestion.
- Use Pub/Sub and Dataflow for streaming.
- Add Cloud Scheduler or Workflows orchestration.
- Store credentials in Secret Manager.
- Add IAM least-privilege roles.
- Add Cloud Monitoring and Alerting.
- Integrate publish-time and late-event handling.
- Add automated CI quality gates.

## 26. Actual GCP Target Architecture — NOT DEPLOYED

The intended GCP architecture is:

```text
Mobility sources
    |
    v
Cloud Storage / Pub/Sub
    |
    v
Dataflow
    |
    +--> BigQuery raw
    +--> BigQuery refined
    +--> BigQuery mart
    |
    v
Looker / reporting / analytics consumers
```

Supporting components would include:

- Cloud Scheduler or Workflows for orchestration.
- IAM for least privilege.
- Secret Manager for credentials.
- Cloud Monitoring and Alerting for operational visibility.
- Cloud Storage for durable raw/evidence artifacts.

**Status:** No GCP service listed above has been deployed or integration-tested by this contribution.

## 27. Conclusion

The Member 3 contribution implemented a complete local warehouse workflow: raw validation,
refined loading, GPS cleaning/deduplication, orphan payment quarantine, lifecycle reconstruction,
payment reconciliation, twelve analytics marts, failure/recovery testing, repeatability checks,
report generation, credential remediation, Git initialization, and evidence documentation.

The final local evidence confirms 244,316 raw rows, 74,794 clean GPS events, 111 rejected GPS
records, 3 duplicate valid GPS rows quarantined, 22,218 valid payments, 100 orphan payments,
25,000 lifecycle rows, 22,318 reconciliation rows, twelve marts, and eight passing failure/recovery
tests. Raw source checksums remained unchanged.

The implementation is correctly described as a local MySQL warehouse equivalent. GCP deployment
remains future work and is not claimed.

## 28. Appendices

### Appendix A: Project Folder Structure

```text
CityPulse_Synthetic/
├── Data/
└── SQL/
scripts/
sql/
docs/
reports/member3/
results/
├── raw_validation/
├── refined_validation/
├── trip_lifecycle/
├── payment_reconciliation/
├── analytics/
├── failure_tests/
└── execution_logs/
.env.example
.gitignore
```

### Appendix B: Database Table Counts

| Database/table | Rows |
|---|---:|
| `citypulse_raw.trips` | 25,000 |
| `citypulse_raw.gps_events` | 74,908 |
| `citypulse_raw.payments` | 22,318 |
| `citypulse_raw.drivers` | 1,200 |
| `citypulse_raw.vehicles` | 800 |
| `citypulse_raw.service_incidents` | 934 |
| `citypulse_raw.trip_events` | 119,156 |
| `citypulse_refined.trips` | 25,000 |
| `citypulse_refined.vehicles` | 800 |
| `citypulse_refined.drivers` | 1,200 |
| `citypulse_refined.payments` | 22,218 |
| `citypulse_refined.gps_events` | 74,794 |
| `citypulse_refined.gps_events_rejected` | 111 |
| `citypulse_refined.gps_events_duplicate` | 3 |
| `citypulse_refined.payments_orphaned` | 100 |
| `citypulse_refined.service_incidents` | 934 |
| `citypulse_refined.trip_events` | 119,156 |
| `citypulse_refined.trip_lifecycle` | 25,000 |
| `citypulse_refined.payment_reconciliation` | 22,318 |

### Appendix C: Mart List

1. `daily_trip_volume`
2. `trips_by_pickup_zone`
3. `trips_by_drop_zone`
4. `revenue_by_date`
5. `revenue_by_payment_status`
6. `driver_performance`
7. `vehicle_utilization`
8. `completion_cancellation_rates`
9. `average_trip_duration`
10. `gps_event_quality`
11. `demand_by_time_window`
12. `incident_analysis`

### Appendix D: Failure-Test Summary

All eight tests are in `results/failure_tests/failure_test_results.csv` and all passed:

1. Duplicate event replay — PASS.
2. Out-of-order trip events — PASS.
3. Late GPS event — PASS.
4. Poison or malformed record — PASS.
5. Partial warehouse load — PASS.
6. Payment mismatch — PASS.
7. Repeated pipeline execution — PASS.
8. Recovery without duplicate records — PASS.

### Appendix E: SQL and Python Scripts

| File | Purpose |
|---|---|
| `sql/04_create_refined_tables.sql` | Create refined tables |
| `sql/05_load_refined_data.sql` | Clean, quarantine, deduplicate and load refined data |
| `sql/06_build_member3_warehouse.sql` | Build lifecycle, reconciliation and marts |
| `scripts/run_sql_file.py` | Comment/quote-aware SQL runner with environment credentials |
| `scripts/import_citypulse.py` | Import CSV raw datasets |
| `scripts/validate_raw_data.py` | Raw quality validation |
| `scripts/member3_reporting.py` | Export validation and analytics evidence |
| `scripts/member3_failure_tests.py` | Execute failure/recovery tests |

### Appendix F: Evidence Files

| Evidence | Path |
|---|---|
| Raw quality | `results/raw_validation/raw_data_quality_report.csv` |
| Refined counts | `results/refined_validation/refined_table_counts.csv` |
| GPS rejected | `results/refined_validation/gps_rejected_records.csv` |
| GPS duplicate | `results/refined_validation/gps_duplicate_records.csv` |
| Orphan payments | `results/refined_validation/orphan_payments.csv` |
| Lifecycle | `results/trip_lifecycle/trip_lifecycle.csv` |
| Reconciliation | `results/payment_reconciliation/payment_reconciliation.csv` |
| Analytics summary | `results/analytics/analytics_summary.txt` |
| Failure tests | `results/failure_tests/failure_test_results.csv` |
| Final audit | `results/member3_final_audit_report.md` |
| Audit database evidence | `results/execution_logs/member3_final_audit_evidence_20261230_150924.json` |

[Insert screenshot: refined table counts from MySQL Workbench]

[Insert screenshot: failure/recovery test results]

[Insert screenshot: Git status showing staged Member 3 files]
