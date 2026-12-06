"""Load seed.sql into empty development tables in a single transaction.

Run from the repository root: python -m database.load_seed
No schema changes or automatic app startup hooks.
"""

import argparse
from datetime import date
from pathlib import Path
import re
import sys

from dotenv import load_dotenv
import mysql.connector

from db import get_connection


SEED_PATH = Path(__file__).with_name("seed.sql")
DEFAULT_DATE = date(2026, 12, 5)
TABLES = (
    "Users", "Courses", "StudyGroups", "StudySessions", "GroupMessages",
    "StudyResources", "JoinRequests", "Takes", "Participates", "SessionAttendance",
)


def seed_statements():
    """Read the ten handwritten INSERT blocks in our controlled seed format.

    Comments occupy their own lines; each statement ends with a semicolon at
    the end of its line. This is not a general SQL parser or migration runner.
    """
    source = "\n".join(
        line for line in SEED_PATH.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("--")
    )
    statements = [part.strip() for part in re.split(r";\s*(?:\n|$)", source) if part.strip()]
    tables = []
    for statement in statements:
        match = re.match(r"INSERT INTO ([A-Za-z]+)\s*\(", statement)
        if not match or match.group(1) not in TABLES:
            raise RuntimeError("seed.sql must contain only the expected INSERT statements.")
        tables.append(match.group(1))
    if len(tables) != len(TABLES) or set(tables) != set(TABLES):
        raise RuntimeError("seed.sql must contain exactly one INSERT block per table.")
    return statements


def load_seed(connection, anchor_date=DEFAULT_DATE):
    """Insert all seed rows or roll back; refuse any nonempty application table.

    The caller supplies a dedicated connection and must close it. Run while
    other writers are stopped; this is a development import, not a live migration.
    """
    statements = seed_statements()
    if connection.in_transaction:
        raise RuntimeError("Seed loading requires a connection with no active transaction.")
    cursor = connection.cursor()
    try:
        connection.start_transaction()
        cursor.execute("SET SESSION time_zone = '+00:00'")
        cursor.execute("SET @seed_date = %s", (anchor_date,))
        for table in TABLES:
            # Identifiers are from the fixed allowlist above, never user input.
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            if cursor.fetchone()[0]:
                raise RuntimeError(f"Seed load refused: {table} is not empty. No records changed.")
        for statement in statements:
            cursor.execute(statement)
        counts = {}
        for table in TABLES:
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            counts[table] = cursor.fetchone()[0]
        connection.commit()
        return counts
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()


def main():
    parser = argparse.ArgumentParser(description="Load fictional development data into empty MySQL tables.")
    parser.add_argument("--date", type=date.fromisoformat, default=DEFAULT_DATE,
                        help="Campus reference date, YYYY-MM-DD (default: 2026-12-05).")
    args = parser.parse_args()
    load_dotenv(SEED_PATH.parents[1] / ".env")
    connection = None
    try:
        connection = get_connection()
        counts = load_seed(connection, args.date)
    except mysql.connector.Error as error:
        print(f"Seed load failed (MySQL error {error.errno}). Any seed writes were rolled back.", file=sys.stderr)
        return 1
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 1
    finally:
        if connection is not None:
            connection.close()
    print(f"Development seed loaded using reference date {args.date}:")
    for table, count in counts.items():
        print(f"  {table}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
