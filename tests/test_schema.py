"""Opt-in integration tests against MySQL 8.4; never use the application's DB.

Set RUN_MYSQL_SCHEMA_TESTS=1 and SCHEMA_TEST_HOST/PORT/USER/PASSWORD explicitly.
The suite creates a uniquely named database, loads schema.sql, and removes only
that database afterward. Credentials must permit CREATE/DROP DATABASE.
"""

import os
from pathlib import Path
import re
import unittest
import uuid

import mysql.connector


@unittest.skipUnless(
    os.getenv("RUN_MYSQL_SCHEMA_TESTS") == "1",
    "Set RUN_MYSQL_SCHEMA_TESTS=1 for isolated MySQL integration tests.",
)
class MySQLSchemaCase(unittest.TestCase):
    """Shared disposable-database setup for opt-in schema and seed tests."""
    @classmethod
    def setUpClass(cls):
        required = ("SCHEMA_TEST_HOST", "SCHEMA_TEST_USER", "SCHEMA_TEST_PASSWORD")
        missing = [name for name in required if not os.getenv(name)]
        if missing:
            raise RuntimeError("Missing test configuration: " + ", ".join(missing))
        cls.connection = mysql.connector.connect(
            host=os.environ["SCHEMA_TEST_HOST"],
            port=int(os.getenv("SCHEMA_TEST_PORT", "3306")),
            user=os.environ["SCHEMA_TEST_USER"],
            password=os.environ["SCHEMA_TEST_PASSWORD"],
            connection_timeout=5,
            autocommit=True,
        )
        cls.addClassCleanup(cls.connection.close)
        cursor = cls.connection.cursor()
        try:
            cursor.execute("SELECT VERSION()")
            version = cursor.fetchone()[0]
            if "MariaDB" in version or not version.startswith("8.4."):
                raise RuntimeError("These tests target MySQL 8.4; received " + version)
            cls.database_name = "campus_schema_test_" + uuid.uuid4().hex
            # This identifier is generated here, never taken from user input.
            cursor.execute(f"CREATE DATABASE `{cls.database_name}`")
            cls.addClassCleanup(cls.drop_test_database)
            cursor.execute(f"USE `{cls.database_name}`")
            cursor.execute(
                "SET SESSION sql_mode = 'STRICT_TRANS_TABLES,NO_ZERO_IN_DATE,"
                "NO_ZERO_DATE,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION'"
            )
            schema_path = Path(__file__).resolve().parents[1] / "database" / "schema.sql"
            source = schema_path.read_text(encoding="utf-8")
            # The schema consists of ordinary DDL/SET statements, no procedures.
            source = re.sub(r"--[^\n]*", "", source)
            for statement in source.split(";"):
                if statement.strip():
                    cursor.execute(statement)
        finally:
            cursor.close()
        cls.connection.autocommit = False

    @classmethod
    def drop_test_database(cls):
        # Defense against ever pointing cleanup at an application database.
        if not re.fullmatch(r"campus_schema_test_[0-9a-f]{32}", cls.database_name):
            raise RuntimeError("Refusing to drop an unexpected database name.")
        cls.connection.rollback()
        cursor = cls.connection.cursor()
        try:
            cursor.execute(f"DROP DATABASE `{cls.database_name}`")
        finally:
            cursor.close()


class SchemaTests(MySQLSchemaCase):
    def execute(self, sql, params=()):
        self.cursor.execute(sql, params)
        return self.cursor.lastrowid

    def scalar(self, sql, params=()):
        self.cursor.execute(sql, params)
        return self.cursor.fetchone()[0]

    def assert_rejected(self, sql, params, errno):
        with self.assertRaises(mysql.connector.Error) as raised:
            self.execute(sql, params)
        self.assertEqual(raised.exception.errno, errno)

    def setUp(self):
        self.cursor = self.connection.cursor()
        self.addCleanup(self.cursor.close)
        self.addCleanup(self.connection.rollback)
        # Test-only records live in the disposable database and are rolled back.
        self.creator = self.execute(
            "INSERT INTO Users (name, email, password) VALUES (%s, %s, %s)",
            ("Schema test creator", "creator@example.invalid", "unused-test-hash"),
        )
        self.member = self.execute(
            "INSERT INTO Users (name, email, password, year) VALUES (%s, %s, %s, %s)",
            ("Schema test member", "member@example.invalid", "unused-test-hash", "first_year"),
        )
        self.course = self.execute(
            "INSERT INTO Courses (department, course_number, course_name) VALUES (%s, %s, %s)",
            ("TEST", "001A", "Schema validation"),
        )
        self.group = self.execute(
            "INSERT INTO StudyGroups (creator_id, course_id, group_name, maximum_size) "
            "VALUES (%s, %s, %s, %s)",
            (self.creator, self.course, "Schema validation group", 2),
        )
        self.session = self.execute(
            "INSERT INTO StudySessions (group_id, meeting_date, start_time, end_time) "
            "VALUES (%s, %s, %s, %s)",
            (self.group, "2026-12-10", "14:00:00", "15:00:00"),
        )
        for user in (self.creator, self.member):
            self.execute("INSERT INTO Takes VALUES (%s, %s)", (user, self.course))
            self.execute("INSERT INTO Participates VALUES (%s, %s)", (user, self.group))
        self.execute(
            "INSERT INTO GroupMessages (group_id, sender_id, message_text) VALUES (%s, %s, %s)",
            (self.group, self.member, "Test message"),
        )
        self.execute(
            "INSERT INTO StudyResources (group_id, uploader_id, resource_name, resource_url) "
            "VALUES (%s, %s, %s, %s)",
            (self.group, self.member, "Test resource", "https://example.invalid/resource"),
        )
        self.request = self.execute(
            "INSERT INTO JoinRequests (user_id, group_id) VALUES (%s, %s)",
            (self.member, self.group),
        )
        self.execute(
            "INSERT INTO SessionAttendance VALUES (%s, %s, %s)",
            (self.session, self.member, "attending"),
        )

    def test_exact_ten_tables_and_columns(self):
        expected = {
            "users": "user_id name email password year major",
            "courses": "course_id department course_number course_name",
            "studygroups": "group_id creator_id course_id group_name description topic maximum_size",
            "studysessions": "session_id group_id meeting_date start_time end_time location",
            "groupmessages": "message_id group_id sender_id message_text sent_at",
            "studyresources": "resource_id group_id uploader_id resource_name resource_url uploaded_at",
            "joinrequests": "request_id user_id group_id requested_at status",
            "takes": "user_id course_id",
            "participates": "user_id group_id",
            "sessionattendance": "session_id user_id attendance_status",
        }
        self.cursor.execute(
            "SELECT TABLE_NAME, COLUMN_NAME FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = %s ORDER BY TABLE_NAME, ORDINAL_POSITION",
            (self.database_name,),
        )
        actual = {}
        for table, column in self.cursor.fetchall():
            actual.setdefault(table.lower(), []).append(column)
        self.assertEqual(actual, {table: columns.split() for table, columns in expected.items()})
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA = %s AND ENGINE = 'InnoDB'",
            (self.database_name,),
        ), 10)

    def test_unique_email_and_department_course(self):
        self.assert_rejected(
            "INSERT INTO Users (name, email, password) VALUES (%s, %s, %s)",
            ("Duplicate", "CREATOR@example.invalid", "unused-test-hash"), 1062,
        )
        self.assert_rejected(
            "INSERT INTO Courses (department, course_number, course_name) VALUES (%s, %s, %s)",
            ("TEST", "001A", "Duplicate"), 1062,
        )

    def test_required_fields_and_optional_fields(self):
        self.assert_rejected("UPDATE Users SET email = NULL WHERE user_id = %s", (self.creator,), 1048)
        self.assert_rejected("UPDATE StudyGroups SET maximum_size = NULL WHERE group_id = %s", (self.group,), 1048)
        self.assertIsNone(self.scalar("SELECT year FROM Users WHERE user_id = %s", (self.creator,)))
        self.assertIsNone(self.scalar("SELECT location FROM StudySessions WHERE session_id = %s", (self.session,)))
        for table, column in (
            ("Users", "name"), ("Courses", "course_name"), ("StudyGroups", "group_name"),
            ("GroupMessages", "message_text"), ("StudyResources", "resource_url"),
        ):
            with self.subTest(table=table, column=column):
                self.assert_rejected(f"UPDATE {table} SET {column} = %s", ("   ",), 3819)

    def test_positive_capacity(self):
        self.assert_rejected("UPDATE StudyGroups SET maximum_size = %s", (0,), 3819)
        # Capacity vs member count is deliberately a later transaction rule.
        self.execute("UPDATE StudyGroups SET maximum_size = %s", (1,))

    def test_same_day_session_times(self):
        for start, end in (
            ("15:00:00", "14:00:00"), ("14:00:00", "14:00:00"),
            ("23:00:00", "01:00:00"), ("-01:00:00", "01:00:00"),
            ("23:00:00", "24:00:00"), ("24:00:00", "25:00:00"),
        ):
            with self.subTest(start=start, end=end):
                self.assert_rejected(
                    "UPDATE StudySessions SET start_time = %s, end_time = %s", (start, end), 3819,
                )
        self.execute("UPDATE StudySessions SET start_time = %s, end_time = %s", ("00:00:00", "23:59:59"))

    def test_status_and_year_domains(self):
        for table, column, valid, invalid in (
            ("Users", "year", ("first_year", "second_year", "third_year", "fourth_year", "graduate", "other"), ("freshman", "", "OTHER")),
            ("JoinRequests", "status", ("pending", "approved", "rejected"), ("accepted", "Pending", "pending ")),
            ("SessionAttendance", "attendance_status", ("attending", "maybe", "not_attending"), ("yes", "Attending", "")),
        ):
            for value in valid:
                self.execute(f"UPDATE {table} SET {column} = %s", (value,))
            for value in invalid:
                with self.subTest(table=table, value=value):
                    self.assert_rejected(f"UPDATE {table} SET {column} = %s", (value,), 3819)

    def test_defaults_and_request_history(self):
        self.assertEqual(self.scalar("SELECT status FROM JoinRequests WHERE request_id = %s", (self.request,)), "pending")
        for table, column in (("GroupMessages", "sent_at"), ("StudyResources", "uploaded_at"), ("JoinRequests", "requested_at")):
            self.assertEqual(self.scalar(f"SELECT COUNT(*) FROM {table} WHERE {column} IS NOT NULL"), 1)
        self.execute("UPDATE JoinRequests SET status = 'rejected' WHERE request_id = %s", (self.request,))
        self.execute("INSERT INTO JoinRequests (user_id, group_id) VALUES (%s, %s)", (self.member, self.group))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM JoinRequests"), 2)

    def test_duplicate_relationships_are_rejected(self):
        for sql, params in (
            ("INSERT INTO Takes VALUES (%s, %s)", (self.member, self.course)),
            ("INSERT INTO Participates VALUES (%s, %s)", (self.member, self.group)),
            ("INSERT INTO SessionAttendance VALUES (%s, %s, %s)", (self.session, self.member, "maybe")),
        ):
            with self.subTest(sql=sql):
                self.assert_rejected(sql, params, 1062)

    def test_missing_parents_are_rejected(self):
        for table, columns in (
            ("StudyGroups", ("creator_id", "course_id")),
            ("StudySessions", ("group_id",)),
            ("GroupMessages", ("group_id", "sender_id")),
            ("StudyResources", ("group_id", "uploader_id")),
            ("JoinRequests", ("user_id", "group_id")),
            ("Takes", ("user_id", "course_id")),
            ("Participates", ("user_id", "group_id")),
            ("SessionAttendance", ("session_id", "user_id")),
        ):
            for column in columns:
                with self.subTest(table=table, column=column):
                    self.assert_rejected(f"UPDATE {table} SET {column} = %s", (4294967295,), 1452)

    def test_referenced_users_and_courses_cannot_be_deleted(self):
        self.assert_rejected("DELETE FROM Users WHERE user_id = %s", (self.creator,), 1451)
        self.assert_rejected("DELETE FROM Users WHERE user_id = %s", (self.member,), 1451)
        self.assert_rejected("DELETE FROM Courses WHERE course_id = %s", (self.course,), 1451)

    def test_group_delete_cascades_and_keeps_unrelated_records(self):
        other_group = self.execute(
            "INSERT INTO StudyGroups (creator_id, course_id, group_name, maximum_size) VALUES (%s, %s, %s, %s)",
            (self.creator, self.course, "Unrelated group", 2),
        )
        self.execute("DELETE FROM StudyGroups WHERE group_id = %s", (self.group,))
        for table in ("StudySessions", "GroupMessages", "StudyResources", "JoinRequests", "Participates", "SessionAttendance"):
            with self.subTest(table=table):
                self.assertEqual(self.scalar(f"SELECT COUNT(*) FROM {table}"), 0)
        self.assertEqual(self.scalar("SELECT group_id FROM StudyGroups"), other_group)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Users"), 2)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Courses"), 1)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Takes"), 2)

    def test_session_delete_only_removes_its_attendance(self):
        self.execute("DELETE FROM StudySessions WHERE session_id = %s", (self.session,))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM SessionAttendance"), 0)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM StudyGroups"), 1)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Participates"), 2)


if __name__ == "__main__":
    unittest.main()
