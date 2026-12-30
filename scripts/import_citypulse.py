
import csv
import mysql.connector
import os
from pathlib import Path

# =====================================
# PROJECT CONFIGURATION
# =====================================

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "CityPulse_Synthetic" / "Data"

# =====================================
# MYSQL CONFIGURATION
# =====================================

DB_CONFIG = {
    "host": os.getenv("CITYPULSE_DB_HOST", "localhost"),
    "port": int(os.getenv("CITYPULSE_DB_PORT", "3306")),
    "user": os.getenv("CITYPULSE_DB_USER", "root"),
    "password": os.getenv("CITYPULSE_DB_PASSWORD", ""),
    "database": os.getenv("CITYPULSE_DB_DATABASE", "citypulse_raw")
}

# =====================================
# CSV FILE AND TABLE MAPPING
# =====================================

FILES = {
    "trips.csv": "trips",
    "gps_events.csv": "gps_events",
    "payments.csv": "payments",
    "drivers.csv": "drivers",
    "vehicles.csv": "vehicles",
    "service_incidents.csv": "service_incidents",
    "trip_events.csv": "trip_events"
}

BATCH_SIZE = 1000


# =====================================
# IMPORT CSV DATA
# =====================================

def import_csv(cursor, connection, filename, table):

    file_path = DATA_DIR / filename

    print(f"\n========== IMPORTING {filename} ==========")

    if not file_path.exists():
        raise FileNotFoundError(
            f"Dataset not found: {file_path}"
        )

    # Read CSV file
    with open(
        file_path,
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)
        columns = reader.fieldnames

        if not columns:
            raise ValueError(f"No columns found in {filename}")

        # Check existing table columns
        cursor.execute(f"SHOW COLUMNS FROM `{table}`")
        table_columns = {
            row[0] for row in cursor.fetchall()
        }

        missing_columns = set(columns) - table_columns

        if missing_columns:
            raise ValueError(
                f"Missing columns in {table}: {missing_columns}"
            )

        # Prevent accidental duplicate imports
        cursor.execute(
            f"SELECT COUNT(*) FROM `{table}`"
        )

        existing_rows = cursor.fetchone()[0]

        if existing_rows > 0:
            print(
                f"SKIPPED: {table} already contains "
                f"{existing_rows} records."
            )
            return

        # Prepare INSERT query
        column_sql = ", ".join(
            f"`{column}`" for column in columns
        )

        placeholders = ", ".join(
            ["%s"] * len(columns)
        )

        sql = f"""
            INSERT INTO `{table}`
            ({column_sql})
            VALUES ({placeholders})
        """

        batch = []
        imported = 0

        for row in reader:

            values = []

            for column in columns:

                value = row[column]

                if value == "":
                    value = None

                elif column == "active_flag" and value is not None:
                    value = (
                        1 if value.strip().lower() in
                        ("true", "1", "yes") else 0
                    )

                values.append(value)

            batch.append(tuple(values))

            # Insert records in batches
            if len(batch) >= BATCH_SIZE:

                cursor.executemany(sql, batch)
                connection.commit()

                imported += len(batch)
                batch.clear()

                print(f"Imported: {imported} records")

        # Insert remaining records
        if batch:

            cursor.executemany(sql, batch)
            connection.commit()

            imported += len(batch)

    # Verify imported records
    cursor.execute(
        f"SELECT COUNT(*) FROM `{table}`"
    )

    total_rows = cursor.fetchone()[0]

    print(f"SUCCESS: {table}")
    print(f"Records imported: {imported}")
    print(f"Total records in table: {total_rows}")


# =====================================
# MAIN DATA LOADING FUNCTION
# =====================================

def load_citypulse_data():

    connection = None
    cursor = None

    try:

        print("\n====================================")
        print(" CITYPULSE MYSQL DATA IMPORT")
        print("====================================")

        print("\nChecking dataset folder...")

        if not DATA_DIR.exists():
            raise FileNotFoundError(
                f"Data folder not found: {DATA_DIR}"
            )

        print("Dataset folder found!")

        print("\nConnecting to MySQL...")

        connection = mysql.connector.connect(
            **DB_CONFIG
        )

        cursor = connection.cursor()

        print("MySQL connected successfully!")

        # Import all datasets
        for filename, table in FILES.items():

            import_csv(
                cursor,
                connection,
                filename,
                table
            )

        print("\n====================================")
        print(" CITYPULSE DATA IMPORT SUMMARY")
        print("====================================")

        total_records = 0

        for table in FILES.values():

            cursor.execute(
                f"SELECT COUNT(*) FROM `{table}`"
            )

            count = cursor.fetchone()[0]

            total_records += count

            print(f"{table:<22}: {count:,}")

        print("------------------------------------")
        print(f"TOTAL RECORDS: {total_records:,}")

        print("\nAll dataset imports processed!")

    except Exception as error:

        if connection and connection.is_connected():
            connection.rollback()

        print("\n========== IMPORT ERROR ==========")
        print(error)

        raise

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

        print("\nMySQL connection closed.")


# =====================================
# MAIN PROGRAM
# =====================================

if __name__ == "__main__":

    load_citypulse_data()
