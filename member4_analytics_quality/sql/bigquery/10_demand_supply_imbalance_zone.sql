-- =============================================================================
-- BigQuery Query 10 (Target SQL - NOT EXECUTED ON LIVE BIGQUERY)
-- Business Purpose: Demand (pickup_zone) vs supply (service_zone/home_zone) imbalance.
-- =============================================================================
WITH demand AS (
    SELECT
        COALESCE(pickup_zone, 'UNKNOWN') AS service_zone,
        COUNT(DISTINCT trip_id) AS total_trips_demand,
        COUNTIF(trip_status = 'COMPLETED') AS completed_trips,
        COUNTIF(trip_status = 'CANCELLED') AS cancelled_trips,
        COUNT(DISTINCT rider_id) AS unique_riders_demand
    FROM `${PROJECT_ID}.citypulse_refined.trips`
    WHERE booking_date BETWEEN @start_date AND @end_date
    GROUP BY service_zone
),
vehicle_supply AS (
    SELECT
        COALESCE(service_zone, 'UNKNOWN') AS service_zone,
        COUNT(*) AS total_vehicles,
        COUNTIF(active_flag = 1) AS active_vehicles,
        SUM(IF(active_flag = 1, capacity, 0)) AS active_seat_capacity
    FROM `${PROJECT_ID}.citypulse_refined.vehicles`
    GROUP BY service_zone
),
driver_supply AS (
    SELECT
        COALESCE(home_zone, 'UNKNOWN') AS service_zone,
        COUNT(*) AS total_drivers,
        COUNTIF(active_flag = 1) AS active_drivers
    FROM `${PROJECT_ID}.citypulse_refined.drivers`
    GROUP BY service_zone
)
SELECT
    d.service_zone,
    d.total_trips_demand,
    d.completed_trips,
    d.cancelled_trips,
    d.unique_riders_demand,
    COALESCE(v.active_vehicles, 0) AS active_vehicles_supply,
    COALESCE(v.active_seat_capacity, 0) AS active_seat_capacity,
    COALESCE(dr.active_drivers, 0) AS active_drivers_supply,
    ROUND(SAFE_DIVIDE(d.total_trips_demand, v.active_vehicles), 2) AS trips_per_active_vehicle,
    ROUND(SAFE_DIVIDE(d.total_trips_demand, dr.active_drivers), 2) AS trips_per_active_driver,
    ROUND(100.0 * SAFE_DIVIDE(d.cancelled_trips, d.total_trips_demand), 2) AS cancellation_rate_pct,
    ROUND(
        SAFE_DIVIDE(d.total_trips_demand, v.active_vehicles)
        - AVG(SAFE_DIVIDE(d.total_trips_demand, v.active_vehicles)) OVER (),
        2
    ) AS imbalance_vs_city_avg_trips_per_vehicle
FROM demand d
LEFT JOIN vehicle_supply v ON v.service_zone = d.service_zone
LEFT JOIN driver_supply dr ON dr.service_zone = d.service_zone
ORDER BY trips_per_active_vehicle DESC, d.service_zone;
