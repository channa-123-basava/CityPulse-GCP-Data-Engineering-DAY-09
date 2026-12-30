# CityPulse Synthetic Mobility Dataset

This dataset is fully synthetic and contains no real passenger, driver, or personal data.

## Files
- `trips.csv`: 25,000 synthetic trips and booking attributes.
- `gps_events.json`: GPS events in newline-delimited JSON (NDJSON).
- `gps_events.csv`: CSV convenience copy of GPS events for MySQL Workbench import.
- `payments.csv`: Payment records, including partial/failed payments, duplicate transaction references, and orphan payments.
- `vehicles.csv`: Synthetic vehicle master data.
- `drivers.csv`: Synthetic driver master data.
- `service_incidents.csv`: Synthetic service incidents.
- `stream_events.json`: Newline-delimited streaming-style trip, GPS and payment events. Includes replay, late-arrival, out-of-order and malformed poison examples.
- `trip_events.csv`: Explicit trip lifecycle events to support SQL reconstruction.

## Scale
- 25,000 trips.
- 60,000+ GPS records.
- 50,000+ stream events.
- 800 vehicles and 1,200 drivers.
- Payments and incidents are generated with referential and reconciliation edge cases.

## Important notes
- All IDs and locations are synthetic. Coordinates are simulated in a Bengaluru-like bounding box and do not represent actual trip traces.
- A small number of deliberately invalid or duplicate records are included for validation and failure testing.
- `stream_events.json` is NDJSON: one JSON object per line. It deliberately includes one malformed line at the end for poison-message quarantine testing.
- The CSV GPS file is provided for easier import into MySQL Workbench; the JSON file is the requested source-format equivalent.
- Event and publish times are separate to support event-time and late-arrival analysis.

## Suggested first use
Start with `trips.csv`, `vehicles.csv`, `drivers.csv`, `payments.csv`, and `service_incidents.csv` in MySQL Workbench. Load `gps_events.csv` as the convenient relational copy. Process `stream_events.json` with Python line by line so malformed records can be captured instead of aborting the whole load.
