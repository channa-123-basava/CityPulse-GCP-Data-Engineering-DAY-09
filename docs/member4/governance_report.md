# Mission G — Governance, IAM & Security Report

> **Deployment Disclosure:** IAM enforcement, Secret Manager, and Cloud Audit Logs are **not deployed** on live GCP. Member 4 extends Member 1's local allowlist (`Member_1_Storage_Security/iam.json`) in `member4_analytics_quality/config/iam_policy_m4.json` and simulates all 17 least-privilege scenarios locally.

## 1. Least-Privilege IAM Service Accounts

| Role | Target GCP Service Account | Scoped Target GCP Roles | Primary Responsibility |
|---|---|---|---|
| `ingestion` | `cp-ingest@citypulse-day09.iam.gserviceaccount.com` | `roles/storage.objectCreator` (raw only), `roles/pubsub.publisher` | Land immutable raw files & publish stream messages |
| `processing` | `cp-process@citypulse-day09.iam.gserviceaccount.com` | `roles/storage.objectViewer` (raw), `objectCreator` (curated/quarantine), `roles/bigquery.dataEditor` (refined/quarantine/audit), `roles/bigquery.jobUser`, scoped `roles/secretmanager.secretAccessor` | Execute ingestion, Beam, reconciliation, DQ, gate, and approved mart publish |
| `analytics` | `cp-analytics@citypulse-day09.iam.gserviceaccount.com` | `roles/bigquery.jobUser` (capped bytes), `roles/bigquery.dataViewer` (approved mart authorized views only) | Read-only querying of PII-masked marts |
| `governance` | `cp-governance@citypulse-day09.iam.gserviceaccount.com` | `roles/iam.securityReviewer`, `roles/logging.viewer`, `roles/monitoring.viewer`, `roles/billing.viewer`, `roles/bigquery.metadataViewer` | Security auditing, IAM policy review, budget & cost oversight |

## 2. Access-Control Matrix (`outputs/governance/iam_access_matrix.csv`)

| Action | `ingestion` | `processing` | `analytics` | `governance` |
|---|---|---|---|---|
| `raw.create` | **ALLOW** | DENY | DENY | DENY |
| `raw.read` | DENY | **ALLOW** | DENY | DENY |
| `raw.replace` / `raw.delete` | DENY | DENY | DENY | DENY |
| `pubsub.publish` | **ALLOW** | DENY | DENY | DENY |
| `quarantine.create` / `curated.create` | DENY | **ALLOW** | DENY | DENY |
| `refined.write` | DENY | **ALLOW** | DENY | DENY |
| `reconciliation.run` / `gate.evaluate` | DENY | **ALLOW** | DENY | DENY |
| `mart.publish` | DENY | **ALLOW** | DENY | DENY |
| `approved_mart.query` | DENY | DENY | **ALLOW** | DENY |
| `pii.unmasked_read` | DENY | DENY | DENY | DENY |
| `audit.append` | **ALLOW** | **ALLOW** | DENY | DENY |
| `audit.read` / `monitoring.read` / `cost.read` | DENY | DENY | DENY | **ALLOW** |
| `audit.delete` | DENY | DENY | DENY | DENY |
| `iam.manage` / `policy.update` | DENY | DENY | DENY | **ALLOW** |
| `secret.read_scoped` | DENY | **ALLOW** | DENY | DENY |
| `secret.manage` | DENY | DENY | DENY | DENY |

## 3. RBAC Simulation Results (17 / 17 PASS)

- Member 1 allowlist compatibility: **`member1_allowlist_preserved = true`** (0 diffs against `Member_1_Storage_Security/iam.json`).
- Verified key assertions:
  - `ingestion` **ALLOW** `raw.create`; **DENY** `mart.publish`, `raw.delete`.
  - `processing` **ALLOW** `raw.read`, `refined.write`, `quarantine.create`; **DENY** `raw.replace`.
  - `analytics` **ALLOW** `approved_mart.query`; **DENY** `raw.create`, `raw.read`, `refined.write`, `pii.unmasked_read`.
  - `governance` **ALLOW** `iam.manage`, `audit.read`, `cost.read`; **DENY** `audit.delete`, `raw.delete`.

Full JSON evidence: [iam_simulation_results.json](../../member4_analytics_quality/outputs/governance/iam_simulation_results.json).

## 4. PII Masking & Pseudonymisation

Implemented in `mart.v_approved_trips_masked` (DuckDB local demonstration) and `sql/bigquery/13_governance_authorized_views.sql` (BigQuery target authorized views):

| Field | Classification | Policy in Approved Analytics Mart |
|---|---|---|
| `rider_id` | Direct pseudonymous rider ID | **EXCLUDED** (`rider_id_excluded = true`) |
| `driver_id` | Internal entity ID | **HMAC-SHA256 / SHA-256 pseudonym** (`DRV_...`, `raw_driver_id_excluded = true`) |
| `device_id` | Hardware identifier | Masked prefix / omitted from executive marts |
| `transaction_reference` | Payment reference | **Masked last-4** (`mask_keep_last4`, e.g., `REF12345` → `****2345`) |
| `payment_id` | Financial reconciliation key | Restricted to `citypulse_refined` reconciliation only |

All data across the entire repository is **100% synthetic**.

## 5. Secret Management & Static Secret Scan

- **Zero hardcoded credentials:** No passwords, API keys, tokens, `.env` files, or service-account private keys exist in Member 4 code or Git commits.
- **Automated scan (`secret_scan_report.json`):** Scanned **41 files** across `member4_analytics_quality/` (`.py`, `.sql`, `.json`, `.md`, etc.) → **`0` findings (`PASS`)**.
- **Target GCP Secret Manager design:**
  - `citypulse-db-password`
  - `citypulse-hmac-pseudonym-salt` (read via `CITYPULSE_PSEUDONYM_SALT` env var locally; injected from Secret Manager in Cloud Run / Dataflow)
  - `citypulse-alert-webhook`
  - **Rotation:** Every 90 days.
  - **Authentication:** Workload Identity Federation / attached service account — **zero static JSON key files**.

## 6. Data Retention & Audit Recommendations (`config/quality_config.json`)

| Layer | Retention (Days) | Audit & Protection Control |
|---|---:|---|
| Raw landing (GCS) | 90 | Create-only (`if_generation_match=0`), uniform bucket access, versioning (14d noncurrent) |
| Quarantine review | 30 | Restricted access (`cp-process`, `cp-governance`), original JSON + reason codes |
| Curated lake | 60 | Reproducible compressed copies; lifecycle expiry |
| Refined warehouse | 365 | Partition expiration matching business retention |
| Approved analytics marts | 730 | Authorized views only; zero direct PII |
| Audit & run logs | 365 | Append-only JSONL / Cloud Logging sink; `audit.delete` denied for all roles |
