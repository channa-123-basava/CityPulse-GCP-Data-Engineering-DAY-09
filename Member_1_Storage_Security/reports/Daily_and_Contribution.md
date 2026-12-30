# Day 09 | Individual contribution draft • Channabasava
Scope covers Mission A and the storage and IAM parts of G. The package generates seven linked inputs, preserves source bytes, applies event contracts and logs decisions. The model separates ingestion, processing and analytics. No GCP resources were deployed.

## Validation and errors
All seven source copies matched SHA-256. Eight automated tests passed. Of 50001 GPS arrivals, 49998 passed. Of 192502 stream arrivals, 192499 passed. The same three bad GPS records appeared in both representations. G0 latitude 91, G1 longitude -182 and G2 speed -1 were routed to quarantine with field-specific codes. Valid records continued. Fix the source values in a new batch and retain originals for audit.

Two stream replays and 51 publish delays over ten minutes were retained. Delay is a diagnostic, not a watermark. T1 is intentionally out of order. Repeated payments and unknown trips must pass structural checks so reconciliation can detect them. Extra fare, channel and resolution fields fill gaps in the original analytical inputs.

## Demo
Show one raw file, its audit checksum, a rejected G0 record and the matching accepted count. Explain how a repeated batch is preserved for traceability and why downstream processing must deduplicate it. Show the allowed analytics query and blocked raw write in the test log. Describe this as local policy testing.
