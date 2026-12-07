"""Database infrastructure: explicit, on-demand MySQL connections (no ORM)."""

import os

import mysql.connector


def get_connection():
    """Open a connection only when called; the caller must close it.

    Raises RuntimeError for missing/invalid configuration. Connector errors
    propagate to the caller; never display their raw text to website visitors.
    Transactions are explicit: callers commit writes or roll them back.
    """
    socket_path = os.getenv("DB_UNIX_SOCKET")
    required = ("DB_USER", "DB_PASSWORD", "DB_NAME")
    if not socket_path:
        required = ("DB_HOST", *required)
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise RuntimeError("Missing MySQL configuration: " + ", ".join(missing))
    connection_options = dict(
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ["DB_NAME"],
        connection_timeout=5,
        autocommit=False,
        time_zone="+00:00",
    )
    if socket_path:
        # Cloud Run mounts the Cloud SQL Auth Proxy socket when the service is
        # deployed with --add-cloudsql-instances.
        return mysql.connector.connect(unix_socket=socket_path, **connection_options)

    try:
        port = int(os.getenv("DB_PORT", "3306"))
    except ValueError as error:
        raise RuntimeError("DB_PORT must be an integer from 1 to 65535.") from error
    if not 1 <= port <= 65535:
        raise RuntimeError("DB_PORT must be an integer from 1 to 65535.")

    return mysql.connector.connect(
        host=os.environ["DB_HOST"],
        port=port,
        **connection_options,
    )
