"""Mission F: Execute and validate all 11 analytical SQL queries on the local warehouse.

Important honesty note:
- BigQuery is NOT deployed in this local environment.
- DuckDB executes the local SQL equivalents under sql/local_duckdb/01..11_*.sql.
- Matching BigQuery Standard SQL queries live under sql/bigquery/01..11_*.sql.
- Outputs are explicitly tagged EXECUTION_ENGINE='DUCKDB_LOCAL_SIMULATION' (not deployed BigQuery).
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from .paths_and_config import M4_ANALYTICS_OUT, M4_SQL_BQ_DIR, M4_SQL_DUCKDB_DIR, utc_now_iso

QUERY_CATALOG = [
    ("01_trips_demand_5min_zone", "Trips and booking demand by service zone and 5-minute UTC interval"),
    ("02_avg_pickup_wait_time_zone", "Average pickup waiting time by service zone"),
    ("03_avg_trip_duration_zone", "Average trip duration by service zone"),
    ("04_vehicle_utilisation_type_zone", "Vehicle utilisation by vehicle type and service zone"),
    ("05_cancellation_rate_channel_zone_stage", "Cancellation rate by booking channel, zone and lifecycle stage"),
    ("06_driver_activity_daily_shift", "Driver activity and completed trips by day and shift"),
    ("07_payment_reconciliation_net_revenue", "Payment reconciliation and net revenue by day and service zone"),
    ("08_gps_freshness_late_arrival", "GPS event freshness and late-arrival distribution"),
    ("09_incident_severity_resolution_zone", "Incident severity and resolution time by service zone"),
    ("10_demand_supply_imbalance_zone", "Demand and supply imbalance by service zone"),
    ("11_operational_dq_pipeline_freshness", "Operational data-quality and pipeline-freshness scorecard"),
]


def run_analytics_queries(
    con: duckdb.DuckDBPyConnection,
    out_dir: Path | None = None,
    only_query_id: str | None = None,
) -> dict[str, Any]:
    """Run all (or one) local DuckDB analytical queries, validate totals, and export CSVs."""
    target_dir = out_dir or M4_ANALYTICS_OUT
    target_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    t_all = time.perf_counter()

    # Cross-check totals from refined layer for reconciliation validation.
    ref_trips = con.execute("SELECT COUNT(*) FROM refined.trips;").fetchone()[0]
    ref_completed = con.execute("SELECT COUNT(*) FROM refined.trips WHERE trip_status = 'COMPLETED';").fetchone()[0]
    ref_cancelled = con.execute("SELECT COUNT(*) FROM refined.trips WHERE trip_status = 'CANCELLED';").fetchone()[0]
    ref_expected_fare = float(
        con.execute("SELECT SUM(expected_fare) FROM refined.trips WHERE trip_status = 'COMPLETED';").fetchone()[0]
    )
    ref_valid_pay = float(con.execute("SELECT SUM(amount) FROM refined.payments;").fetchone()[0])

    for stem, title in QUERY_CATALOG:
        if only_query_id and not stem.startswith(only_query_id):
            continue
        sql_path = M4_SQL_DUCKDB_DIR / f"{stem}.sql"
        bq_path = M4_SQL_BQ_DIR / f"{stem}.sql"
        if not sql_path.exists():
            raise FileNotFoundError(f"Missing DuckDB analytical SQL file: {sql_path}")

        sql_text = sql_path.read_text(encoding="utf-8")
        t0 = time.perf_counter()
        df: pd.DataFrame = con.execute(sql_text).fetchdf()
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

        csv_path = target_dir / f"{stem}.csv"
        df.to_csv(csv_path, index=False)

        validation_check = _validate_query_output(
            stem,
            df,
            ref_trips=ref_trips,
            ref_completed=ref_completed,
            ref_cancelled=ref_cancelled,
            ref_expected_fare=ref_expected_fare,
            ref_valid_pay=ref_valid_pay,
        )

        # Also materialize query output as a mart view for analytics role inspection
        view_name = f"mart.q{stem}"
        con.execute(f"DROP VIEW IF EXISTS {view_name};")
        con.execute(f"CREATE VIEW {view_name} AS {sql_text.strip().rstrip(';')};")

        results.append(
            {
                "query_id": stem[:2],
                "name": stem,
                "title": title,
                "execution_engine": "DUCKDB_LOCAL_SIMULATION",
                "bigquery_sql_file": bq_path.relative_to(bq_path.parents[3]).as_posix() if bq_path.exists() else None,
                "duckdb_sql_file": sql_path.relative_to(sql_path.parents[3]).as_posix(),
                "output_csv": csv_path.name,
                "row_count": int(len(df)),
                "column_count": int(len(df.columns)),
                "columns": list(df.columns),
                "execution_ms": elapsed_ms,
                "validation": validation_check,
            }
        )

    all_valid = all(r["validation"]["passed"] for r in results)
    summary = {
        "execution_engine": "DUCKDB_LOCAL_SIMULATION",
        "bigquery_deployed": False,
        "generated_at_utc": utc_now_iso(),
        "total_queries_executed": len(results),
        "all_validations_passed": all_valid,
        "total_duration_seconds": round(time.perf_counter() - t_all, 3),
        "reference_totals": {
            "refined_trips": int(ref_trips),
            "refined_completed_trips": int(ref_completed),
            "refined_cancelled_trips": int(ref_cancelled),
            "refined_completed_expected_fare_inr": round(ref_expected_fare, 2),
            "refined_valid_payment_inr": round(ref_valid_pay, 2),
        },
        "queries": results,
    }
    return summary


def _validate_query_output(
    stem: str,
    df: pd.DataFrame,
    *,
    ref_trips: int,
    ref_completed: int,
    ref_cancelled: int,
    ref_expected_fare: float,
    ref_valid_pay: float,
) -> dict[str, Any]:
    """Validate analytical query output against refined-layer control totals (no double counting)."""
    if df.empty:
        return {"passed": False, "check": "non_empty", "detail": "Query returned 0 rows"}

    if stem == "01_trips_demand_5min_zone":
        got = int(df["total_trips"].sum())
        return {
            "passed": got == ref_trips,
            "check": "sum(total_trips) == refined.trips",
            "expected": ref_trips,
            "actual": got,
        }
    if stem == "02_avg_pickup_wait_time_zone":
        got = int(df["completed_trips"].sum())
        return {
            "passed": got == ref_completed,
            "check": "sum(completed_trips) == refined completed",
            "expected": ref_completed,
            "actual": got,
        }
    if stem == "03_avg_trip_duration_zone":
        got = int(df["completed_trips"].sum())
        return {
            "passed": got == ref_completed,
            "check": "sum(completed_trips) == refined completed",
            "expected": ref_completed,
            "actual": got,
        }
    if stem == "04_vehicle_utilisation_type_zone":
        got = int(df["total_trips"].sum())
        return {
            "passed": got == ref_trips,
            "check": "sum(total_trips) == refined.trips",
            "expected": ref_trips,
            "actual": got,
        }
    if stem == "05_cancellation_rate_channel_zone_stage":
        got_c = int(df["cancelled_trips"].sum())
        return {
            "passed": got_c == ref_cancelled,
            "check": "sum(cancelled_trips) == refined cancelled",
            "expected": ref_cancelled,
            "actual": got_c,
        }
    if stem == "06_driver_activity_daily_shift":
        got = int(df["trips_assigned"].sum())
        return {
            "passed": got == ref_trips,
            "check": "sum(trips_assigned) == refined.trips",
            "expected": ref_trips,
            "actual": got,
        }
    if stem == "07_payment_reconciliation_net_revenue":
        got_exp = round(float(df["expected_fare_inr"].sum()), 2)
        got_col = round(float(df["collected_valid_revenue_inr"].sum()), 2)
        ok = (abs(got_exp - round(ref_expected_fare, 2)) < 0.01) and (abs(got_col - round(ref_valid_pay, 2)) < 0.01)
        return {
            "passed": ok,
            "check": "expected_fare & valid_revenue match refined layer",
            "expected": {"expected_fare_inr": round(ref_expected_fare, 2), "collected_valid_revenue_inr": round(ref_valid_pay, 2)},
            "actual": {"expected_fare_inr": got_exp, "collected_valid_revenue_inr": got_col},
        }
    if stem == "08_gps_freshness_late_arrival":
        got = int(df["unique_gps_events"].sum())
        return {
            "passed": got > 0,
            "check": "unique_gps_events > 0",
            "expected": "> 0",
            "actual": got,
        }
    if stem == "09_incident_severity_resolution_zone":
        got = int(df["incident_count"].sum())
        return {
            "passed": got == 2000,
            "check": "sum(incident_count) == 2000 B1 incidents",
            "expected": 2000,
            "actual": got,
        }
    if stem == "10_demand_supply_imbalance_zone":
        got = int(df["total_trips_demand"].sum())
        return {
            "passed": got == ref_trips,
            "check": "sum(total_trips_demand) == refined.trips",
            "expected": ref_trips,
            "actual": got,
        }
    if stem == "11_operational_dq_pipeline_freshness":
        return {
            "passed": len(df) >= 10,
            "check": "scorecard includes >= 10 DQ rules",
            "expected": ">= 10",
            "actual": int(len(df)),
        }
    return {"passed": True, "check": "non_empty", "actual": int(len(df))}
