# Member 3 Architecture and Data Flow

## Local implemented flow

1. CSV inputs are imported into `citypulse_raw`.
2. [sql/05_load_refined_data.sql](../sql/05_load_refined_data.sql) clears only refined derived tables,
   loads master/fact tables, quarantines invalid GPS/orphan payments, and deduplicates GPS events.
3. [sql/06_build_member3_warehouse.sql](../sql/06_build_member3_warehouse.sql) builds:
   - `citypulse_refined.trip_lifecycle`
   - `citypulse_refined.payment_reconciliation`
   - analytical tables in `citypulse_mart`
4. [scripts/member3_reporting.py](../scripts/member3_reporting.py) exports validation,
   lifecycle, reconciliation, and analytics results to CSV/text files.
5. [scripts/member3_failure_tests.py](../scripts/member3_failure_tests.py) executes isolated
   synthetic failure simulations and reruns the load to prove repeatability.

## Lifecycle assumptions

- Event types observed: `BOOKED`, `DRIVER_ASSIGNED`, `ARRIVED`, `STARTED`, `COMPLETED`,
  and `CANCELLED`.
- Source sequence is the primary lifecycle ordering key.
- Event replay deduplication is by `event_id`; the earliest source-time record is retained.
- Completed trips require all five observed completed-trip event types.
- Cancelled trips require `BOOKED` and `CANCELLED`; assignment and arrival are optional because
  observed cancelled sequences include 2 to 4 events.
- A timestamp that precedes the previously ordered event is classified as an invalid transition.
- Missing publish-time information prevents late-arrival detection at ingestion time; late events
  are handled by source-sequence/time reconstruction and can be reprocessed because tables are rebuilt.

## Payment reconciliation rules

- Orphan payments are retained in `payments_orphaned` and marked `ORPHAN_PAYMENT`.
- Successful payments matching the trip estimated fare within `0.01` are `SUCCESS_FARE_MATCH`.
- Successful payments differing from estimated fare are `SUCCESS_FARE_MISMATCH`.
- Failed payments are `FAILED_PAYMENT`; partial payments are `PARTIAL_PAYMENT`.
- More than one payment for a trip is `MULTIPLE_PAYMENTS_FOR_TRIP`.
- Duplicate transaction references are `POTENTIAL_DUPLICATE_TRANSACTION`.
- Completed trips with no payment row are `UNPAID_COMPLETED_TRIP`.
- The estimated-fare comparison is not treated as a universal business mandate; it is a
  reconciliation rule documented for this dataset, where successful payments exactly match fare.

## GCP planned mapping

| Local component | GCP equivalent (pending deployment) |
|---|---|
| CSV import | Cloud Storage + scheduled ingestion |
| `citypulse_raw` | BigQuery raw dataset |
| `citypulse_refined` | BigQuery refined dataset |
| `citypulse_mart` | BigQuery mart dataset |
| Python SQL runner | Dataflow/Cloud Run scheduled job |
| Local replay tests | Dataflow integration tests and Pub/Sub replay |
| Local reports | Cloud Storage result artifacts |

No GCP service is represented as deployed.
