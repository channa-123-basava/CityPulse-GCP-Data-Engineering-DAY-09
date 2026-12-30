# Mission G — BigQuery Cost Optimisation Report

> **Measurement Disclosure:** Live BigQuery dry-run / billing APIs are **not accessible** in this workspace. Disk byte sizes below are **real local Hive-partitioned Parquet measurements** generated from Shared Baseline B1 via DuckDB. Dollar figures are **illustrative estimates** using the public BigQuery US/EU multi-region on-demand list price (`USD 6.25 / TiB`, `10 MiB` minimum billed per query) — **NOT** live BigQuery billing charges.

## 1. Partitioning & Clustering Design (`sql/bigquery/00_ddl_partitioned_clustered.sql`)

| Table | Partition Column | Clustering Columns | `require_partition_filter` | Expiry (days) |
|---|---|---|---|---:|
| `refined.trips` | `booking_date` (UTC DATE) | `pickup_zone`, `trip_status`, `trip_id` | `true` | 365 |
| `refined.payments` | `payment_date` (UTC DATE) | `payment_status`, `trip_id`, `transaction_reference` | `true` | 365 |
| `refined.gps_events` | `event_date` (UTC DATE) | `vehicle_id`, `trip_id`, `event_id` | `true` | 365 |
| `refined.stream_events` | `event_date` (UTC DATE) | `pickup_zone`, `event_type`, `trip_id` | `true` | 365 |
| `refined.payment_reconciliation_detail` | `reconciliation_date` | `service_zone`, `reconciliation_status`, `trip_id` | `true` | 730 |
| `mart.trusted_revenue_daily` | `revenue_date` | `service_zone` | optional (small mart) | 730 |

## 2. Real Local Parquet Pruning Benchmark (Shared Baseline B1)

Executed by `governance_cost.py` on B1 spanning **3 UTC dates** (`2026-12-21`, `2026-12-22`, `2026-12-23`), filtering on sample partition date **`2026-12-22`**:

| Dataset | Unpartitioned Parquet (Full Scan) | Partitioned 1-Day Slice (`2026-12-22`) | Partition Files | Local Bytes Reduction |
|---|---:|---:|---:|---:|
| `payment_reconciliation_detail` (22,502 rows) | **431,737 B** | **207,985 B** | 3 | **51.83%** |
| `stream_events` (192,499 unique events) | **1,686,618 B** | **830,535 B** | 3 | **50.76%** |

- Reconciliation slice check on `2026-12-22`: `10,800` rows, `₹2,678,400.00` expected fare; further filtered by `service_zone = 'North'`: `2,400` rows, `₹588,000.00` expected fare.
- Note on unpartitioned vs all-days partitioned overhead: `431,737 B` vs `441,694 B` (+2.3% metadata overhead across 3 files), illustrating why partitioning matters when queries filter on date predicates.

## 3. Illustrative Production-Scale BigQuery Cost Comparison (1,000× B1 Extrapolation)

Why extrapolate? Because B1 raw Parquet files (~0.4–1.7 MB) sit below BigQuery's **10 MiB minimum billing floor**. At 1,000× enterprise scale (~25M trips / ~192M stream events, ~1.57 GiB compressed):

| Query Pattern (`sql/bigquery/12_cost_optimisation_comparison.sql`) | Estimated Bytes Scanned | GiB | Est. USD / Query (@ \$6.25/TiB) | Savings vs Full Scan |
|---|---:|---:|---:|---:|
| Anti-pattern: `SELECT *` (no partition filter) | 1,686,618,000 B | 1.571 GiB | \$0.009587 | 0.00% |
| Step 1: Partition filter (`event_date = '2026-12-22'`) | 830,535,000 B | 0.773 GiB | \$0.004721 | **50.76%** |
| Step 2: Partition + zone clustering (`pickup_zone = 'North'`) | ~166,107,000 B | 0.155 GiB | \$0.000944 | **~90.15%**\* |

\*Approximate 1/5 zone clustering pruning assuming uniform distribution across 5 service zones; actual BigQuery block pruning varies with micro-partition compression and cardinality.

## 4. When Partitioning & Clustering Are Useful (and When Not)

- **Use partitioning** on large event/fact tables (> 1 GiB) queried by UTC date windows; enforce `require_partition_filter = true`.
- **Use clustering** on columns commonly used in `WHERE`, `JOIN`, or `GROUP BY` (`service_zone`, `trip_status`, `trip_id`).
- **Avoid over-partitioning small tables** (< 10 MiB, like B1 demo files or 1,000-row master tables `drivers`/`vehicles`): BigQuery bills a 10 MiB minimum and metadata overhead provides no billing savings.
- **Additional controls:** Never use `SELECT *`, configure maximum bytes billed per analytics job, materialize daily marts for Looker Studio dashboards, and audit top queries weekly via `INFORMATION_SCHEMA.JOBS_BY_PROJECT`.

Full JSON output: [cost_optimisation_comparison.json](../../member4_analytics_quality/outputs/governance/cost_optimisation_comparison.json).
