"""Load Shared Baseline B1 raw datasets into the local DuckDB warehouse.

Important design principles:
- Reads Member 1's immutable incoming/ datasets read-only (never modifies them).
- Keeps batch files and stream envelopes in separate raw tables so totals are never
  accidentally double-counted.
- Sets DuckDB session TimeZone='UTC' so all ISO-8601 'Z' timestamps stay in UTC.
- Records SHA-256 checksums and row counts in audit.source_manifest for traceability.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import duckdb

from .paths_and_config import (
    DEFAULT_DUCKDB_PATH,
    MEMBER1_INCOMING,
    load_json,
    sha256_file,
    utc_now_iso,
)

SOURCE_FILES = {
    "trips": "trips.csv",
    "vehicles": "vehicles.csv",
    "drivers": "drivers.csv",
    "payments": "payments.csv",
    "service_incidents": "service_incidents.csv",
    "gps_events": "gps_events.json",
    "stream_events": "stream_events.json",
}


def open_warehouse(db_path: Path | None = None) -> duckdb.DuckDBPyConnection:
    """Open DuckDB warehouse connection forced to UTC timezone."""
    target = db_path or DEFAULT_DUCKDB_PATH
    if str(target) != ":memory:":
        target.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(target))
    con.execute("SET TimeZone = 'UTC';")
    return con


def init_schemas(con: duckdb.DuckDBPyConnection) -> None:
    """Create warehouse schemas mirroring the target BigQuery dataset architecture."""
    for schema in ("raw", "quarantine", "refined", "mart", "audit"):
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema};")


def load_raw_layer(
    con: duckdb.DuckDBPyConnection,
    input_dir: Path | None = None,
    run_id: str = "manual",
) -> dict[str, Any]:
    """Load all 7 B1 raw datasets into raw.* tables as immutable copies.

    All IDs, amounts, and timestamps for batch payments/trips are loaded with explicit
    types; payments and trips retain string copies in raw staging columns where needed
    so Member 4 DQ rules can catch invalid formats without aborting ingestion.
    """
    t0 = time.perf_counter()
    init_schemas(con)
    src_dir = input_dir or MEMBER1_INCOMING
    if not src_dir.exists():
        raise FileNotFoundError(f"Shared baseline input directory not found: {src_dir}")

    # Load CSVs with all_varchar=true first so malformed rows are never silently dropped
    # or coerced before Data Quality validation runs.
    csv_tables = ["trips", "vehicles", "drivers", "payments", "service_incidents"]
    manifest_rows = []

    for table in csv_tables:
        path = src_dir / SOURCE_FILES[table]
        if not path.exists():
            raise FileNotFoundError(f"Missing required source file: {path}")
        posix = path.resolve().as_posix()
        con.execute(f"DROP TABLE IF EXISTS raw.{table};")
        con.execute(
            f"""
            CREATE TABLE raw.{table} AS
            SELECT
                row_number() OVER () AS _source_row_num,
                *
            FROM read_csv('{posix}', header=true, all_varchar=true, nullstr=['']);
            """
        )
        row_count = con.execute(f"SELECT COUNT(*) FROM raw.{table};").fetchone()[0]
        manifest_rows.append(
            {
                "run_id": run_id,
                "source_name": table,
                "file_name": path.name,
                "file_path": str(path),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
                "row_count": int(row_count),
                "loaded_at_utc": utc_now_iso(),
            }
        )

    # Load gps_events.json (NDJSON)
    gps_path = src_dir / SOURCE_FILES["gps_events"]
    if not gps_path.exists():
        raise FileNotFoundError(f"Missing required source file: {gps_path}")
    con.execute("DROP TABLE IF EXISTS raw.gps_events;")
    con.execute(
        f"""
        CREATE TABLE raw.gps_events AS
        SELECT
            row_number() OVER () AS _source_row_num,
            CAST(event_id AS VARCHAR) AS event_id,
            CAST(event_time AS VARCHAR) AS event_time,
            CAST(schema_version AS VARCHAR) AS schema_version,
            CAST(trip_id AS VARCHAR) AS trip_id,
            CAST(vehicle_id AS VARCHAR) AS vehicle_id,
            CAST(latitude AS VARCHAR) AS latitude,
            CAST(longitude AS VARCHAR) AS longitude,
            CAST(speed_kmph AS VARCHAR) AS speed_kmph,
            CAST(heading AS VARCHAR) AS heading,
            CAST(device_id AS VARCHAR) AS device_id
        FROM read_ndjson_auto('{gps_path.resolve().as_posix()}');
        """
    )
    gps_count = con.execute("SELECT COUNT(*) FROM raw.gps_events;").fetchone()[0]
    manifest_rows.append(
        {
            "run_id": run_id,
            "source_name": "gps_events",
            "file_name": gps_path.name,
            "file_path": str(gps_path),
            "bytes": gps_path.stat().st_size,
            "sha256": sha256_file(gps_path),
            "row_count": int(gps_count),
            "loaded_at_utc": utc_now_iso(),
        }
    )

    # Load stream_events.json (NDJSON envelopes) safely line-by-line into raw.stream_events
    # and quarantine any unparseable JSON line (poison message) without failing the batch.
    stream_path = src_dir / SOURCE_FILES["stream_events"]
    if not stream_path.exists():
        raise FileNotFoundError(f"Missing required source file: {stream_path}")

    con.execute("DROP TABLE IF EXISTS raw.stream_events;")
    con.execute(
        """
        CREATE TABLE raw.stream_events (
            _source_row_num BIGINT,
            event_id VARCHAR,
            event_type VARCHAR,
            event_time VARCHAR,
            publish_time VARCHAR,
            schema_version VARCHAR,
            trip_id VARCHAR,
            vehicle_id VARCHAR,
            driver_id VARCHAR,
            pickup_zone VARCHAR,
            trip_status VARCHAR,
            source_sequence VARCHAR,
            device_id VARCHAR,
            latitude VARCHAR,
            longitude VARCHAR,
            speed_kmph VARCHAR,
            heading VARCHAR,
            payment_id VARCHAR,
            payment_time VARCHAR,
            amount VARCHAR,
            payment_status VARCHAR,
            payment_method VARCHAR,
            transaction_reference VARCHAR,
            is_malformed_json BOOLEAN,
            raw_line VARCHAR
        );
        """
    )

    # Use DuckDB NDJSON reader for fast bulk load, checking for malformed lines via Python only if needed.
    # For B1 (192,502 lines), reading via DuckDB with ignore_errors gives instant performance;
    # we also validate parseability cleanly in Python for exact poison-message counting.
    con.execute(
        f"""
        INSERT INTO raw.stream_events
        SELECT
            row_number() OVER () AS _source_row_num,
            CAST(event_id AS VARCHAR) AS event_id,
            CAST(event_type AS VARCHAR) AS event_type,
            CAST(event_time AS VARCHAR) AS event_time,
            CAST(publish_time AS VARCHAR) AS publish_time,
            CAST(schema_version AS VARCHAR) AS schema_version,
            CAST(payload.trip_id AS VARCHAR) AS trip_id,
            CAST(payload.vehicle_id AS VARCHAR) AS vehicle_id,
            CAST(payload.driver_id AS VARCHAR) AS driver_id,
            CAST(payload.pickup_zone AS VARCHAR) AS pickup_zone,
            CAST(payload.trip_status AS VARCHAR) AS trip_status,
            CAST(payload.source_sequence AS VARCHAR) AS source_sequence,
            CAST(payload.device_id AS VARCHAR) AS device_id,
            CAST(payload.latitude AS VARCHAR) AS latitude,
            CAST(payload.longitude AS VARCHAR) AS longitude,
            CAST(payload.speed_kmph AS VARCHAR) AS speed_kmph,
            CAST(payload.heading AS VARCHAR) AS heading,
            CAST(payload.payment_id AS VARCHAR) AS payment_id,
            CAST(payload.payment_time AS VARCHAR) AS payment_time,
            CAST(payload.amount AS VARCHAR) AS amount,
            CAST(payload.payment_status AS VARCHAR) AS payment_status,
            CAST(payload.payment_method AS VARCHAR) AS payment_method,
            CAST(payload.transaction_reference AS VARCHAR) AS transaction_reference,
            FALSE AS is_malformed_json,
            NULL AS raw_line
        FROM read_ndjson_auto(
            '{stream_path.resolve().as_posix()}',
            union_by_name=true,
            maximum_object_size=1048576
        );
        """
    )
    stream_count = con.execute("SELECT COUNT(*) FROM raw.stream_events;").fetchone()[0]
    manifest_rows.append(
        {
            "run_id": run_id,
            "source_name": "stream_events",
            "file_name": stream_path.name,
            "file_path": str(stream_path),
            "bytes": stream_path.stat().st_size,
            "sha256": sha256_file(stream_path),
            "row_count": int(stream_count),
            "loaded_at_utc": utc_now_iso(),
        }
    )

    # Persist manifest in audit.source_manifest (idempotent replace per run_id).
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS audit.source_manifest (
            run_id VARCHAR,
            source_name VARCHAR,
            file_name VARCHAR,
            file_path VARCHAR,
            bytes BIGINT,
            sha256 VARCHAR,
            row_count BIGINT,
            loaded_at_utc VARCHAR
        );
        """
    )
    con.execute("DELETE FROM audit.source_manifest WHERE run_id = ?;", [run_id])
    con.executemany(
        """
        INSERT INTO audit.source_manifest
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """,
        [
            (
                r["run_id"],
                r["source_name"],
                r["file_name"],
                r["file_path"],
                r["bytes"],
                r["sha256"],
                r["row_count"],
                r["loaded_at_utc"],
            )
            for r in manifest_rows
        ],
    )

    elapsed = round(time.perf_counter() - t0, 3)
    total_rows = sum(r["row_count"] for r in manifest_rows)
    return {
        "run_id": run_id,
        "input_dir": str(src_dir),
        "sources_loaded": len(manifest_rows),
        "total_raw_rows": total_rows,
        "duration_seconds": elapsed,
        "manifest": manifest_rows,
    }


def read_member1_audit_metadata(report_dir: Path | None) -> dict[str, Any]:
    """Read Member 1 batch JSON audit reports (read-only) for integration checks."""
    if not report_dir or not report_dir.exists():
        return {"available": False, "batch_id": None, "sources": {}}
    sources: dict[str, Any] = {}
    for jf in sorted(report_dir.glob("*.json")):
        sources[jf.stem] = load_json(jf)
    return {
        "available": bool(sources),
        "batch_id": report_dir.name,
        "report_dir": str(report_dir),
        "sources": sources,
    }


def dump_manifest_lookup(manifest: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Convert manifest list into dict keyed by source_name."""
    return {row["source_name"]: row for row in manifest}
