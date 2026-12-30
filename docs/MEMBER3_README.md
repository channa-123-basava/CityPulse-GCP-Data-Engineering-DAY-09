# CityPulse Member 3 Contribution

This directory documents the local MySQL implementation of Member 3 responsibilities:
warehouse design, raw-to-refined processing, quarantine, deduplication, lifecycle reconstruction,
payment reconciliation, analytics marts, quality validation, recovery testing, and reporting.

## Implemented locally

- MySQL databases: `citypulse_raw`, `citypulse_refined`, and `citypulse_mart`
- Repeatable raw-to-refined load from [sql/05_load_refined_data.sql](../sql/05_load_refined_data.sql)
- Safe SQL statement splitting in [scripts/run_sql_file.py](../scripts/run_sql_file.py)
- Invalid GPS and orphan payment quarantine
- Valid GPS deduplication by `event_id`
- Trip lifecycle reconstruction in `citypulse_refined.trip_lifecycle`
- Payment reconciliation in `citypulse_refined.payment_reconciliation`
- Twelve analytics tables in `citypulse_mart`
- CSV and text reports under [results/](../results/)
- Failure/recovery simulations that do not modify raw tables

## GCP status

Google Cloud BigQuery, Cloud Storage, Pub/Sub, Dataflow, and Cloud Run are not deployed by this
local contribution. The MySQL databases are a local equivalent for development and demonstration.
The GCP architecture and BigQuery mapping are documented in
[MEMBER3_ARCHITECTURE.md](MEMBER3_ARCHITECTURE.md) as planned/simulated components.

## Execute

Set a local environment variable rather than storing a password in project files:

```powershell
$env:CITYPULSE_DB_PASSWORD="..."
python .\scripts\run_sql_file.py 05_load_refined_data.sql
python .\scripts\run_sql_file.py 06_build_member3_warehouse.sql
python .\scripts\member3_reporting.py
python .\scripts\member3_failure_tests.py
```

The scripts create required report directories. Generated reports are written only under
[results/](../results/). Timestamped execution logs are kept under
[results/execution_logs/](../results/execution_logs/).

## JSON inputs

`gps_events.json` contains the same GPS event payload shape as the CSV and was inspected but not
loaded separately, avoiding duplicate ingestion. `stream_events.json` contains trip-status events
and publish-time metadata not present in `trip_events.csv`; it was inspected but not used as an
additional source because the CSV is the authoritative imported raw table for this local pipeline.
