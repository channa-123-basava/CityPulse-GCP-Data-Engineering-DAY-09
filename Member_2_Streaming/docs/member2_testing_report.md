# Day 09 — Member 2 testing report

**Contributor:** Nimmanapalli Ukesh Reddy  
**Execution date:** 30 December 2026  
**Environment:** Windows, Python 3.13.5, Apache Beam 2.79.0, SQLite; local simulation only.

## Delivery reconciliation

| Delivery | Input | New events | Duplicate | Rejected | Acknowledged |
|---|---:|---:|---:|---:|---:|
| Baseline 1 | 192502 | 192497 | 2 | 3 | 192502 |
| Baseline 2 | 192502 | 0 | 192499 | 3 | 192502 |
| Baseline 3 | 192502 | 0 | 192499 | 3 | 192502 |

All three executions preserved 192497 accepted events (120000 trip, 49997 GPS, 22500 payment). The raw input SHA-256 was unchanged. One orphan payment is retained for downstream reconciliation. The amount of INR 5575603.00 is successful-payment stream value including the orphan, not certified business revenue.

## Automated tests: 8/8 passed

| Test | Status |
|---|---|
| conflicting event ID | PASS |
| late window | PASS |
| orphan payment retained | PASS |
| payment reference deduplication | PASS |
| restart and immutable batch | PASS |
| retry and exhaustion | PASS |
| schema / malformed inputs | PASS |
| three deliveries | PASS |

User's initial Windows test run finished in 0.702 seconds.

## Controlled failure drills: 8/8 passed

Duplicate replay, out-of-order T1, late G5, malformed JSON, invalid G0 latitude, transient retry rollback, retry exhaustion DLQ and controlled DLQ recovery all passed.

| Drill | Delivered | Accepted | Duplicate | Rejected | Retry attempts |
|---|---:|---:|---:|---:|---:|
| Initial | 13 | 8 | 2 | 3 | 4 |
| Recovery | 2 | 2 | 0 | 0 | 0 |
| Recovery replay | 2 | 0 | 2 | 0 | 0 |

The synthetic G0 correction is separate from the original input; G6 was retried after removing the injected outage. T1's delayed DRIVER_ASSIGNED event does not change its latest event-time status of COMPLETED.

## Apache Beam comparison

Actual Windows run: Apache Beam 2.79.0; DirectRunner selected a local Prism backend. Five-minute windows and 600-second allowed lateness. All 3025 groups and 74997 metric events matched the local backfill exactly (PASS). Online counts total 74947; 51 accepted events were too late for online processing, of which 50 contribute to these two metrics. The remaining event is a trip status other than BOOKED.

## Scope and evidence

The SQLite consumer simulates Pub/Sub delivery, ACK, retries, DLQ and arrival watermark. Beam executes an actual bounded event-time backfill; this does not demonstrate live GCP Pub/Sub or Dataflow. The warning about unavailable BigQuery client libraries did not prevent the local comparison. Evidence is collected from the real local outputs by scripts/collect_evidence.py; there are no fabricated screenshots.
