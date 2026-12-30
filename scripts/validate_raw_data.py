
import mysql.connector
import os

# MySQL database connection
DB_CONFIG = {
    "host": os.getenv("CITYPULSE_DB_HOST", "localhost"),
    "port": int(os.getenv("CITYPULSE_DB_PORT", "3306")),
    "user": os.getenv("CITYPULSE_DB_USER", "root"),
    "password": os.getenv("CITYPULSE_DB_PASSWORD", ""),
    "database": os.getenv("CITYPULSE_DB_DATABASE", "citypulse_raw")
}


def run_check(cursor, title, query):
    print(f"\n{title}")
    print("-" * 60)

    cursor.execute(query)
    results = cursor.fetchall()

    for row in results:
        print(row)


def main():
    connection = None
    cursor = None

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor()

        print("Connected to CityPulse MySQL database!")
        print("\nRAW DATA QUALITY VALIDATION")
        print("=" * 60)

        # 1. Record counts
        run_check(
            cursor,
            "1. TABLE RECORD COUNTS",
            """
            SELECT 'trips', COUNT(*) FROM trips
            UNION ALL SELECT 'gps_events', COUNT(*) FROM gps_events
            UNION ALL SELECT 'payments', COUNT(*) FROM payments
            UNION ALL SELECT 'drivers', COUNT(*) FROM drivers
            UNION ALL SELECT 'vehicles', COUNT(*) FROM vehicles
            UNION ALL SELECT 'service_incidents', COUNT(*) FROM service_incidents
            UNION ALL SELECT 'trip_events', COUNT(*) FROM trip_events
            """
        )

        # 2. Duplicate GPS event IDs
        run_check(
            cursor,
            "2. DUPLICATE GPS EVENT IDs",
            """
            SELECT event_id, COUNT(*) AS duplicate_count
            FROM gps_events
            GROUP BY event_id
            HAVING COUNT(*) > 1
            ORDER BY duplicate_count DESC
            LIMIT 20
            """
        )

        # 3. Invalid GPS coordinates
        run_check(
            cursor,
            "3. INVALID GPS COORDINATES",
            """
            SELECT COUNT(*)
            FROM gps_events
            WHERE latitude IS NULL
               OR longitude IS NULL
               OR latitude NOT BETWEEN -90 AND 90
               OR longitude NOT BETWEEN -180 AND 180
            """
        )

        # 4. Negative GPS speed
        run_check(
            cursor,
            "4. NEGATIVE GPS SPEED",
            """
            SELECT COUNT(*)
            FROM gps_events
            WHERE speed_kmph < 0
            """
        )

        # 5. Payments without matching trips
        run_check(
            cursor,
            "5. ORPHAN PAYMENT RECORDS",
            """
            SELECT COUNT(*)
            FROM payments p
            LEFT JOIN trips t ON p.trip_id = t.trip_id
            WHERE t.trip_id IS NULL
            """
        )

        # 6. GPS events without matching trips
        run_check(
            cursor,
            "6. ORPHAN GPS RECORDS",
            """
            SELECT COUNT(*)
            FROM gps_events g
            LEFT JOIN trips t ON g.trip_id = t.trip_id
            WHERE t.trip_id IS NULL
            """
        )

        # 7. Trip events without matching trips
        run_check(
            cursor,
            "7. ORPHAN TRIP EVENTS",
            """
            SELECT COUNT(*)
            FROM trip_events e
            LEFT JOIN trips t ON e.trip_id = t.trip_id
            WHERE t.trip_id IS NULL
            """
        )

        # 8. Negative payment amounts
        run_check(
            cursor,
            "8. NEGATIVE PAYMENT AMOUNTS",
            """
            SELECT COUNT(*)
            FROM payments
            WHERE amount < 0
            """
        )

        print("\n" + "=" * 60)
        print("RAW DATA VALIDATION COMPLETED!")

    except mysql.connector.Error as error:
        print("MySQL error:", error)

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()
            print("MySQL connection closed.")


if __name__ == "__main__":
    main()
