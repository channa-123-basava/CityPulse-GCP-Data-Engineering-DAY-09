# Member 3 Technical Implementation Notes

## SQL runner

[scripts/run_sql_file.py](../scripts/run_sql_file.py) now splits SQL on semicolons only outside
comments and quoted values. It recognizes single-line `--` and `#` comments, block comments,
single/double-quoted strings, and backtick identifiers. It commits each statement after result
consumption, which is required for MySQL transactional persistence.

Credentials are read from `CITYPULSE_DB_*` environment variables. No password is stored in this
document or newly created scripts.

## Compatibility

The local MySQL server is version 26.7.0 and supports the window functions used for:

- `ROW_NUMBER()` GPS deduplication
- lifecycle event deduplication
- payment counts by trip and transaction reference

The SQL uses MySQL `TIMESTAMPDIFF`, `DATE`, `HOUR`, `CASE`, and `WITH` syntax appropriate to the
installed server.

## Idempotency

`05_load_refined_data.sql` deletes derived refined records before rebuilding them. The advanced
warehouse script drops and recreates lifecycle, reconciliation, and mart tables. Re-execution
therefore produces stable counts and no duplicate clean GPS event IDs.

## Data preservation

Raw tables are never modified by the refined pipeline or failure tests. Invalid GPS records,
duplicate valid GPS records, and orphan payments are preserved in quarantine tables.

## Validation evidence

The final reports and execution evidence are stored under [results/](../results/). A final
rerun confirmed:

- 25,000 trips
- 74,794 clean GPS events
- 111 rejected GPS records
- 3 duplicate-valid GPS records quarantined
- 22,218 valid payments
- 100 orphan payments
- 119,156 trip events

All eight failure/recovery tests passed in the final run.
