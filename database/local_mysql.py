"""Start, stop, or inspect this checkout's installed local MySQL instance.

Usage: python -m database.local_mysql start|stop|status
Runtime/configuration/credentials live in ignored .local/mysql. No reset command.
"""

import argparse
from configparser import ConfigParser
from pathlib import Path
import socket
import subprocess
import sys
import time

import mysql.connector


LOCAL = Path(__file__).resolve().parents[1] / ".local" / "mysql"
DATA = LOCAL / "data"
SERVER_CONFIG = LOCAL / "my.ini"
ADMIN_CONFIG = LOCAL / "admin.cnf"


def admin_settings():
    config = ConfigParser(interpolation=None)
    if not config.read(ADMIN_CONFIG, encoding="utf-8") or not config.has_section("client"):
        raise RuntimeError("Local MySQL is not configured. See database/README.md.")
    client = config["client"]
    if client.get("host") != "127.0.0.1":
        raise RuntimeError("This helper is restricted to the local MySQL instance.")
    return {
        "host": "127.0.0.1",
        "port": client.getint("port"),
        "user": client["user"],
        "password": client["password"],
        "connection_timeout": 3,
        "autocommit": True,
    }


def port_is_open(settings):
    try:
        with socket.create_connection((settings["host"], settings["port"]), timeout=0.5):
            return True
    except OSError:
        return False


def checked_connection(settings):
    connection = mysql.connector.connect(**settings)
    cursor = connection.cursor()
    try:
        cursor.execute("SELECT @@datadir, VERSION()")
        directory, version = cursor.fetchone()
        if Path(directory).resolve() != DATA.resolve():
            raise RuntimeError("Connected server uses another data directory; refusing to manage it.")
        if not version.startswith("8.4.") or "MariaDB" in version:
            raise RuntimeError("The local helper requires MySQL 8.4.")
        return connection, version
    except Exception:
        connection.close()
        raise
    finally:
        cursor.close()


def status(settings):
    if not port_is_open(settings):
        print("Local MySQL is stopped. Database files are retained in .local/mysql/data.")
        return
    connection, version = checked_connection(settings)
    try:
        print(f"MySQL {version} is running at 127.0.0.1:{settings['port']}.")
        print("Database: study_group_finder; data directory: .local/mysql/data")
    finally:
        connection.close()


def start(settings):
    if port_is_open(settings):
        status(settings)
        return
    if sys.platform != "win32":
        raise RuntimeError("This installed local runtime is for Windows.")
    executables = list((LOCAL / "runtime").glob("mysql-8.4.*-winx64/bin/mysqld.exe"))
    if len(executables) != 1 or not SERVER_CONFIG.is_file() or not (DATA / "auto.cnf").is_file():
        raise RuntimeError("Local runtime or initialized data is missing; no files were changed.")
    # Output goes to the configured MySQL log; no terminal window is opened.
    process = subprocess.Popen(
        [str(executables[0]), "--defaults-file=" + str(SERVER_CONFIG)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    for _ in range(100):
        if port_is_open(settings):
            status(settings)
            return
        if process.poll() is not None:
            raise RuntimeError("MySQL exited during startup. Inspect .local/mysql/mysql.log.")
        time.sleep(0.2)
    raise RuntimeError("MySQL startup timed out. Inspect .local/mysql/mysql.log before retrying.")


def stop(settings):
    if not port_is_open(settings):
        status(settings)
        return
    connection, _ = checked_connection(settings)
    try:
        cursor = connection.cursor()
        try:
            cursor.execute("SHUTDOWN")
        finally:
            cursor.close()
    finally:
        connection.close()
    for _ in range(100):
        if not port_is_open(settings):
            print("Local MySQL stopped. All database files and records are retained.")
            return
        time.sleep(0.2)
    raise RuntimeError("Shutdown is still in progress; inspect .local/mysql/mysql.log.")


def main():
    parser = argparse.ArgumentParser(description="Manage this checkout's local MySQL server.")
    parser.add_argument("action", choices=("start", "stop", "status"))
    args = parser.parse_args()
    try:
        settings = admin_settings()
        {"start": start, "stop": stop, "status": status}[args.action](settings)
    except mysql.connector.Error as error:
        print(f"MySQL error {error.errno}. Check the local server and private configuration.", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, KeyError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
