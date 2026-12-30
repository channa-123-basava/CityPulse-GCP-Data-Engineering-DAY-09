# Mission E — Payment Reconciliation & Data Quality Report

## 1. Objective & Fare Source Verification

Compare expected trip fares against actual payment arrivals, detect and quarantine duplicate/orphan/invalid/unmatched transactions without double counting, and prevent untrusted revenue publication via a fail-closed quality gate.

- **Expected fare source:** `Member_1_Storage_Security/incoming/trips.csv` column **`expected_fare`** (actual source field in Shared Baseline B1 — **NOT** invented/synthetic fallback).
- **Currency & timezone:** INR, strictly UTC (`SET TimeZone = 'UTC'`).
- **Fare matching tolerance:** ±₹0.01 (`config/quality_config.json`).
- **Batch vs Stream isolation:** Payment reconciliation consumes batch `raw.payments` only. Stream payment events in `raw.stream_events` are cross-checked independently and **never added** to batch totals.

## 2. Deduplication & Idempotency Rules

- **Batch payments:** Windowed `ROW_NUMBER()` partitioned by **both** `payment_id` and `transaction_reference` (ordered by `_source_row_num`). Any row with `pid_rn > 1 OR tref_rn > 1` is quarantined into `quarantine.duplicate_payments` with reason code `DUPLICATE_PAYMENT_ID_AND_TXN_REF` (or individual key code) and excluded from revenue aggregation.
- **Stream events & GPS:** Deduplicated by `event_id` first (matching `HANDOVER.md`).
- **Trip lifecycle cross-check:** Reconstructed from `TRIP` events ordered by `(event_time, source_sequence, event_id)`. Confirmed `T1`'s delayed `DRIVER_ASSIGNED` event (delivered 35 min late, after `COMPLETED`) does **not** regress `COMPLETED` (`lifecycle_snapshot_mismatches = 0`, `out_of_order_trips_protected >= 1`).
- **Idempotency:** Pipeline reruns replace derived refined/reconciliation tables cleanly. Rerunning the controlled recovery batch twice yields identical counts (`22,500` paid) and identical revenue (`₹5,575,500.00`).

## 3. Baseline B1 Reconciliation Results

### 3.1 Classification Breakdown (22,502 reconciliation rows = 22,501 raw payment arrivals + 1 unpaid completed trip)

| Classification | Count | Key Example(s) | Financial Impact (INR) | Severity |
|---|---:|---|---:|---|
| `PAID` (exact fare match) | 22,497 | `P1`/`T1` (102), ... | ₹5,575,182.00 | NONE |
| `UNPAID_TRIP` | 1 | `T2` (expected ₹104.00, no payment) | −₹104.00 shortfall | CRITICAL |
| `PARTIALLY_PAID` | 1 | `P3`/`T3` (paid ₹53.00 vs ₹106.00) | −₹53.00 shortfall | CRITICAL |
| `OVERPAID` | 1 | `P4`/`T4` (paid ₹118.00 vs ₹108.00) | +₹10.00 excess | CRITICAL |
| `DUPLICATE_PAYMENT` | 1 | `P0`/`T0`/`REF0` (replayed) | ₹100.00 excluded | CRITICAL |
| `ORPHAN_PAYMENT` | 1 | `PX`/`T99999`/`REFX` | ₹250.00 excluded | CRITICAL |
| `INVALID_PAYMENT` | 0 | — | ₹0.00 | CRITICAL |
| `FAILED_PAYMENT` | 0 | — | ₹0.00 | CRITICAL |

### 3.2 Penny-Exact Financial Bridge

| Step | Amount (INR) | Notes |
|---|---:|---|
| Raw payment arrivals sum (22,501 rows) | **₹5,575,703.00** | `CARD` ₹3,097,756 + `UPI` ₹2,477,947 |
| Less: Duplicate replay `P0`/`REF0` (1 row) | −₹100.00 | Quarantined in `duplicate_payments_report.csv` |
| **Equals: Member 2 stream successful payment sum** | **₹5,575,603.00** | Exact match to `verification.json` (`payment_cents = 557560300`) |
| Less: Orphan payment `PX`/`T99999` (1 row) | −₹250.00 | Quarantined in `orphan_payments_report.csv` |
| **Equals: Valid collected batch revenue (22,499 rows)** | **₹5,575,353.00** | Sum of `refined.payments` |
| Completed trips expected fare (22,500 trips) | **₹5,575,500.00** | Source: `trips.csv#expected_fare` |
| **Net baseline variance (Valid − Expected)** | **−₹147.00** | Exactly `−104 (T2) − 53 (T3) + 10 (T4) = −147.00` |

### 3.3 Daily Reconciliation Summary (`daily_reconciliation_summary.csv`)

| UTC Date | Rows | Paid | Unpaid | Partial | Overpaid | Dup | Orphan | Expected (INR) | Valid Collected (INR) | Net Variance (INR) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-21 | 10,801 | 10,797 | 1 | 1 | 1 | 1 | 0 | ₹2,678,400.00 | ₹2,678,253.00 | −₹147.00 |
| 2026-12-22 | 10,800 | 10,800 | 0 | 0 | 0 | 0 | 0 | ₹2,678,400.00 | ₹2,678,400.00 | ₹0.00 |
| 2026-12-23 | 901 | 900 | 0 | 0 | 0 | 0 | 1 | ₹218,700.00 | ₹218,700.00 | ₹0.00 |

## 4. Data Quality Rule Engine (20 Rules)

Executed across `payments` (11 rules), `trips` (3 rules), `gps_events` (2 rules), and `stream_events` (4 rules). All rejected records are preserved in `quarantine.rejected_records` (`rejected_records_audit.csv`, **9 audit rows** on B1) with reason code, severity, detail, and original JSON payload.

- **Critical FAIL (3 rules, 3 records):** `DQ-PAY-002` orphan `PX` (1), `DQ-PAY-006` duplicate `payment_id` `P0` (1), `DQ-PAY-007` duplicate `transaction_reference` `REF0` (1).
- **Warning WARN (5 rules, 58 records):** `DQ-GPS-001` range violations `G0`/`G1`/`G2` (3), `DQ-GPS-002` duplicate `G8` (1), `DQ-STR-001` duplicate stream `G8`/`EP0` (2), `DQ-STR-002` late >600s (51), `DQ-STR-003` out-of-order `T1:S1-1` (1).
- **PASS (12 rules):** Missing/bad IDs, invalid payment timestamps, negative/invalid amounts, zero amounts, unsupported status/method, cancelled-trip payment, payment before booking, trip timestamp sequence, valid `expected_fare`, driver/vehicle FK integrity, impossible `publish_time < event_time`.

Full rule catalog: [data_quality_scorecard.csv](../../member4_analytics_quality/outputs/reconciliation/data_quality_scorecard.csv) and [data_quality_scorecard.json](../../member4_analytics_quality/outputs/reconciliation/data_quality_scorecard.json).

## 5. Trusted Revenue Publication Gate & Controlled Recovery Demo

### 5.1 Baseline B1 Decision: **`BLOCKED`** (Fail-Closed)

- `mart.trusted_revenue_daily` is **NOT published** on baseline B1.
- **8 of 9 gate checks failed** (only `GATE-DQ-WARN` passed: 58 ≤ 500):
  - `GATE-REC-001` critical reconciliation failures: observed `5` vs threshold `0`
  - `GATE-DQ-001` critical payment DQ failures: observed `3` vs threshold `0`
  - `GATE-PAY-DUP` duplicate payments: observed `1` vs threshold `0`
  - `GATE-PAY-ORP` orphan payments: observed `1` vs threshold `0`
  - `GATE-PAY-UNP` unpaid completed trips: observed `1` vs threshold `0`
  - `GATE-PAY-PRT` partially paid trips: observed `1` vs threshold `0`
  - `GATE-PAY-OVR` overpaid payments: observed `1` vs threshold `0`
  - `GATE-BAL-001` revenue balance check: observed `₹147.00` vs threshold `₹0.01` (`3` imbalanced trips)
- **Required action:** Keep B1 raw files immutable; apply reviewed adjustments in a separate corrected batch and rerun.

### 5.2 Isolated Controlled Recovery Batch Decision: **`APPROVED`**

Executed inside `member4_analytics_quality/runtime/corrected_batch_b1/` without modifying `Member_1_Storage_Security/incoming/`:
1. Removed duplicate replay `P0`/`REF0` on `T0` (−₹100.00).
2. Excluded orphan payment `PX`/`T99999` (−₹250.00) to suspense ledger.
3. Added controlled settlement `P2_ADJ` for unpaid trip `T2` (+₹104.00).
4. Adjusted partial payment `P3` on `T3` from ₹53.00 → ₹106.00 (+₹53.00).
5. Refunded excess on `P4`/`T4` from ₹118.00 → ₹108.00 (−₹10.00).

**Outcome:** `22,500 / 22,500` completed trips `PAID`, **₹5,575,500.00** certified revenue, **₹0.00** variance, `mart.trusted_revenue_daily` published (**15 date × zone rows**), and **2nd rerun identical** (`idempotent_rerun_verified = true`).

## 6. Generated Reconciliation Deliverables (`member4_analytics_quality/outputs/reconciliation/`)

- `payment_reconciliation_detail.csv` (22,502 rows)
- `daily_reconciliation_summary.csv` (3 UTC days)
- `duplicate_payments_report.csv` (1 row: `P0`)
- `orphan_payments_report.csv` (1 row: `PX`)
- `unpaid_partially_paid_report.csv` (2 rows: `T2`, `T3`)
- `overpaid_payments_report.csv` (1 row: `T4`)
- `revenue_by_date_service_zone.csv` (16 date × zone rows incl. `UNKNOWN` zone for orphan `PX`)
- `rejected_records_audit.csv` (9 audit rows)
- `data_quality_scorecard.{csv,json}` (20 rules)
- `publication_gate_decision.json` (BLOCKED decision + exact remediation)
