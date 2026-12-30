# Channabasava | Day 09 • Member 1
**Responsibility** — Synthetic inputs, landing, validation and access design for CityPulse.

The implementation links trip snapshots with GPS, payments, vehicles, drivers, incidents and a time-ordered message feed. It keeps every raw arrival in a separate batch and checks that the copied bytes match the source. Rejected events carry the original record and a reason so the team can investigate them.

**Challenge** — Batch and stream files contain overlapping events. Summing them would count the same trip twice. The handover defines the event and payment identifiers to use downstream. Each rerun stores a new arrival independently. Business-level deduplication belongs to the downstream pipeline.

**Evidence** — Two local runs produced the same seven source counts and rejection totals. The same three invalid GPS readings appear in both views. Eight automated tests passed on each run. The permission tests exercise a local allowlist. Cloud deployment and team integration are outside this evidence.

## Demo notes
Open architecture.png, then the latest report. Find G0 in the GPS quarantine file. Its latitude of 91 is outside the accepted range. Show that the raw copy is preserved and explain why a 30-minute delay on G5 does not make its coordinates invalid. End with the tests showing analytics can query approved marts but cannot create raw objects under the simulated policy.
