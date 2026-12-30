# CityPulse | Day 09 • Shared baseline B1
Use incoming/ unchanged. Data is synthetic. All timestamps are UTC, fares are INR, IDs are strings. CSV has headers. Both .json files use one JSON object per line (NDJSON). Use json.loads(line) or pandas.read_json(path, lines=True).

| Source | Rows | Grain |
|---|---:|---|
|trips.csv|25000|One final snapshot per trip, with expected_fare and booking_channel|
|vehicles.csv|1000|One vehicle and service zone|
|drivers.csv|1000|One driver|
|service_incidents.csv|2000|One incident, blank resolution_time means open|
|payments.csv|22501|Payment arrivals including replay|
|gps_events.json|50001|Device arrivals including replay|
|stream_events.json|192502|Envelopes in publish order, GPS, TRIP and PAYMENT|

**Ukesh** replay stream_events.json in file order. Use event_time for five-minute UTC windows. Example G5 arrives 30 minutes late. T1 has DRIVER_ASSIGNED delivered after COMPLETED. G8 and EP0 repeat. Preserve raw events before validation.

**Siddiq** join on trip_id, driver_id and vehicle_id. Use pickup_zone for demand and service_zone for supply. The trip snapshot is a cross-check. Rebuild state from TRIP payloads ordered by event_time, source_sequence and event_id. Blank start/end on cancelled trips is expected. Deduplicate by event_id first. Never add batch and stream totals together.

**Premchand** reconcile completed trips only. Use transaction_reference for payment replay, preserving a duplicate report. T0 has P0 twice. T2 is unpaid, T3 paid 53 of 106, T4 paid 118 against 108. PX refers to unknown T99999. After deduplication expect 22497 fully paid, one each unpaid, partial and overpaid, plus one orphan. Block trusted publication on unresolved critical errors. Keep a separate corrected batch for the recovery demo.

**Charan** compare checksums before integration. Replay three times and verify stable business totals. Test stale T1, late G5, invalid G0, interrupted mart refresh and orphan PX. The fixture alone does not prove recovery.
