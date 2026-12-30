# CityPulse • Member 1 | Channabasava
Day 09 • Landing, contracts and access design | Local simulation

## Run on Windows
Extract the ZIP, open this folder in VS Code and select Terminal → New Terminal. Python 3.11+ only, no packages or credentials.

    python run.py
    python -m unittest -v

Open the printed reports/<batch>/index.html in a browser. Each run writes a new batch without replacing prior arrivals. For a fresh fixture use python generate.py in a copy without incoming/. run.py also generates missing incoming/ automatically. setup_contracts.py rebuilds the supplied contracts. Tests assume unchanged B1 fixtures. Use HANDOVER.md for downstream joins and expected exceptions.

## Workflow
```mermaid
flowchart TD
 A[Seven synthetic inputs] --> B[Raw copy and SHA-256 verification]
 B --> C[GPS and stream contracts plus CSV checks]
 C --> D[Curated gzip files]
 C --> E[Quarantine with original record and reason]
 D --> F[Per-source audit and HTML report]
 E --> F
```
Paths use lake/{raw,curated,quarantine}/source=.../ingestion_date=.../batch_id=.../. Reports record the raw path, timestamp, checksum, counts and state. Curated here means structurally accepted only. Member 2 handles event deduplication and Member 4 approves revenue. Unzip compressed outputs using gzip or Python. The custom checker implements the supplied schema subset, with strict UTC timestamps and version 1.0. Batch CSV checks cover IDs, supplied timestamps, trip status and money format. This project expects the supplied CSV headers.

## Evidence
See reports/execution.txt, reports/tests.txt and the included batch report. To capture Windows evidence open the HTML report and use Win+Shift+S. Repeat for the unittest terminal output. Save both in screenshots/. Keep credentials and unrelated windows out of the capture.

## Windows demo
Double-click START_HERE.cmd with Python 3.11+ on PATH. It runs the local pipeline and tests, then opens the results. It attempts automatic screenshots with installed Edge or Chrome. Check the PNG files before submission. If blocked, capture both open pages manually. The two existing batch folders are evidence of separate runs. Read only one batch for downstream work.
