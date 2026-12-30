# Member 4 – Data Analytics & Quality (`member4_analytics_quality/`)

**Role:** Member 4 – Data Analytics & Quality Engineer (Siddiq)  
**Branch:** `day09/siddiq`  
**Missions:** Mission E (Payment Reconciliation & Data Quality), Mission F (BigQuery Analytics), Mission G (Governance, IAM & Cost Optimisation), Monitoring & Integration.

## Quick Start (Windows PowerShell from repo root)

No cloud credentials, `.env` file, or MySQL server is required. Uses Python 3.12+, DuckDB, pandas, and pytest.

```powershell
# Full end-to-end pipeline (baseline B1 + isolated recovery demo + governance + monitoring)
python -m member4_analytics_quality.src.run_pipeline --stage all

# Individual stages
python -m member4_analytics_quality.src.run_pipeline --stage reconcile
python -m member4_analytics_quality.src.run_pipeline --stage gate
python -m member4_analytics_quality.src.run_pipeline --stage analytics
python -m member4_analytics_quality.src.run_pipeline --stage analytics --query 07
python -m member4_analytics_quality.src.run_pipeline --stage governance
python -m member4_analytics_quality.src.run_pipeline --stage corrected_demo
python -m member4_analytics_quality.src.run_pipeline --stage monitoring

# Automated test suite
python -m pytest member4_analytics_quality/tests/test_member4.py -v
```

## Deployed vs Simulated Status

- **Executed locally:** DuckDB warehouse simulation (`raw`, `quarantine`, `refined`, `mart`, `audit`), all 11 analytical queries, IAM allowlist simulation (extending `Member_1_Storage_Security/iam.json`), PII masking views, local Parquet Hive-partitioning benchmark, and operational monitoring scorecard.
- **Target GCP (not deployed):** BigQuery Standard SQL (`sql/bigquery/00..13*.sql`), Cloud Storage buckets, Pub/Sub, Dataflow, Cloud Logging/Monitoring, Secret Manager, and IAM service accounts.

Full reports, monochrome architecture diagrams, flowcharts, and terminal evidence live under [docs/member4/](../docs/member4/).
