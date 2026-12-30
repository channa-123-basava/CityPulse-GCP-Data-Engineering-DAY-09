-- =============================================================================
-- Query 04: Vehicle utilisation by vehicle type and service zone
-- Engine:   DuckDB (LOCAL SIMULATION of BigQuery query 04)
-- Purpose:  Measure fleet productivity combining trips, completed hours, and
--           clean deduplicated GPS activity without join fan-out double counting.
-- Note:     Aggregates trips and GPS separately BEFORE joining to vehicles.
-- =============================================================================
WITH trip_agg AS (
    SELECT
        vehicle_id,
        COUNT(*) AS total_trips,
        SUM(CASE WHEN trip_status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed_trips,
        SUM(CASE WHEN trip_status = 'COMPLETED' THEN COALESCE(trip_duration_seconds, 0) ELSE 0 END) / 3600.0 AS active_hours,
        SUM(CASE WHEN trip_status = 'COMPLETED' THEN COALESCE(expected_fare, 0) ELSE 0 END) AS expected_fare_inr
    FROM refined.trips
    GROUP BY vehicle_id
),
gps_agg AS (
    SELECT
        vehicle_id,
        COUNT(*) AS clean_gps_events,
        AVG(speed_kmph) AS avg_speed_kmph
    FROM refined.gps_events
    GROUP BY vehicle_id
)
SELECT
    v.vehicle_type,
    v.service_zone,
    COUNT(v.vehicle_id) AS fleet_vehicles,
    SUM(COALESCE(t.total_trips, 0)) AS total_trips,
    SUM(COALESCE(t.completed_trips, 0)) AS completed_trips,
    ROUND(SUM(COALESCE(t.completed_trips, 0)) * 1.0 / NULLIF(COUNT(v.vehicle_id), 0), 2) AS avg_completed_trips_per_vehicle,
    ROUND(SUM(COALESCE(t.active_hours, 0)), 2) AS total_active_hours,
    ROUND(SUM(COALESCE(t.active_hours, 0)) / NULLIF(COUNT(v.vehicle_id), 0), 2) AS avg_active_hours_per_vehicle,
    SUM(COALESCE(g.clean_gps_events, 0)) AS clean_gps_events,
    ROUND(AVG(g.avg_speed_kmph), 2) AS avg_gps_speed_kmph,
    CAST(SUM(COALESCE(t.expected_fare_inr, 0)) AS DECIMAL(14,2)) AS expected_fare_inr
FROM refined.vehicles v
LEFT JOIN trip_agg t ON t.vehicle_id = v.vehicle_id
LEFT JOIN gps_agg g ON g.vehicle_id = v.vehicle_id
GROUP BY v.vehicle_type, v.service_zone
ORDER BY v.service_zone, v.vehicle_type;
