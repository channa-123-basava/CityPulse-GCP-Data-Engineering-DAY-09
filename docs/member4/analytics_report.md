# Mission F — BigQuery Analytics Report (11 Queries)

> **Execution Disclosure:** Google Cloud BigQuery is **not deployed** in this workspace. All 11 queries have production BigQuery Standard SQL counterparts under `member4_analytics_quality/sql/bigquery/` and were executed locally using **DuckDB 2.0.1** (`SET TimeZone = 'UTC'`) via `member4_analytics_quality/sql/local_duckdb/`. Outputs are explicitly tagged `DUCKDB_LOCAL_SIMULATION`, not live BigQuery job results.

## 1. Query Catalog & Validation Summary (11 / 11 PASS, 0.414s Total)

| # | Query Name | BigQuery SQL | Output CSV | Rows | Time (ms) | Validation vs Refined Control Total | Status |
|---|---|---|---|---:|---:|---|---|
| 01 | Trips & booking demand (5-min UTC × zone) | `01_trips_demand_5min_zone.sql` | `01_trips_demand_5min_zone.csv` | 1,500 | 21.77 | `sum(total_trips) = 25,000` | PASS |
| 02 | Average pickup waiting time by zone | `02_avg_pickup_wait_time_zone.sql` | `02_avg_pickup_wait_time_zone.csv` | 5 | 9.76 | `sum(completed_trips) = 22,500` | PASS |
| 03 | Average trip duration by zone | `03_avg_trip_duration_zone.sql` | `03_avg_trip_duration_zone.csv` | 5 | 8.96 | `sum(completed_trips) = 22,500` | PASS |
| 04 | Vehicle utilisation by type & zone | `04_vehicle_utilisation_type_zone.sql` | `04_vehicle_utilisation_type_zone.csv` | 15 | 23.63 | `sum(total_trips) = 25,000` | PASS |
| 05 | Cancellation rate (channel × zone × stage) | `05_cancellation_rate_channel_zone_stage.sql` | `05_cancellation_rate_channel_zone_stage.csv` | 18 | 31.12 | `sum(cancelled_trips) = 2,500` | PASS |
| 06 | Driver activity & completed trips (day × shift) | `06_driver_activity_daily_shift.sql` | `06_driver_activity_daily_shift.csv` | 90 | 68.42 | `sum(trips_assigned) = 25,000` | PASS |
| 07 | Payment reconciliation & net revenue (day × zone) | `07_payment_reconciliation_net_revenue.sql` | `07_payment_reconciliation_net_revenue.csv` | 16 | 24.71 | Expected ₹5,575,500 / Valid ₹5,575,353 | PASS |
| 08 | GPS freshness & late-arrival distribution | `08_gps_freshness_late_arrival.sql` | `08_gps_freshness_late_arrival.csv` | 6 | 40.83 | `unique_gps_events = 50,000` | PASS |
| 09 | Incident severity & resolution time by zone | `09_incident_severity_resolution_zone.sql` | `09_incident_severity_resolution_zone.csv` | 6 | 10.69 | `sum(incident_count) = 2,000` | PASS |
| 10 | Demand & supply imbalance by zone | `10_demand_supply_imbalance_zone.sql` | `10_demand_supply_imbalance_zone.csv` | 5 | 31.92 | `sum(total_trips_demand) = 25,000` | PASS |
| 11 | Operational DQ & freshness scorecard | `11_operational_dq_pipeline_freshness.sql` | `11_operational_dq_pipeline_freshness.csv` | 20 | 5.66 | `>= 10 DQ rules` (20) | PASS |

Every query handles `NULL`s (`COALESCE`, `SAFE_DIVIDE` / `NULLIF`), avoids fan-out double counting (e.g., Query 04 pre-aggregates trips and GPS separately before joining `vehicles`), uses explicit column lists, enforces UTC, and documents its business purpose in SQL header comments.

## 2. Analytical Findings from Actual B1 Outputs

### Query 01 — 5-Minute Demand by Service Zone
- Produces **1,500** zone × 5-minute UTC windows spanning `2026-12-21T00:00:00Z` to `2026-12-23T00:55:00Z` (exact total: **25,000** trips).
- Aligns directly with Member 2's 5-minute UTC window definition (`event_time_windows.csv`).

### Query 02 — Average Pickup Waiting Time
- Uniform across all 5 zones: **8.00 min avg**, **8.00 min median**, **11.00 min P95** (min `5.0`, max `11.0` min). Cancelled trips (`NULL` `trip_start_time`) are cleanly excluded.

### Query 03 — Average Trip Duration
| Service Zone | Completed Trips | Avg Duration (min) | P95 (min) | Avg Expected Fare (INR) |
|---|---:|---:|---:|---:|
| East | 5,000 | 22.50 | 30.00 | ₹250.80 |
| South | 5,000 | 21.50 | 29.00 | ₹248.80 |
| West | 2,500 | 21.00 | 26.00 | ₹247.80 |
| Central | 5,000 | 20.50 | 28.00 | ₹246.80 |
| North | 5,000 | 19.50 | 27.00 | ₹244.80 |

### Query 04 — Vehicle Utilisation by Type & Zone
- `Central`, `East`, `North`, `South`: **25.00 completed trips/vehicle** (`8.11–9.39` active hours/vehicle across Mini/Sedan/SUV).
- `West`: **12.31–12.69 completed trips/vehicle** (`4.28–4.44` active hours/vehicle) because half of West bookings are cancelled before arrival.
- Clean GPS telemetry totals **49,997** events (3 invalid `G0`/`G1`/`G2` + 1 duplicate `G8` excluded).

### Query 05 — Cancellation Rate by Channel, Zone & Lifecycle Stage
- All **2,500** cancellations occur in **West** (deterministic B1 fixture rule `i % 10 == 9`) at lifecycle stage **`CANCELLED_AFTER_ASSIGN_BEFORE_ARRIVAL`**:
  - `Web`: **50.03%** (`834 / 1,667`)
  - `Phone`: **50.00%** (`833 / 1,666`)
  - `App`: **49.97%** (`833 / 1,667`)
- `Central`, `East`, `North`, `South`: **0.00%** cancellation rate.

### Query 06 — Driver Activity by UTC Day & Shift
- **90** day × 6-hour shift × driver-type × home-zone rows aggregating all **25,000** assigned trips without double counting (`Partner` and `Staff` balanced 50/50 across all zones).

### Query 07 — Payment Reconciliation & Net Revenue by Day & Zone
- Confirms **₹5,575,500.00** expected fare vs **₹5,575,353.00** valid collected revenue (−₹147.00 net variance, all on `2026-12-21`).
- Quarantined `₹100.00` duplicate (`P0`, `2026-12-21`, `North`) and `₹250.00` orphan (`PX`, `2026-12-23`, `UNKNOWN`) are isolated in dedicated columns and excluded from revenue.

### Query 08 — GPS Event Freshness & Late Arrivals
- Out of **50,000** unique GPS stream events: **49,950 (99.9%)** arrive on time (`0s` lag) and **50 (0.1%)** arrive exactly **1,800s (30 min)** late (`24` on `2026-12-21`, `24` on `2026-12-22`, `2` on `2026-12-23`).
- Combined with **1** late `TRIP` event (`T1:S1-1`, 35 min late), total late stream events = **51**, matching Member 1 and Member 2 exactly.

### Query 09 — Incident Severity & Resolution Time
- All **2,000** B1 incidents occur in `North` (`1,000`) and `Central` (`1,000`), all type `Delay`, balanced across `LOW`/`MEDIUM`/`HIGH`.
- Resolution rate: **~75.0%** (`1,500` resolved, `500` open with blank `resolution_time` excluded from averages). Mean resolution time: **10.98–10.99 min** (P95: `14–16 min`).

### Query 10 — Demand & Supply Imbalance
| Service Zone | Demand (Trips) | Active Vehicles | Active Seat Capacity | Active Drivers | Trips / Vehicle | Cancellation % | Imbalance vs City Avg |
|---|---:|---:|---:|---:|---:|---:|---:|
| Central | 5,000 | 200 | 932 | 200 | 25.00 | 0.00% | 0.00 |
| East | 5,000 | 200 | 934 | 200 | 25.00 | 0.00% | 0.00 |
| North | 5,000 | 200 | 934 | 200 | 25.00 | 0.00% | 0.00 |
| South | 5,000 | 200 | 934 | 200 | 25.00 | 0.00% | 0.00 |
| West | 5,000 | 200 | 932 | 200 | 25.00 | 50.00% | 0.00 |

### Query 11 — Operational DQ Scorecard
- Surfaces all **20** DQ rules for the latest pipeline run sorted by status (`FAIL` → `WARN` → `PASS`), severity, and `rule_id`.

## 3. Data Integrity Note on Synthetic Patterns
Uniform values (`8.00 min` wait, `25.0` trips/vehicle, `West`-only cancellations, `North`/`Central`-only incidents) arise directly from `Member_1_Storage_Security/generate.py`'s deterministic modulo rules. They are reported transparently rather than disguised as real-world traffic patterns.
