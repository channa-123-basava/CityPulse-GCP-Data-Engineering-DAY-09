# Member 3 Individual Contribution Report

## 1. Implemented and tested

- Safe SQL parser and transaction commit behavior in [scripts/run_sql_file.py](../scripts/run_sql_file.py)
- Refined load pipeline for trips, vehicles, drivers, payments, GPS events, incidents, and trip events
- GPS invalid-coordinate quarantine
- GPS duplicate quarantine and clean-event deduplication
- Orphan payment quarantine and valid-payment load
- Repeatable refined load with raw-source preservation
- Trip lifecycle reconstruction
- Payment reconciliation
- Twelve analytics tables in `citypulse_mart`
- Raw, refined, lifecycle, reconciliation, analytics, and failure-test CSV/text reports
- Eight synthetic failure/recovery tests
- Repeated pipeline execution and recovery verification

## 2. Implemented but not fully tested

- GCP-equivalent ingestion design is documented but not exercised on GCP
- JSON stream event ingestion is not part of the local CSV-authoritative pipeline

## 3. Simulated locally

- BigQuery dataset equivalents using MySQL databases
- GCP Pub/Sub late-arrival replay behavior through synthetic late-event tests
- GCP Dataflow-style rebuild behavior through rerunnable SQL
- Cloud Storage report destinations through local `results/` exports

## 4. Pending GCP deployment

- Google Cloud project configuration
- BigQuery datasets and scheduled MERGE/load jobs
- Cloud Storage ingestion
- Pub/Sub/Dataflow streaming pipeline
- Cloud Run or scheduler orchestration
- IAM, secrets, monitoring, alerting, and production recovery runbooks

## Evidence

Final execution evidence is retained as timestamped logs and CSV/text reports under
[results/](../results/). Report files are the authoritative local evidence; terminal output is
not the only record.
