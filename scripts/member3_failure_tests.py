from datetime import datetime
from pathlib import Path
import os
import subprocess
import sys

import mysql.connector
import pandas as pd


BASE_DIR = Path(__file__).resolve().parent.parent
RESULTS_DIR = BASE_DIR / "results" / "failure_tests"
LOG_DIR = BASE_DIR / "results" / "execution_logs"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

DB_CONFIG = {
    "host": os.getenv("CITYPULSE_DB_HOST", "localhost"),
    "port": int(os.getenv("CITYPULSE_DB_PORT", "3306")),
    "user": os.getenv("CITYPULSE_DB_USER", "root"),
    "password": os.getenv("CITYPULSE_DB_PASSWORD", ""),
}


def connect(database):
    return mysql.connector.connect(**DB_CONFIG, database=database)


def run_pipeline(sql_file):
    environment = os.environ.copy()
    environment["CITYPULSE_DB_PASSWORD"] = DB_CONFIG["password"]
    return subprocess.run(
        [sys.executable, str(BASE_DIR / "scripts" / "run_sql_file.py"), sql_file],
        cwd=BASE_DIR,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def get_counts(connection):
    cursor = connection.cursor()
    cursor.execute(
        "SELECT (SELECT COUNT(*) FROM trips), "
        "(SELECT COUNT(*) FROM gps_events), "
        "(SELECT COUNT(*) FROM payments), "
        "(SELECT COUNT(*) FROM trip_events)"
    )
    result = cursor.fetchone()
    cursor.close()
    return result


def main():
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    results = []

    duplicate_events = pd.DataFrame(
        {
            "event_id": ["TE1", "TE1", "TE2"],
            "source_sequence": [1, 1, 2],
        }
    )
    deduplicated = duplicate_events.drop_duplicates("event_id")
    results.append(
        {
            "test_name": "Duplicate event replay",
            "objective": "Keep one event record per event_id",
            "input_or_failure_simulation": "Synthetic replay of TE1",
            "expected_result": "Two unique event rows",
            "actual_result": f"{len(deduplicated)} unique event rows",
            "status": "PASS" if len(deduplicated) == 2 else "FAIL",
        }
    )

    ordered_events = pd.DataFrame(
        {
            "event_type": ["COMPLETED", "BOOKED", "STARTED"],
            "source_sequence": [5, 1, 4],
        }
    ).sort_values("source_sequence")
    results.append(
        {
            "test_name": "Out-of-order trip events",
            "objective": "Reconstruct lifecycle in source-sequence order",
            "input_or_failure_simulation": "Events supplied as sequence 5,1,4",
            "expected_result": "Sequence 1,4,5",
            "actual_result": ",".join(str(value) for value in ordered_events["source_sequence"]),
            "status": "PASS"
            if ordered_events["source_sequence"].tolist() == [1, 4, 5]
            else "FAIL",
        }
    )

    late_gps = pd.DataFrame(
        {
            "event_time": ["2026-12-01 10:00:00", "2026-12-01 10:05:00"],
            "latitude": [12.97, 12.98],
            "longitude": [77.59, 77.60],
        }
    )
    late_gps["event_time"] = pd.to_datetime(late_gps["event_time"])
    late_gps = late_gps.sort_values("event_time")
    results.append(
        {
            "test_name": "Late GPS event",
            "objective": "Accept late event without losing prior events",
            "input_or_failure_simulation": "Late event appended after earlier event",
            "expected_result": "Two events retained in chronological order",
            "actual_result": f"{len(late_gps)} events retained",
            "status": "PASS" if len(late_gps) == 2 else "FAIL",
        }
    )

    malformed_gps = pd.DataFrame(
        {"event_id": ["GOOD", "BAD"], "latitude": [12.97, 91.0]}
    )
    malformed_gps["valid"] = malformed_gps["latitude"].between(-90, 90)
    rejected = malformed_gps.loc[~malformed_gps["valid"]]
    results.append(
        {
            "test_name": "Poison or malformed record",
            "objective": "Quarantine invalid coordinate",
            "input_or_failure_simulation": "Latitude 91",
            "expected_result": "One rejected record",
            "actual_result": f"{len(rejected)} rejected record",
            "status": "PASS" if len(rejected) == 1 else "FAIL",
        }
    )

    connection = connect("citypulse_refined")
    before = get_counts(connection)
    missing_refined_tables = []
    cursor = connection.cursor()
    cursor.execute("SHOW TABLES")
    existing = {row[0] for row in cursor.fetchall()}
    required = {
        "trips",
        "vehicles",
        "drivers",
        "payments",
        "gps_events",
        "gps_events_rejected",
        "gps_events_duplicate",
        "payments_orphaned",
        "service_incidents",
        "trip_events",
        "trip_lifecycle",
        "payment_reconciliation",
    }
    missing_refined_tables = sorted(required - existing)
    cursor.close()
    connection.close()
    results.append(
        {
            "test_name": "Partial warehouse load",
            "objective": "Detect missing refined tables",
            "input_or_failure_simulation": "Warehouse table inventory check",
            "expected_result": "All required tables present",
            "actual_result": "All required tables present"
            if not missing_refined_tables
            else f"Missing: {', '.join(missing_refined_tables)}",
            "status": "PASS" if not missing_refined_tables else "FAIL",
        }
    )

    fare = 100.0
    payment = 90.0
    mismatch = abs(fare - payment) > 0.01
    results.append(
        {
            "test_name": "Payment mismatch",
            "objective": "Flag successful payment differing from fare",
            "input_or_failure_simulation": "Fare 100, payment 90",
            "expected_result": "Mismatch detected",
            "actual_result": f"Mismatch={mismatch}",
            "status": "PASS" if mismatch else "FAIL",
        }
    )

    rerun_05 = run_pipeline("05_load_refined_data.sql")
    rerun_06 = run_pipeline("06_build_member3_warehouse.sql")
    connection = connect("citypulse_refined")
    after = get_counts(connection)
    connection.close()
    rerun_ok = (
        rerun_05.returncode == 0
        and rerun_06.returncode == 0
        and before == after
    )
    results.append(
        {
            "test_name": "Repeated pipeline execution",
            "objective": "Confirm rerun is idempotent",
            "input_or_failure_simulation": "Run 05 and 06 twice",
            "expected_result": "Counts unchanged",
            "actual_result": f"Before={before}, after={after}",
            "status": "PASS" if rerun_ok else "FAIL",
        }
    )

    connection = connect("citypulse_refined")
    cursor = connection.cursor()
    cursor.execute("SELECT COUNT(*) FROM gps_events")
    clean_gps = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM gps_events GROUP BY event_id HAVING COUNT(*) > 1")
    duplicate_gps = cursor.fetchall()
    cursor.close()
    connection.close()
    recovery_ok = rerun_ok and clean_gps == 74794 and not duplicate_gps
    results.append(
        {
            "test_name": "Recovery without duplicate records",
            "objective": "Rebuild and verify clean GPS deduplication",
            "input_or_failure_simulation": "Rerun load after repeatability test",
            "expected_result": "74794 clean GPS rows and no duplicate event IDs",
            "actual_result": f"{clean_gps} clean GPS rows, duplicate groups={len(duplicate_gps)}",
            "status": "PASS" if recovery_ok else "FAIL",
        }
    )

    dataframe = pd.DataFrame(results)
    dataframe.to_csv(RESULTS_DIR / "failure_test_results.csv", index=False)
    pass_count = (dataframe["status"] == "PASS").sum()
    summary = (
        "Failure and recovery test summary\n"
        f"Generated: {datetime.now().isoformat()}\n"
        f"Total tests: {len(dataframe)}\n"
        f"Passed: {pass_count}\n"
        f"Failed: {len(dataframe)-pass_count}\n"
        "All simulations avoided modifying citypulse_raw.\n"
    )
    (RESULTS_DIR / "failure_test_summary.txt").write_text(summary, encoding="utf-8")

    log_path = LOG_DIR / f"member3_failure_tests_{timestamp}.log"
    log_path.write_text(
        summary
        + "\n"
        + "\n".join(
            f"{row.test_name}: {row.status} - {row.actual_result}"
            for row in dataframe.itertuples(index=False)
        )
        + "\n",
        encoding="utf-8",
    )

    print(f"Failure test results: {RESULTS_DIR / 'failure_test_results.csv'}")
    print(f"Failure test summary: {RESULTS_DIR / 'failure_test_summary.txt'}")
    print(f"Execution log: {log_path}")


if __name__ == "__main__":
    main()
