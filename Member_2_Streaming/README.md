# CityPulse — Member 2: Streaming Data Engineer (Mission B)

Contributor: Nimmanapalli Ukesh Reddy | Day 09

This component uses a durable SQLite-based local simulation of Pub/Sub and Dataflow delivery, and an actual Apache Beam DirectRunner bounded event-time backfill comparison. It does not deploy to GCP or require cloud credentials.

## Run from the shared repository root (Windows CMD)

```cmd
python Member_2_Streaming\tests\test_streaming.py
set "CPOUT=%USERPROFILE%\Documents\CityPulse_Member2_Results"
python Member_2_Streaming\run_member2.py --output-root "%CPOUT%\baseline" --replays 3
python Member_2_Streaming\failure_drills.py --output-root "%CPOUT%\drills"
python -m venv "%USERPROFILE%\Documents\CityPulse_Beam_venv"
"%USERPROFILE%\Documents\CityPulse_Beam_venv\Scripts\python.exe" -m pip install -r Member_2_Streaming\requirements-beam.txt
"%USERPROFILE%\Documents\CityPulse_Beam_venv\Scripts\python.exe" Member_2_Streaming\beam_windows.py --output-root "%CPOUT%\baseline"
```

Use the existing Member_1_Storage_Security directory unchanged. Use a new output root to demonstrate a clean first run; the same output root resumes durable state and returns existing completed delivery summaries. All outputs remain outside the Git tree.

## Verified reference results

Using the supplied shared input, the local consumer accepted 192,497 unique events of 192,502 delivered, skipped 2 duplicates and rejected 3 invalid GPS records. Deliveries 2 and 3 each inserted zero new events. The reference run has 3,025 zone/metric/window groups; online counts total 74,947 and backfilled counts total 74,997. Eight unit tests and eight failure drill checks passed. See reports/reference_run/ for actual execution artifacts (not screenshots).
Windows execution on 30 December 2026 also passed all eight unit tests and eight failure drill checks. Apache Beam 2.79.0 completed the bounded backfill comparison: 3,025 groups and 74,997 metric events, exact equality. DirectRunner selected the local Prism backend. No live GCP services were used. See docs/member2_testing_report.md and the collected Windows execution reports.

## Handoff

See [the handoff contract](docs/member2_handoff.md). Do not commit generated SQLite state, large raw archives or full event files to Git. Do not use stream payment totals as reconciled revenue. The failure drill has an isolated synthetic recovery output; never merge it into the baseline.
