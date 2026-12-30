-- =============================================================================
-- Query 10: Demand and supply imbalance by service zone
-- Engine:   DuckDB (LOCAL SIMULATION of BigQuery query 10)
-- Purpose:  Compare trip demand (pickup_zone from trips) against active vehicle
--           and driver supply (service_zone / home_zone) per HANDOVER.md contract.
-- =============================================================================
WITH demand AS (
    SELECT
        COALESCE(pickup_zone, 'UNKNOWN') AS service_zone,
        COUNT(DISTINCT trip_id) AS total_trips_demand,
        SUM(CASE WHEN trip_status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed_trips,
        SUM(CASE WHEN trip_status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled_trips,
        COUNT(DISTINCT rider_id) AS unique_riders_demand
    FROM refined.trips
    GROUP BY service_zone
),
vehicle_supply AS (
    SELECT
        COALESCE(service_zone, 'UNKNOWN') AS service_zone,
        COUNT(*) AS total_vehicles,
        SUM(CASE WHEN active_flag = 1 THEN 1 ELSE 0 END) AS active_vehicles,
        SUM(CASE WHEN active_flag = 1 THEN capacity ELSE 0 END) AS active_seat_capacity
    FROM refined.vehicles
    GROUP BY service_zone
),
driver_supply AS (
    SELECT
        COALESCE(home_zone, 'UNKNOWN') AS service_zone,
        COUNT(*) AS total_drivers,
        SUM(CASE WHEN active_flag = 1 THEN 1 ELSE 0 END) AS active_drivers
    FROM refined.drivers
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
    ROUND(d.total_trips_demand * 1.0 / NULLIF(v.active_vehicles, 0), 2) AS trips_per_active_vehicle,
    ROUND(d.total_trips_demand * 1.0 / NULLIF(dr.active_drivers, 0), 2) AS trips_per_active_driver,
    ROUND(100.0 * d.cancelled_trips / NULLIF(d.total_trips_demand, 0), 2) AS cancellation_rate_pct,
    ROUND(
        (d.total_trips_demand * 1.0 / NULLIF(v.active_vehicles, 0))
        - AVG(d.total_trips_demand * 1.0 / NULLIF(v.active_vehicles, 0)) OVER (),
        2
    ) AS imbalance_vs_city_avg_trips_per_vehicle
FROM demand d
LEFT JOIN vehicle_supply v ON v.service_zone = d.service_zone
LEFT JOIN driver_supply dr ON dr.service_zone = d.service_zone
ORDER BY trips_per_active_vehicle DESC, d.service_zone;
