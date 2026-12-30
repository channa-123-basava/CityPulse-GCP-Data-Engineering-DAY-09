from datetime import datetime
from pathlib import Path
import os

import mysql.connector
import pandas as pd


BASE_DIR = Path(__file__).resolve().parent.parent
RESULTS_DIR = BASE_DIR / "results"
DIRECTORIES = {
    "raw": RESULTS_DIR / "raw_validation",
    "refined": RESULTS_DIR / "refined_validation",
    "lifecycle": RESULTS_DIR / "trip_lifecycle",
    "reconciliation": RESULTS_DIR / "payment_reconciliation",
    "analytics": RESULTS_DIR / "analytics",
    "logs": RESULTS_DIR / "execution_logs",
}

for directory in DIRECTORIES.values():
    directory.mkdir(parents=True, exist_ok=True)

DB_CONFIG = {
    "host": os.getenv("CITYPULSE_DB_HOST", "localhost"),
    "port": int(os.getenv("CITYPULSE_DB_PORT", "3306")),
    "user": os.getenv("CITYPULSE_DB_USER", "root"),
    "password": os.getenv("CITYPULSE_DB_PASSWORD", ""),
}


def connect(database):
    return mysql.connector.connect(**DB_CONFIG, database=database)


def export_query(connection, query, path):
    dataframe = pd.read_sql(query, connection)
    dataframe.to_csv(path, index=False)
    return dataframe


def write_text(path, text):
    path.write_text(text, encoding="utf-8")


def main():
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    generated = []
    log_lines = [f"Member 3 reporting started: {datetime.now().isoformat()}"]

    try:
        raw_connection = connect("citypulse_raw")
        refined_connection = connect("citypulse_refined")
        mart_connection = connect("citypulse_mart")

        raw_quality = pd.DataFrame(
            [
                ("raw_trips", "SELECT COUNT(*) FROM trips"),
                ("raw_gps_events", "SELECT COUNT(*) FROM gps_events"),
                ("raw_payments", "SELECT COUNT(*) FROM payments"),
                ("raw_drivers", "SELECT COUNT(*) FROM drivers"),
                ("raw_vehicles", "SELECT COUNT(*) FROM vehicles"),
                ("raw_service_incidents", "SELECT COUNT(*) FROM service_incidents"),
                ("raw_trip_events", "SELECT COUNT(*) FROM trip_events"),
                (
                    "duplicate_gps_event_ids",
                    "SELECT COUNT(*) FROM (SELECT event_id FROM gps_events "
                    "GROUP BY event_id HAVING COUNT(*) > 1) duplicates",
                ),
                (
                    "invalid_gps_coordinates",
                    "SELECT COUNT(*) FROM gps_events WHERE latitude IS NULL "
                    "OR longitude IS NULL OR latitude NOT BETWEEN -90 AND 90 "
                    "OR longitude NOT BETWEEN -180 AND 180",
                ),
                (
                    "orphan_payments",
                    "SELECT COUNT(*) FROM payments p LEFT JOIN trips t "
                    "ON t.trip_id=p.trip_id WHERE t.trip_id IS NULL",
                ),
            ],
            columns=["metric", "query"],
        )
        raw_quality["value"] = [
            pd.read_sql(query, raw_connection).iloc[0, 0] for query in raw_quality["query"]
        ]
        raw_quality.drop(columns=["query"]).to_csv(
            DIRECTORIES["raw"] / "raw_data_quality_report.csv", index=False
        )
        generated.append(DIRECTORIES["raw"] / "raw_data_quality_report.csv")

        raw_summary = (
            "Raw data validation summary\n"
            f"Generated: {datetime.now().isoformat()}\n"
            f"Duplicate GPS event IDs: {raw_quality.loc[raw_quality['metric']=='duplicate_gps_event_ids', 'value'].iloc[0]}\n"
            f"Invalid GPS coordinates: {raw_quality.loc[raw_quality['metric']=='invalid_gps_coordinates', 'value'].iloc[0]}\n"
            f"Orphan payments: {raw_quality.loc[raw_quality['metric']=='orphan_payments', 'value'].iloc[0]}\n"
            "Raw source tables were not modified.\n"
        )
        write_text(DIRECTORIES["raw"] / "raw_validation_summary.txt", raw_summary)
        generated.append(DIRECTORIES["raw"] / "raw_validation_summary.txt")

        count_query = """
            SELECT 'trips' table_name, COUNT(*) total_records FROM trips
            UNION ALL SELECT 'vehicles', COUNT(*) FROM vehicles
            UNION ALL SELECT 'drivers', COUNT(*) FROM drivers
            UNION ALL SELECT 'payments', COUNT(*) FROM payments
            UNION ALL SELECT 'gps_events', COUNT(*) FROM gps_events
            UNION ALL SELECT 'gps_events_rejected', COUNT(*) FROM gps_events_rejected
            UNION ALL SELECT 'gps_events_duplicate', COUNT(*) FROM gps_events_duplicate
            UNION ALL SELECT 'payments_orphaned', COUNT(*) FROM payments_orphaned
            UNION ALL SELECT 'service_incidents', COUNT(*) FROM service_incidents
            UNION ALL SELECT 'trip_events', COUNT(*) FROM trip_events
            UNION ALL SELECT 'trip_lifecycle', COUNT(*) FROM trip_lifecycle
            UNION ALL SELECT 'payment_reconciliation', COUNT(*) FROM payment_reconciliation
        """
        counts = export_query(
            refined_connection,
            count_query,
            DIRECTORIES["refined"] / "refined_table_counts.csv",
        )
        generated.append(DIRECTORIES["refined"] / "refined_table_counts.csv")

        export_query(
            refined_connection,
            "SELECT * FROM gps_events_rejected",
            DIRECTORIES["refined"] / "gps_rejected_records.csv",
        )
        export_query(
            refined_connection,
            "SELECT * FROM gps_events_duplicate",
            DIRECTORIES["refined"] / "gps_duplicate_records.csv",
        )
        export_query(
            refined_connection,
            "SELECT * FROM payments_orphaned",
            DIRECTORIES["refined"] / "orphan_payments.csv",
        )
        generated.extend(
            [
                DIRECTORIES["refined"] / "gps_rejected_records.csv",
                DIRECTORIES["refined"] / "gps_duplicate_records.csv",
                DIRECTORIES["refined"] / "orphan_payments.csv",
            ]
        )

        refined_summary = (
            "Refined data validation summary\n"
            f"Generated: {datetime.now().isoformat()}\n"
            + "\n".join(
                f"{row.table_name}: {row.total_records}"
                for row in counts.itertuples(index=False)
            )
            + "\n"
        )
        write_text(DIRECTORIES["refined"] / "refined_validation_summary.txt", refined_summary)
        generated.append(DIRECTORIES["refined"] / "refined_validation_summary.txt")

        lifecycle = export_query(
            refined_connection,
            "SELECT * FROM trip_lifecycle ORDER BY trip_id",
            DIRECTORIES["lifecycle"] / "trip_lifecycle.csv",
        )
        lifecycle_summary = (
            "Trip lifecycle validation summary\n"
            f"Generated: {datetime.now().isoformat()}\n"
            f"Lifecycle rows: {len(lifecycle)}\n"
            f"Completed lifecycle rows: {(lifecycle['lifecycle_status']=='COMPLETED').sum()}\n"
            f"Cancelled lifecycle rows: {(lifecycle['lifecycle_status']=='CANCELLED').sum()}\n"
            f"Incomplete lifecycle rows: {(lifecycle['lifecycle_status']=='INCOMPLETE_LIFECYCLE').sum()}\n"
            f"Invalid transition rows: {(lifecycle['lifecycle_status']=='INVALID_TRANSITION').sum()}\n"
        )
        write_text(DIRECTORIES["lifecycle"] / "lifecycle_validation.txt", lifecycle_summary)
        generated.extend(
            [
                DIRECTORIES["lifecycle"] / "trip_lifecycle.csv",
                DIRECTORIES["lifecycle"] / "lifecycle_validation.txt",
            ]
        )

        reconciliation = export_query(
            refined_connection,
            "SELECT * FROM payment_reconciliation ORDER BY reconciliation_id",
            DIRECTORIES["reconciliation"] / "payment_reconciliation.csv",
        )
        reconciliation_counts = reconciliation["reconciliation_status"].value_counts()
        reconciliation_summary = (
            "Payment reconciliation summary\n"
            f"Generated: {datetime.now().isoformat()}\n"
            f"Reconciliation rows: {len(reconciliation)}\n"
            + "\n".join(
                f"{status}: {count}"
                for status, count in reconciliation_counts.items()
            )
            + "\n"
        )
        write_text(
            DIRECTORIES["reconciliation"] / "reconciliation_summary.txt",
            reconciliation_summary,
        )
        generated.extend(
            [
                DIRECTORIES["reconciliation"] / "payment_reconciliation.csv",
                DIRECTORIES["reconciliation"] / "reconciliation_summary.txt",
            ]
        )

        analytics_queries = {
            "daily_trip_volume.csv": "SELECT * FROM daily_trip_volume",
            "trips_by_pickup_zone.csv": "SELECT * FROM trips_by_pickup_zone",
            "trips_by_drop_zone.csv": "SELECT * FROM trips_by_drop_zone",
            "revenue_by_date.csv": "SELECT * FROM revenue_by_date",
            "revenue_by_payment_status.csv": "SELECT * FROM revenue_by_payment_status",
            "driver_performance.csv": "SELECT * FROM driver_performance",
            "vehicle_utilization.csv": "SELECT * FROM vehicle_utilization",
            "completion_cancellation_rates.csv": "SELECT * FROM completion_cancellation_rates",
            "average_trip_duration.csv": "SELECT * FROM average_trip_duration",
            "gps_event_quality.csv": "SELECT * FROM gps_event_quality",
            "demand_by_time_window.csv": "SELECT * FROM demand_by_time_window",
            "incident_analysis.csv": "SELECT * FROM incident_analysis",
        }
        analytics_rows = []
        for filename, query in analytics_queries.items():
            dataframe = export_query(mart_connection, query, DIRECTORIES["analytics"] / filename)
            generated.append(DIRECTORIES["analytics"] / filename)
            analytics_rows.append(f"{filename}: {len(dataframe)} rows")

        analytics_summary = (
            "Analytics validation summary\n"
            f"Generated: {datetime.now().isoformat()}\n"
            + "\n".join(analytics_rows)
            + "\n"
        )
        write_text(DIRECTORIES["analytics"] / "analytics_summary.txt", analytics_summary)
        generated.append(DIRECTORIES["analytics"] / "analytics_summary.txt")

        log_lines.append(f"Reporting completed successfully: {datetime.now().isoformat()}")
    except Exception as error:
        log_lines.append(f"Reporting failed: {type(error).__name__}: {error}")
        raise
    finally:
        log_path = DIRECTORIES["logs"] / f"member3_reporting_{timestamp}.log"
        write_text(log_path, "\n".join(log_lines) + "\n")
        print(f"Execution log: {log_path}")

    print("Generated result files:")
    for path in generated:
        print(path)


if __name__ == "__main__":
    main()
