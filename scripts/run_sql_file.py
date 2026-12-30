
from pathlib import Path
import sys
import mysql.connector
import os
from datetime import datetime

# Project folders
BASE_DIR = Path(__file__).resolve().parent.parent
SQL_DIR = BASE_DIR / "sql"

# Select SQL file from command-line argument
# Default file: 03_investigate_data_quality_issues.sql
SQL_FILENAME = (
    sys.argv[1]
    if len(sys.argv) > 1
    else "03_investigate_data_quality_issues.sql"
)

SQL_FILE = SQL_DIR / SQL_FILENAME
RESULTS_LOG_DIR = BASE_DIR / "results" / "execution_logs"
RESULTS_LOG_DIR.mkdir(parents=True, exist_ok=True)
EXECUTION_TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
EXECUTION_LOG = RESULTS_LOG_DIR / (
    f"sql_{SQL_FILE.stem}_{EXECUTION_TIMESTAMP}.log"
)

# MySQL connection
DB_CONFIG = {
    "host": os.getenv("CITYPULSE_DB_HOST", "localhost"),
    "port": int(os.getenv("CITYPULSE_DB_PORT", "3306")),
    "user": os.getenv("CITYPULSE_DB_USER", "root"),
    "password": os.getenv("CITYPULSE_DB_PASSWORD", ""),
    "database": os.getenv("CITYPULSE_DB_DATABASE", "citypulse_raw")
}


def split_sql_statements(sql_content):
    """Split SQL on semicolons outside comments and quoted values."""
    statements = []
    buffer = []
    index = 0
    length = len(sql_content)
    block_comment = False
    line_comment = False
    quote = None

    while index < length:
        char = sql_content[index]
        next_char = sql_content[index + 1] if index + 1 < length else ""

        if line_comment:
            buffer.append(char)
            if char in "\r\n":
                line_comment = False
            index += 1
            continue

        if block_comment:
            buffer.append(char)
            if char == "*" and next_char == "/":
                buffer.append(next_char)
                index += 2
                block_comment = False
                continue
            index += 1
            continue

        if quote:
            buffer.append(char)
            if char == "\\":
                if next_char:
                    buffer.append(next_char)
                    index += 2
                    continue
            elif char == quote:
                if next_char == quote:
                    buffer.append(next_char)
                    index += 2
                    continue
                quote = None
            index += 1
            continue

        if char == "-" and next_char == "-":
            line_comment = True
            buffer.append(char)
            buffer.append(next_char)
            index += 2
            continue

        if char == "#":
            line_comment = True
            buffer.append(char)
            index += 1
            continue

        if char == "/" and next_char == "*":
            block_comment = True
            buffer.append(char)
            buffer.append(next_char)
            index += 2
            continue

        if char in ("'", '"', "`"):
            quote = char
            buffer.append(char)
            index += 1
            continue

        if char == ";":
            statement = "".join(buffer).strip()
            if statement:
                statements.append(statement)
            buffer = []
            index += 1
            continue

        buffer.append(char)
        index += 1

    statement = "".join(buffer).strip()
    if statement:
        statements.append(statement)

    return statements


def main():
    connection = None
    cursor = None
    log_lines = [
        f"Started: {datetime.now().isoformat()}",
        f"SQL file: {SQL_FILE}",
    ]

    try:
        if not SQL_FILE.exists():
            message = f"SQL file not found: {SQL_FILE}"
            log_lines.append(message)
            print(message)
            return

        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor()

        print("Connected to CityPulse MySQL database!")
        print(f"Executing SQL file: {SQL_FILE.name}")
        print("=" * 70)

        sql_content = SQL_FILE.read_text(encoding="utf-8")

        statements = split_sql_statements(sql_content)

        total_queries = len(statements)

        for number, statement in enumerate(statements, start=1):
            log_lines.append(f"QUERY {number}/{total_queries} started")
            print(f"\nQUERY {number}/{total_queries}")
            print("-" * 70)

            cursor.execute(statement)

            if cursor.with_rows:
                columns = [column[0] for column in cursor.description]
                rows = cursor.fetchall()

                print(" | ".join(columns))
                print("-" * 70)

                for row in rows:
                    print(" | ".join(str(value) for value in row))

                print(f"\nRows returned: {len(rows)}")
                connection.commit()
            else:
                connection.commit()
                print("Statement executed successfully.")
            log_lines.append(f"QUERY {number}/{total_queries} succeeded")

        print("\n" + "=" * 70)
        print(f"SQL FILE EXECUTED SUCCESSFULLY: {SQL_FILE.name}")
        print(f"Total statements executed: {total_queries}")
        log_lines.append(f"Completed successfully: {datetime.now().isoformat()}")

    except mysql.connector.Error as error:
        message = f"MySQL error: {error}"
        log_lines.append(f"Failed: {message}")
        print(message)
        raise

    except Exception as error:
        message = f"Error: {error}"
        log_lines.append(f"Failed: {message}")
        print(message)
        raise

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()
            print("MySQL connection closed.")
        if not any("Completed successfully" in line for line in log_lines):
            log_lines.append(f"Finished: {datetime.now().isoformat()}")
        EXECUTION_LOG.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
        print(f"Execution log: {EXECUTION_LOG}")


if __name__ == "__main__":
    main()
