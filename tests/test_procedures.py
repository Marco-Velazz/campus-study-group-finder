"""Approval integration tests run only in generated disposable databases."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
from threading import Barrier

import mysql.connector
from database.membership import approve_join_request
from test_schema import MySQLSchemaCase


class ApprovalTests(MySQLSchemaCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        source = (Path(__file__).resolve().parents[1] / 'database/procedures.sql').read_text()
        with cls.connection.cursor() as q:
            q.execute(source.split('DELIMITER $$')[1].split('$$')[0].strip())
        cls.connection.commit()

    def setUp(self):
        self.q = self.connection.cursor()
        self.addCleanup(self.q.close)
        self.addCleanup(self.clear)
        for i in range(1, 5):
            self.q.execute('INSERT INTO Users(user_id,name,email,password) VALUES (%s,%s,%s,%s)',
                           (i, 'Test', f'{i}@example.invalid', 'unused'))
        self.q.execute("INSERT INTO Courses VALUES (1,'TEST','1','Test')")
        self.q.execute("INSERT INTO StudyGroups(group_id,creator_id,course_id,group_name,maximum_size) VALUES (1,1,1,'Test',2)")
        self.q.execute('INSERT INTO Participates VALUES (1,1)')
        self.q.execute('INSERT INTO JoinRequests(request_id,user_id,group_id) VALUES (1,2,1),(2,3,1)')
        self.connection.commit()

    def clear(self):
        self.connection.rollback()
        self.q.execute('DROP TRIGGER IF EXISTS approval_failure')
        for table in ('StudyGroups','Courses','Users'):
            self.q.execute('DELETE FROM '+table)
        self.connection.commit()

    def scalar(self, sql):
        self.q.execute(sql)
        value = self.q.fetchone()[0]
        self.connection.rollback()
        return value

    def approve(self, actor=1, group=1, request=1):
        return approve_join_request(self.connection, actor, group, request)

    def rejected(self, errno, **kwargs):
        with self.assertRaises(mysql.connector.Error) as e:
            self.approve(**kwargs)
        self.assertEqual(e.exception.errno, errno)
        self.assertFalse(self.connection.in_transaction)

    def test_success_without_course_enrollment(self):
        self.assertEqual(self.approve(), dict(request_id=1,group_id=1,user_id=2,status='approved'))
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM Participates'), 2)
        self.assertEqual(self.scalar("SELECT status FROM JoinRequests WHERE request_id=1"), 'approved')

    def test_permission_and_missing_records(self):
        for args, errno in ((dict(actor=2),30004),(dict(group=99),30003),
                            (dict(request=99),30005),(dict(actor=None),30002)):
            with self.subTest(args=args):
                self.rejected(errno, **args)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM Participates'),1)

    def test_wrong_group_request(self):
        self.q.execute("INSERT INTO StudyGroups(group_id,creator_id,course_id,group_name,maximum_size) VALUES (2,1,1,'Other',2)")
        self.connection.commit()
        self.rejected(30005,group=2)

    def test_full_group_and_repeat_approval(self):
        self.approve()
        self.rejected(30006)
        self.rejected(30009,request=2)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM Participates'),2)
        self.assertEqual(self.scalar('SELECT status FROM JoinRequests WHERE request_id=2'),'pending')

    def test_rejected_request(self):
        self.q.execute("UPDATE JoinRequests SET status='rejected' WHERE request_id=1")
        self.connection.commit()
        self.rejected(30006)

    def test_existing_member(self):
        self.q.execute('INSERT INTO Participates VALUES (2,1)')
        self.connection.commit()
        self.rejected(30007)

    def test_missing_creator_membership(self):
        self.q.execute('DELETE FROM Participates')
        self.connection.commit()
        self.rejected(30008)

    def test_mid_operation_failure_rolls_back_membership(self):
        self.q.execute("CREATE TRIGGER approval_failure BEFORE UPDATE ON JoinRequests FOR EACH ROW SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30999, MESSAGE_TEXT='Test failure'")
        self.connection.commit()
        self.rejected(30999)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM Participates'),1)
        self.assertEqual(self.scalar('SELECT status FROM JoinRequests WHERE request_id=1'),'pending')

    def test_existing_transaction_preserved(self):
        self.q.execute("UPDATE Users SET name='Uncommitted' WHERE user_id=4")
        with self.assertRaises(ValueError):
            self.approve()
        self.assertTrue(self.connection.in_transaction)
        self.q.execute('SELECT name FROM Users WHERE user_id=4')
        self.assertEqual(self.q.fetchone()[0],'Uncommitted')
        self.connection.rollback()
        self.assertEqual(self.scalar('SELECT name FROM Users WHERE user_id=4'),'Test')

    def test_autocommit_refused(self):
        self.connection.autocommit=True
        try:
            with self.assertRaises(ValueError):
                self.approve()
            with self.assertRaises(mysql.connector.Error) as e:
                self.q.execute('CALL approve_join_request(1,1,1)')
            self.assertEqual(e.exception.errno,30001)
        finally:
            self.connection.autocommit=False

    def connect(self):
        return mysql.connector.connect(host=os.environ['SCHEMA_TEST_HOST'],
            port=int(os.environ['SCHEMA_TEST_PORT']), user=os.environ['SCHEMA_TEST_USER'],
            password=os.environ['SCHEMA_TEST_PASSWORD'], database=self.database_name,
            autocommit=False, connection_timeout=5)

    def test_concurrent_last_spot(self):
        barrier=Barrier(2)
        def attempt(request):
            c=self.connect()
            try:
                barrier.wait(timeout=5)
                try:
                    approve_join_request(c,1,1,request)
                    return 'approved'
                except mysql.connector.Error as e:
                    return e.errno
            finally:
                c.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(attempt,(1,2)))
        self.assertCountEqual(results,['approved',30009])
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM Participates'),2)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM JoinRequests WHERE status='approved'"),1)

    def test_current_count_with_old_snapshot(self):
        self.q.execute('SELECT COUNT(*) FROM Participates')
        self.assertEqual(self.q.fetchone()[0],1)
        other=self.connect()
        try:
            approve_join_request(other,1,1,1)
        finally:
            other.close()
        # Direct procedure call within the earlier snapshot must see new member.
        with self.assertRaises(mysql.connector.Error) as e:
            self.q.execute('CALL approve_join_request(1,1,2)')
        self.assertEqual(e.exception.errno,30009)
        self.connection.rollback()
