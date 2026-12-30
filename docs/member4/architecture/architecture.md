# CityPulse Day 09 — Member 4 Architecture & Execution Flowchart

**Design standard:** Strictly black-and-white (`#FFFFFF` background, `#000000` borders, text, and connectors; zero colors, zero gradients, zero decorative graphics).

## Deliverable Files

| File | Purpose | Format |
|---|---|---|
| [architecture.mmd](architecture.mmd) | Editable Mermaid source of the platform architecture | Mermaid |
| [architecture.svg](architecture.svg) | Scalable vector monochrome architecture diagram | SVG |
| [architecture.png](architecture.png) | High-resolution rendered monochrome architecture PNG (1600 × 1080) | PNG |
| [gcp_execution_flowchart.mmd](gcp_execution_flowchart.mmd) | Editable Mermaid source of the step-by-step execution & proof flowchart | Mermaid |
| [gcp_execution_flowchart.svg](gcp_execution_flowchart.svg) | Scalable vector monochrome proof flowchart | SVG |
| [gcp_execution_flowchart.png](gcp_execution_flowchart.png) | High-resolution rendered monochrome proof flowchart PNG (1400 × 1180) | PNG |

## Embedded Architecture Diagram

![CityPulse Day 09 Member 4 Black-and-White Architecture](architecture.png)

## Embedded Execution Proof Flowchart (Local Simulation ↔ Target GCP)

Because live Google Cloud Platform resources (BigQuery, Pub/Sub, Dataflow, Cloud Storage, Secret Manager, Cloud Monitoring) are not deployed in this hackathon laptop environment, the flowchart below provides clear step-by-step proof of how Missions E, F, G, the fail-closed Trusted Revenue Publication Gate, the isolated recovery batch, IAM boundaries, and the monitoring scorecard operate end-to-end.

![CityPulse Day 09 Member 4 Black-and-White Execution Flowchart](gcp_execution_flowchart.png)

## Component-by-Component Local vs Target GCP Mapping

| Platform Component | Local Simulation (Executed) | Target GCP Service (Not Deployed) | IAM Principal |
|---|---|---|---|
| Synthetic Sources | `Member_1_Storage_Security/incoming/` (7 files, 294,004 rows) | Upstream mobility systems / simulators | — |
| Raw Landing & Validation | `Member_1_Storage_Security/lake/{raw,curated,quarantine}/` | Cloud Storage create-only buckets (90d raw / 30d quarantine) | `cp-ingest` |
| Event Messaging | `Member_2_Streaming/` SQLite durable broker (192,497 unique) | Cloud Pub/Sub (`trip-status`, `gps`, `payments`) | `cp-ingest` / `cp-process` |
| Stream Processing | Apache Beam 2.79.0 DirectRunner (3,025 groups, PASS) | Cloud Dataflow (5-min UTC windows, 600s lateness) | `cp-process` |
| Refined Warehouse | Local DuckDB (`raw`, `refined`, `quarantine`, `mart`, `audit`, UTC) | BigQuery partitioned & clustered tables (`sql/bigquery/00_ddl*.sql`) | `cp-process` |
| Mission E Reconciliation & Gate | `reconciliation.py`, `data_quality.py`, `quality_gate.py` | BigQuery scheduled SQL + Cloud Workflows / Cloud Run Jobs | `cp-process` |
| Mission F Analytics Marts | 11 DuckDB SQL queries + views (`sql/local_duckdb/01..11*.sql`) | BigQuery authorized views (`sql/bigquery/01..13*.sql`) | `cp-analytics` (read-only) |
| Mission G IAM, PII & Secrets | `iam_policy_m4.json` + masked SQL views + env vars | Cloud IAM + Workload Identity + Secret Manager | `cp-governance` |
| Cost Optimisation | Hive-partitioned Parquet benchmark (`governance_cost.py`) | BigQuery partitioning, clustering & `INFORMATION_SCHEMA.JOBS` | `cp-governance` |
| Monitoring & Reporting | `operational_scorecard.{csv,json}` + JSONL audit + terminal | Cloud Logging + Cloud Monitoring + Looker Studio | `cp-governance` |

## Key Architectural Guarantees

1. **No Double Counting Across Batch and Stream:** `raw.payments` / `refined.payments` (batch) and `raw.stream_events` / `refined.stream_events` (stream) live in distinct tables and are never summed together.
2. **Quarantine Preservation:** Invalid GPS (`G0`, `G1`, `G2`), duplicate replays (`P0`, `G8`, `EP0`), and orphan payments (`PX`/`T99999`) are preserved with reason codes, severity, and original JSON payloads in `quarantine.*`.
3. **Fail-Closed Publication Gate:** `mart.trusted_revenue_daily` is never updated when critical reconciliation failures or balance discrepancies exceed thresholds (`quality_config.json`).
4. **Immutable Raw Inputs:** Controlled recovery runs in an isolated fixture directory without modifying `Member_1_Storage_Security/incoming/`.
5. **Least-Privilege Boundaries:** Even `cp-governance` cannot delete raw files or audit logs; `cp-analytics` can only query approved PII-masked marts.
