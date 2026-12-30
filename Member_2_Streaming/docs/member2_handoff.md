# Member 2 handoff — Mission B

## Inputs and outputs

Run from repository root; read Member 1's incoming/stream_events.json (NDJSON in publish order), incoming/trips.csv and contracts/{TRIP,GPS,PAYMENT}.json. The consumer records source SHA-256 and archives original bytes before processing. Source hashes are rechecked after execution.
The baseline output root contains stream_state.sqlite, raw/ (immutable SHA-addressed input copy), and outputs/:

- accepted_events.jsonl: one valid event per event_id and unique payment transaction reference, original envelope and payload preserved, including event_time, publish_time, schema_version, event_type. Added processing_time (actual UTC processing), topic, source_sha256, source_line (1-based), batch_id, event_date (UTC), service_zone, lateness_class and orphan_trip.
- event_time_windows.csv: UTC five-minute start, zone, metric and online_count/backfill_count. TRIP_DEMAND counts BOOKED events, GPS_ACTIVITY counts accepted GPS events. Zone is trip pickup zone; this is activity, not a distinct vehicle count.
- late_events.csv, dead_letters.jsonl, dead_letter_summary.csv, delivery_summary.csv, retry_log.csv, replay_report.csv, verification.json: late events, rejection evidence, delivery/retry metrics and idempotence checks.
- beam_windows.jsonl and beam_validation.json: generated separately by Beam DirectRunner bounded backfill; compare every group with local backfill rather than claiming a cloud service run.

## Local streaming policy

Topics: trip-status, gps, payments. Preserve file/publish order; simulated watermark = monotonic maximum observed valid publish time minus 120 seconds. Windows use event_time, size 300 seconds, allowed lateness 600 seconds. Late arrivals inside allowance update online counts; events at or beyond closure plus allowance go to a backfill path and are retained in accepted history. Offline aggregation includes those accepted events.
Stable event ID and transaction reference prevent duplicate effects. Conflicting IDs or references are quarantined. ACK is a simulated ledger marker committed atomically with acceptance, deduplication or dead-letter disposition; injected transient failure rolls back the per-delivery savepoint, retries up to three attempts, and routes exhausted failures to DLQ. Restart uses durable batch/line checkpoints. The isolated drill corrects G0 only in a separate synthetic recovery fixture, retries G6 after clearing an injected failure, and verifies replay adds zero. This is not a live Pub/Sub broker, Dataflow worker or live watermark test in Beam.

## Downstream contract

Member 3: Consume baseline accepted_events.jsonl, keep all trip events (including late events), reconstruct trip state by event_time then payload.source_sequence then event_id. T1's delayed DRIVER_ASSIGNED must not regress COMPLETED. Trip snapshot is a cross-check, not an additional stream contribution.
Member 4: Retain orphan payment EPX / trip T99999 for reconciliation and quarantine from trusted publication when appropriate. Payment amount sum is a successful-payment stream metric only, including the orphan; not certified revenue.
Member 5: Verify source SHA-256, three deliveries, zero new accepted records on replays 2 and 3, and the independent failure drill. Generate fresh output when testing clean first delivery. No cloud calls or costs.

## Reference execution evidence

| Metric | Result |
|---|---:|
| Delivered input events | 192502 |
| Accepted unique events | 192497 |
| Duplicate first delivery | 2 |
| Invalid GPS first delivery | 3 |
| TRIP events | 120000 |
| GPS events | 49997 |
| PAYMENT events | 22500 |
| Orphan payments retained | 1 |
| Too-late events retained for backfill | 51 |
| Window groups | 3025 |
| Online metric events | 74947 |
| Backfill metric events | 74997 |
| Successful-payment amount incl. orphan (INR, not reconciled) | 5575603.00 |
| New events on replay 2 and 3 | 0 |
| Unit tests | 8 passed |
| Failure drill checks | 8 passed |

Reference results produced locally with the supplied Member 1 pack, not from the user's Windows execution. The Windows run on 30 December 2026 also matched all reference results; Apache Beam 2.79.0 (DirectRunner dispatching to local PrismRunner) matched all 3,025 groups and 74,997 metric events. The verified baseline JSONL is produced outside the repository by run_member2.py; other members can regenerate it using the shared inputs. Do not use the isolated recovery fixture in the baseline.
