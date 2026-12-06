"""Verify real seed imports in an isolated database, not the application's DB."""

from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import mysql.connector

from database import load_seed as seed_loader
from test_schema import MySQLSchemaCase


class SeedTests(MySQLSchemaCase):
    expected_counts = {
        "Users": 100, "Courses": 200, "StudyGroups": 30, "StudySessions": 75,
        "GroupMessages": 100, "StudyResources": 50, "JoinRequests": 135,
        "Takes": 400, "Participates": 105, "SessionAttendance": 275,
    }

    def setUp(self):
        self.cursor = self.connection.cursor()
        self.addCleanup(self.cursor.close)
        self.addCleanup(self.clear_seed)

    def clear_seed(self):
        self.connection.rollback()
        # Only the generated test database; child-first deletes preserve FKs.
        for table in reversed(seed_loader.TABLES):
            self.cursor.execute(f"DELETE FROM {table}")
        self.connection.commit()

    def scalar(self, sql, params=()):
        self.cursor.execute(sql, params)
        return self.cursor.fetchone()[0]

    def counts(self):
        return {table: self.scalar(f"SELECT COUNT(*) FROM {table}") for table in seed_loader.TABLES}

    def test_complete_dataset_and_catalog(self):
        self.assertEqual(seed_loader.load_seed(self.connection), self.expected_counts)
        self.assertEqual(self.counts(), self.expected_counts)
        self.assertEqual(self.scalar("SELECT COUNT(DISTINCT department) FROM Courses"), 5)
        self.assertEqual(self.scalar(
            "SELECT course_name FROM Courses WHERE department = %s AND course_number = %s",
            ("CS", "4750"),
        ), "Database Systems")
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM Courses c WHERE NOT EXISTS "
            "(SELECT 1 FROM StudyGroups g WHERE g.course_id = c.course_id)"
        ), 170)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM (SELECT user_id FROM Takes GROUP BY user_id "
            "HAVING COUNT(*) = 4) AS schedules"
        ), 100)

    def test_creator_membership_and_group_scenarios(self):
        seed_loader.load_seed(self.connection)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM StudyGroups g LEFT JOIN Participates p "
            "ON p.group_id = g.group_id AND p.user_id = g.creator_id WHERE p.user_id IS NULL"
        ), 0)
        for comparison, expected in ((">", 0), ("=", 10), ("<", 20)):
            self.assertEqual(self.scalar(
                "SELECT COUNT(*) FROM StudyGroups g WHERE "
                "(SELECT COUNT(*) FROM Participates p WHERE p.group_id = g.group_id) "
                f"{comparison} g.maximum_size"
            ), expected)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM StudyGroups g WHERE NOT EXISTS "
            "(SELECT 1 FROM StudySessions s WHERE s.group_id = g.group_id)"
        ), 5)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM Users u WHERE NOT EXISTS "
            "(SELECT 1 FROM Participates p WHERE p.user_id = u.user_id)"
        ), 20)

    def test_requests_match_current_memberships_and_history(self):
        seed_loader.load_seed(self.connection)
        for status, count in (("approved", 75), ("pending", 30), ("rejected", 30)):
            self.assertEqual(self.scalar("SELECT COUNT(*) FROM JoinRequests WHERE status = %s", (status,)), count)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM JoinRequests r LEFT JOIN Participates p "
            "ON p.group_id = r.group_id AND p.user_id = r.user_id "
            "WHERE r.status = 'approved' AND p.user_id IS NULL"
        ), 0)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM JoinRequests r JOIN Participates p "
            "ON p.group_id = r.group_id AND p.user_id = r.user_id WHERE r.status = 'pending'"
        ), 0)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM (SELECT user_id, group_id FROM JoinRequests "
            "WHERE status = 'pending' GROUP BY user_id, group_id HAVING COUNT(*) > 1) AS duplicates"
        ), 0)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM JoinRequests current_request JOIN JoinRequests prior_request "
            "ON prior_request.user_id = current_request.user_id "
            "AND prior_request.group_id = current_request.group_id "
            "WHERE current_request.status = 'pending' AND prior_request.status = 'rejected' "
            "AND prior_request.requested_at < current_request.requested_at"
        ), 30)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM Participates p JOIN StudyGroups g ON g.group_id = p.group_id "
            "WHERE p.user_id <> g.creator_id AND NOT EXISTS (SELECT 1 FROM JoinRequests r "
            "WHERE r.user_id = p.user_id AND r.group_id = p.group_id AND r.status = 'approved')"
        ), 0)

    def test_collaboration_and_attendance_belong_to_members(self):
        seed_loader.load_seed(self.connection)
        for table, user_column in (("GroupMessages", "sender_id"), ("StudyResources", "uploader_id")):
            self.assertEqual(self.scalar(
                f"SELECT COUNT(*) FROM {table} activity LEFT JOIN Participates p "
                f"ON p.group_id = activity.group_id AND p.user_id = activity.{user_column} "
                "WHERE p.user_id IS NULL"
            ), 0)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM SessionAttendance a JOIN StudySessions s ON s.session_id = a.session_id "
            "LEFT JOIN Participates p ON p.group_id = s.group_id AND p.user_id = a.user_id "
            "WHERE p.user_id IS NULL"
        ), 0)
        self.assertEqual(self.scalar("SELECT COUNT(DISTINCT attendance_status) FROM SessionAttendance"), 3)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM StudySessions s JOIN Participates p ON p.group_id = s.group_id "
            "LEFT JOIN SessionAttendance a ON a.session_id = s.session_id AND a.user_id = p.user_id "
            "WHERE a.user_id IS NULL"
        ), 25)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM StudyResources WHERE resource_url NOT LIKE 'https://%'"
        ), 0)

    def test_dates_can_be_rebased_for_a_later_demo(self):
        anchor = date(2030, 2, 15)
        seed_loader.load_seed(self.connection, anchor)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM StudySessions WHERE meeting_date < %s", (anchor,)), 50)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM StudySessions WHERE meeting_date > %s", (anchor,)), 25)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM JoinRequests WHERE requested_at >= %s", (anchor,)
        ), 0)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM JoinRequests r JOIN StudySessions s ON s.group_id = r.group_id "
            "WHERE r.status = 'approved' AND DATE(r.requested_at) > s.meeting_date"
        ), 0)

    def test_fictional_accounts_have_unique_hashes(self):
        seed_loader.load_seed(self.connection)
        self.cursor.execute("SELECT email, password FROM Users")
        accounts = self.cursor.fetchall()
        self.assertEqual(len({password for _, password in accounts}), 100)
        for email, password in accounts:
            self.assertTrue(email.endswith("@example.invalid"))
            self.assertRegex(password, r"^scrypt:32768:8:1\$[A-Za-z0-9]{16}\$[0-9a-f]{128}$")

    def test_repeated_import_preserves_existing_data(self):
        seed_loader.load_seed(self.connection)
        self.cursor.execute("UPDATE Users SET name = %s WHERE user_id = 1", ("Preserve this edit",))
        self.connection.commit()
        with self.assertRaisesRegex(RuntimeError, "not empty"):
            seed_loader.load_seed(self.connection)
        self.assertEqual(self.counts(), self.expected_counts)
        self.assertEqual(self.scalar("SELECT name FROM Users WHERE user_id = 1"), "Preserve this edit")

    def test_nonempty_table_prevents_any_import(self):
        self.cursor.execute(
            "INSERT INTO Courses (course_id, department, course_number, course_name) VALUES (%s, %s, %s, %s)",
            (9999, "TEST", "9999", "Existing record"),
        )
        self.connection.commit()
        with self.assertRaisesRegex(RuntimeError, "Courses is not empty"):
            seed_loader.load_seed(self.connection)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Users"), 0)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Courses"), 1)

    def test_mid_import_failure_rolls_back_all_inserts(self):
        source = seed_loader.SEED_PATH.read_text(encoding="utf-8")
        damaged = source.replace("'CS', '1010'", "'', '1010'", 1)
        self.assertNotEqual(source, damaged)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "seed.sql"
            path.write_text(damaged, encoding="utf-8")
            with patch.object(seed_loader, "SEED_PATH", path):
                with self.assertRaises(mysql.connector.Error) as error:
                    seed_loader.load_seed(self.connection)
        self.assertEqual(error.exception.errno, 3819)
        self.assertTrue(all(count == 0 for count in self.counts().values()))

    def test_active_transaction_is_left_untouched(self):
        self.cursor.execute(
            "INSERT INTO Courses (department, course_number, course_name) VALUES (%s, %s, %s)",
            ("TEST", "9999", "Uncommitted work"),
        )
        with self.assertRaisesRegex(RuntimeError, "no active transaction"):
            seed_loader.load_seed(self.connection)
        self.assertTrue(self.connection.in_transaction)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Courses"), 1)
        self.connection.rollback()
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Courses"), 0)


if __name__ == "__main__":
    unittest.main()
