-- =============================================================================
-- BigQuery Query 04 (Target SQL - NOT EXECUTED ON LIVE BIGQUERY)
-- Business Purpose: Vehicle utilisation by vehicle type and service zone.
-- Anti-Fan-Out:     Trips and GPS aggregated independently before joining vehicles.
-- =============================================================================
WITH trip_agg AS (
    SELECT
        vehicle_id,
        COUNT(*) AS total_trips,
        COUNTIF(trip_status = 'COMPLETED') AS completed_trips,
        SUM(IF(trip_status = 'COMPLETED', TIMESTAMP_DIFF(trip_end_time, trip_start_time, SECOND), 0)) / 3600.0 AS active_hours,
        SUM(IF(trip_status = 'COMPLETED', COALESCE(expected_fare, 0), 0)) AS expected_fare_inr
    FROM `${PROJECT_ID}.citypulse_refined.trips`
    WHERE booking_date BETWEEN @start_date AND @end_date
    GROUP BY vehicle_id
),
gps_agg AS (
    SELECT
        vehicle_id,
        COUNT(*) AS clean_gps_events,
        AVG(speed_kmph) AS avg_speed_kmph
    FROM `${PROJECT_ID}.citypulse_refined.gps_events`
    WHERE event_date BETWEEN @start_date AND @end_date
    GROUP BY vehicle_id
)
SELECT
    v.vehicle_type,
    v.service_zone,
    COUNT(v.vehicle_id) AS fleet_vehicles,
    SUM(COALESCE(t.total_trips, 0)) AS total_trips,
    SUM(COALESCE(t.completed_trips, 0)) AS completed_trips,
    ROUND(SAFE_DIVIDE(SUM(COALESCE(t.completed_trips, 0)), COUNT(v.vehicle_id)), 2) AS avg_completed_trips_per_vehicle,
    ROUND(SUM(COALESCE(t.active_hours, 0)), 2) AS total_active_hours,
    ROUND(SAFE_DIVIDE(SUM(COALESCE(t.active_hours, 0)), COUNT(v.vehicle_id)), 2) AS avg_active_hours_per_vehicle,
    SUM(COALESCE(g.clean_gps_events, 0)) AS clean_gps_events,
    ROUND(AVG(g.avg_speed_kmph), 2) AS avg_gps_speed_kmph,
    SUM(COALESCE(t.expected_fare_inr, 0)) AS expected_fare_inr
FROM `${PROJECT_ID}.citypulse_refined.vehicles` v
LEFT JOIN trip_agg t ON t.vehicle_id = v.vehicle_id
LEFT JOIN gps_agg g ON g.vehicle_id = v.vehicle_id
GROUP BY v.vehicle_type, v.service_zone
ORDER BY v.service_zone, v.vehicle_type;
