# GCP equivalent • proposed, not deployed
Use a dedicated project and private Cloud Storage buckets for raw, curated and quarantine, with uniform bucket access and public access prevention. Keep the local source/date/batch suffixes. Use create-only uploads with generation-match zero, record object generation and checksum, and enable versioning for recovery. Proposed lifecycle ages are 90 days for raw replay, 30 days for restricted quarantine review, 60 days for reproducible curated data and 14 days for noncurrent versions. Review storage charges and retention obligations before applying. The local run does not expire files.

| Identity | Scoped access |
|---|---|
|cp-ingest|Storage Object Creator on raw only|
|cp-process|Storage Object Viewer on raw, Object Creator on curated and quarantine, BigQuery Data Editor on refined and a separate publication job on marts after checks|
|cp-analytics|BigQuery Job User on query project and Data Viewer on approved mart views only|

Use workload identities, no committed service account keys. Restrict Secret Manager access to individual secrets needed by a job. Exclude rider IDs from approved views, replace driver IDs with stable pseudonyms if required. Log batch IDs, counts, denials and errors, restrict access to payloads. Review audit logs for unexpected writes. Alert on failed batches or missing arrivals.

iam.json is a local allowlist, not a deployable IAM policy. Tests simulate calls and cannot enforce filesystem permissions. For live verification query an approved view as analytics, attempt a disposable raw object creation with that identity and confirm permission denied. Check inherited roles if it succeeds. Save redacted logs separately.
