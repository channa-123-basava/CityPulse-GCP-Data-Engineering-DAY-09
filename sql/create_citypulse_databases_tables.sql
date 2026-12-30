CREATE DATABASE citypulse_raw;

CREATE DATABASE citypulse_refined;

CREATE DATABASE citypulse_mart;

SHOW DATABASES;


USE citypulse_raw;

CREATE TABLE trips (
    trip_id VARCHAR(20) PRIMARY KEY,
    booking_id VARCHAR(20),
    rider_id VARCHAR(20),
    driver_id VARCHAR(20),
    vehicle_id VARCHAR(20),
    pickup_zone VARCHAR(50),
    drop_zone VARCHAR(50),
    booking_time DATETIME,
    trip_start_time DATETIME NULL,
    trip_end_time DATETIME NULL,
    trip_status VARCHAR(30),
    booking_channel VARCHAR(50),
    estimated_fare DECIMAL(10,2)
);

CREATE TABLE vehicles (
    vehicle_id VARCHAR(20) PRIMARY KEY,
    vehicle_type VARCHAR(50),
    capacity INT,
    service_zone VARCHAR(50),
    active_flag BOOLEAN
);

CREATE TABLE drivers (
    driver_id VARCHAR(20) PRIMARY KEY,
    driver_type VARCHAR(50),
    home_zone VARCHAR(50),
    active_flag BOOLEAN
);

CREATE TABLE payments (
    payment_id VARCHAR(30) PRIMARY KEY,
    trip_id VARCHAR(20),
    payment_time DATETIME,
    amount DECIMAL(10,2),
    payment_status VARCHAR(30),
    payment_method VARCHAR(30),
    transaction_reference VARCHAR(50)
);

CREATE TABLE gps_events (
    event_id VARCHAR(40),
    trip_id VARCHAR(20),
    vehicle_id VARCHAR(20),
    event_time DATETIME,
    latitude DECIMAL(10,6),
    longitude DECIMAL(10,6),
    speed_kmph DECIMAL(8,2),
    heading DECIMAL(6,2),
    device_id VARCHAR(30)
);

CREATE TABLE service_incidents (
    incident_id VARCHAR(30) PRIMARY KEY,
    trip_id VARCHAR(20),
    incident_time DATETIME,
    incident_type VARCHAR(50),
    severity VARCHAR(20),
    resolution_status VARCHAR(30)
);

CREATE TABLE trip_events (
    event_id VARCHAR(40) PRIMARY KEY,
    trip_id VARCHAR(20),
    event_type VARCHAR(30),
    event_time DATETIME,
    source_sequence INT,
    schema_version VARCHAR(10)
);

SHOW TABLES;

SELECT USER(), CURRENT_USER();
