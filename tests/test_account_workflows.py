"""HTTP workflows against disposable MySQL databases; never application data."""
import os
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import mysql.connector
from werkzeug.security import generate_password_hash, check_password_hash
from test_schema import MySQLSchemaCase
with patch('dotenv.load_dotenv'):
    from app import create_app


class AccountWorkflowTests(MySQLSchemaCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        sql=(Path(__file__).resolve().parents[1]/'database/procedures.sql').read_text()
        with cls.connection.cursor() as q:
            q.execute(sql.split('DELIMITER $$')[1].split('$$')[0].strip())
        cls.connection.commit()

    def setUp(self):
        self.addCleanup(self.clear)
        with patch('app.load_dotenv'):
            self.app=create_app({'TESTING':True,'SECRET_KEY':'test-only-secret'})
        self.client=self.app.test_client()
        for target in ('routes.auth.get_connection','routes.memberships.get_connection','routes.groups.get_connection'):
            p=patch(target,side_effect=self.connect); p.start(); self.addCleanup(p.stop)
        self.sql("INSERT INTO Users(user_id,name,email,password) VALUES (1,'Creator','creator@example.invalid',%s),(2,'Member','member@example.invalid',%s)", (generate_password_hash('TestPass!123'),generate_password_hash('TestPass!123')))
        self.sql("INSERT INTO Courses VALUES (1,'TEST','100','Test course')")
        self.sql("INSERT INTO StudyGroups(group_id,creator_id,course_id,group_name,maximum_size) VALUES (1,1,1,'Test group',2)")
        self.sql('INSERT INTO Participates VALUES (1,1)')

    def connect(self):
        return mysql.connector.connect(host=os.environ['SCHEMA_TEST_HOST'],port=int(os.environ['SCHEMA_TEST_PORT']),user=os.environ['SCHEMA_TEST_USER'],password=os.environ['SCHEMA_TEST_PASSWORD'],database=self.database_name,autocommit=False,time_zone='+00:00')

    def sql(self, query, params=()):
        with self.connection.cursor() as q:
            q.execute(query,params)
            result=q.fetchall() if q.with_rows else None
        self.connection.commit()
        return result

    def clear(self):
        self.connection.rollback()
        for table in ('StudyGroups','Takes','Courses','Users'):
            self.sql('DELETE FROM '+table)

    def identity(self, uid):
        with self.client.session_transaction() as s:
            s.clear(); s['user_id']=uid; s['name']='Test'; s['_csrf']='test-token'

    def post(self, url, **data):
        with self.client.session_transaction() as s:
            s.setdefault('_csrf','test-token'); token=s['_csrf']
        return self.client.post(url,data={'csrf_token':token,**data})

    def test_registration_login_logout(self):
        data=dict(name='New Student',email=' NEW@example.invalid ',password='TestPass!123',confirm_password='TestPass!123',year='first_year')
        self.assertEqual(self.post('/register',**data).status_code,302)
        rows=self.sql("SELECT email,password FROM Users WHERE email='new@example.invalid'")
        self.assertEqual(rows[0][0],'new@example.invalid')
        self.assertTrue(check_password_hash(rows[0][1],data['password']))
        self.assertEqual(self.post('/register',**data).status_code,409)
        self.assertEqual(self.post('/register',**{**data,'confirm_password':'wrong'}).status_code,400)
        self.assertEqual(self.post('/login',email=data['email'],password='wrong').status_code,401)
        self.assertEqual(self.post('/login',email=data['email'],password=data['password']).status_code,302)
        page=self.client.get('/my-groups')
        self.assertEqual(page.status_code,200); self.assertIn(b'action="/logout"',page.data)
        self.assertEqual(self.post('/logout').status_code,302)
        self.assertEqual(self.client.get('/my-groups').status_code,302)
        with self.client.session_transaction() as s:
            self.assertNotIn('user_id',s)

    def test_enrollment_and_course_template(self):
        self.identity(2)
        page=self.client.get('/my-courses'); self.assertEqual(page.status_code,200)
        self.assertIn(b'Test course',page.data)
        for _ in range(2): self.assertEqual(self.post('/my-courses/1/add').status_code,302)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM Takes')[0][0],1)
        self.assertEqual(self.post('/my-courses/999/add').status_code,404)
        self.assertEqual(self.post('/my-courses/1/remove').status_code,302)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM Takes')[0][0],0)

    def test_login_and_csrf_required(self):
        for path in ('/my-courses','/my-groups','/join-requests'):
            self.assertEqual(self.client.get(path).status_code,302)
        actions=('/logout','/my-courses/1/add','/my-courses/1/remove','/groups/1/join','/groups/1/leave','/groups/1/requests/1/approve','/groups/1/requests/1/reject')
        for path in actions:
            self.assertEqual(self.client.post(path).status_code,302)
        self.identity(2)
        for path in (*actions,'/login','/register'):
            self.assertEqual(self.client.post(path).status_code,400)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM JoinRequests')[0][0],0)

    def test_request_reject_retry_approve_and_authorization(self):
        self.identity(2)
        for _ in range(2): self.assertEqual(self.post('/groups/1/join').status_code,302)
        requests=self.sql('SELECT request_id FROM JoinRequests'); self.assertEqual(len(requests),1)
        rid=requests[0][0]
        for action in ('approve','reject'):
            self.assertEqual(self.post(f'/groups/1/requests/{rid}/{action}').status_code,403)
        self.identity(1)
        self.assertEqual(self.client.get('/join-requests').status_code,200)
        self.assertEqual(self.post(f'/groups/1/requests/{rid}/reject').status_code,302)
        self.identity(2); self.post('/groups/1/join')
        rid=self.sql("SELECT request_id FROM JoinRequests WHERE status='pending'")[0][0]
        self.identity(1)
        self.assertEqual(self.post(f'/groups/1/requests/{rid}/approve').status_code,302)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM Participates')[0][0],2)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM JoinRequests WHERE status='approved'")[0][0],1)
        self.post('/groups/1/leave')
        self.assertEqual(self.sql('SELECT COUNT(*) FROM Participates WHERE user_id=1')[0][0],1)

    def test_full_group_and_missing_group(self):
        self.sql('UPDATE StudyGroups SET maximum_size=1')
        self.identity(2)
        self.assertEqual(self.post('/groups/1/join').status_code,302)
        self.assertEqual(self.post('/groups/999/join').status_code,404)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM JoinRequests')[0][0],0)

    def test_leave_removes_only_future_campus_rsvps_winter_and_summer(self):
        for month, utc_hour in ((1,17),(7,16)):
            with self.subTest(month=month):
                self.sql('DELETE FROM StudySessions')
                self.sql('INSERT INTO Participates VALUES (2,1)')
                for hour in (11,15):
                    self.sql('INSERT INTO StudySessions(group_id,meeting_date,start_time,end_time) VALUES (1,%s,%s,%s)',(f'2026-{month:02d}-15',f'{hour}:00:00',f'{hour+1}:00:00'))
                self.sql("INSERT INTO SessionAttendance SELECT session_id,2,'attending' FROM StudySessions")
                self.identity(2)
                now=datetime(2026,month,15,utc_hour,tzinfo=timezone.utc)
                with patch('routes.memberships.datetime') as clock:
                    clock.now.side_effect=lambda zone: now.astimezone(zone)
                    self.assertEqual(self.post('/groups/1/leave').status_code,302)
                self.assertEqual(self.sql('SELECT COUNT(*) FROM Participates WHERE user_id=2')[0][0],0)
                remaining=self.sql('SELECT HOUR(S.start_time) FROM SessionAttendance A JOIN StudySessions S ON S.session_id=A.session_id')
                self.assertEqual(remaining,[(11,)])

    def test_group_management_and_capacity(self):
        self.identity(1)
        self.assertEqual(self.client.get('/groups/create').status_code, 200)
        data=dict(course_id='1',group_name='New group',maximum_size='3',
                  meeting_date='2027-01-02',start_time='14:00',end_time='15:00')
        response=self.post('/groups/create',**data)
        self.assertEqual(response.location,'/my-groups')
        gid=self.sql("SELECT group_id FROM StudyGroups WHERE group_name='New group'")[0][0]
        self.assertEqual(self.sql('SELECT user_id FROM Participates WHERE group_id=%s',(gid,)),[(1,)])
        self.assertEqual(self.sql('SELECT COUNT(*) FROM StudySessions WHERE group_id=%s',(gid,))[0][0],1)
        self.sql('INSERT INTO Participates VALUES (2,%s)',(gid,))
        self.post(f'/groups/{gid}/edit',**{**data,'maximum_size':'1'})
        self.assertEqual(self.sql('SELECT maximum_size FROM StudyGroups WHERE group_id=%s',(gid,))[0][0],3)
        self.assertEqual(self.post(f'/groups/{gid}/edit',**{**data,'group_name':'Edited'}).location,'/my-groups')
        self.assertEqual(self.sql('SELECT group_name FROM StudyGroups WHERE group_id=%s',(gid,))[0][0],'Edited')
        self.identity(2)
        self.assertEqual(self.client.get(f'/groups/{gid}/edit').status_code,403)
        self.assertEqual(self.post(f'/groups/{gid}/edit',**data).status_code,403)
        self.assertEqual(self.post(f'/groups/{gid}/delete').status_code,403)
        self.identity(1)
        self.assertEqual(self.post(f'/groups/{gid}/delete').location,'/groups')
        for table in ('StudyGroups','StudySessions','Participates'):
            self.assertEqual(self.sql(f'SELECT COUNT(*) FROM {table} WHERE group_id=%s',(gid,))[0][0],0)

    def test_discovery_join_control_tracks_membership_and_requests(self):
        self.assertIn(b'Log in to join',self.client.get('/groups').data)
        self.identity(2)
        page=self.client.get('/groups?department=TEST&availability=open')
        self.assertEqual(page.status_code,200)
        self.assertIn(b'action="/groups/1/join"',page.data)
        self.post('/groups/1/join')
        page=self.client.get('/groups')
        self.assertIn(b'Pending request',page.data)
        self.assertNotIn(b'action="/groups/1/join"',page.data)
        self.identity(1)
        self.assertIn(b'Already a member',self.client.get('/groups').data)
        self.sql("UPDATE JoinRequests SET status='rejected'")
        self.sql('UPDATE StudyGroups SET maximum_size=1')
        self.identity(2)
        self.assertIn(b'Group full',self.client.get('/groups').data)

    def test_collaboration_and_session_workflow(self):
        self.identity(1)
        data=dict(meeting_date='2030-01-02',start_time='14:00',end_time='15:00',location='Library')
        self.assertEqual(self.post('/groups/1/sessions',**data).status_code,302)
        sid=self.sql('SELECT session_id FROM StudySessions')[0][0]
        self.assertEqual(self.client.get('/groups/1').status_code,200)
        self.assertIn(b'Library',self.client.get('/my-groups').data)
        self.identity(2)
        self.assertEqual(self.client.get('/groups/1').status_code,403)
        self.assertEqual(self.post('/groups/1/messages',message_text='Not allowed').status_code,403)
        self.sql('INSERT INTO Participates VALUES (2,1)')
        self.assertEqual(self.post('/groups/1/sessions',**data).status_code,403)
        self.assertEqual(self.post('/groups/1/messages',message_text='<script>hello</script>').status_code,302)
        self.assertEqual(self.post('/groups/1/resources',resource_name='Notes',resource_url='https://example.org/notes').status_code,302)
        self.assertEqual(self.post('/groups/1/resources',resource_name='Bad',resource_url='javascript:alert(1)').status_code,400)
        for status in ('attending','maybe','not_attending'):
            self.assertEqual(self.post(f'/groups/1/sessions/{sid}/rsvp',attendance_status=status).status_code,302)
        self.assertEqual(self.sql('SELECT attendance_status FROM SessionAttendance'),[('not_attending',)])
        page=self.client.get('/groups/1')
        self.assertEqual(page.status_code,200)
        self.assertIn(b'&lt;script&gt;hello&lt;/script&gt;',page.data)
        self.assertIn(b'https://example.org/notes',page.data)
        self.assertEqual(self.post(f'/groups/1/sessions/{sid}/edit',**data).status_code,403)
        self.assertEqual(self.post(f'/groups/1/sessions/{sid}/delete').status_code,403)
        self.identity(1)
        self.assertEqual(self.post(f'/groups/1/sessions/{sid}/edit',**{**data,'location':'Clemons'}).status_code,302)
        self.assertEqual(self.sql('SELECT location FROM StudySessions'),[('Clemons',)])
        self.assertEqual(self.post(f'/groups/1/sessions/{sid}/delete').status_code,302)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM SessionAttendance'),[(0,)])

    def test_collaboration_validation_and_csrf(self):
        self.identity(1)
        paths=('/groups/1/messages','/groups/1/resources','/groups/1/sessions',
               '/groups/1/sessions/999/edit','/groups/1/sessions/999/delete','/groups/1/sessions/999/rsvp')
        for path in paths:
            self.assertEqual(self.client.post(path).status_code,400)
        self.assertEqual(self.post('/groups/1/messages',message_text='   ').status_code,400)
        data=dict(meeting_date='2030-01-02',start_time='15:00',end_time='14:00')
        self.assertEqual(self.post('/groups/1/sessions',**data).status_code,400)
        self.assertEqual(self.post('/groups/1/sessions/999/rsvp',attendance_status='bad').status_code,400)
        self.assertEqual(self.post('/groups/1/sessions/999/rsvp',attendance_status='attending').status_code,404)
        self.sql("INSERT INTO StudyGroups(group_id,creator_id,course_id,group_name,maximum_size) VALUES (2,1,1,'Other',2)")
        self.sql('INSERT INTO Participates VALUES (1,2)')
        self.sql("INSERT INTO StudySessions(group_id,meeting_date,start_time,end_time) VALUES (2,'2030-01-02','14:00','15:00')")
        sid=self.sql('SELECT session_id FROM StudySessions')[0][0]
        self.assertEqual(self.post(f'/groups/1/sessions/{sid}/delete').status_code,404)
        self.assertEqual(self.post(f'/groups/1/sessions/{sid}/rsvp',attendance_status='attending').status_code,404)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM StudySessions'),[(1,)])

    def test_schedule_filters_match_same_session(self):
        self.sql("INSERT INTO StudySessions(group_id,meeting_date,start_time,end_time,location) VALUES (1,'2030-01-02','14:00','15:00','Clemons'),(1,'2030-01-03','18:00','19:00','Shannon')")
        page=self.client.get('/groups?day=2&time_from=13:00&time_to=15:00&location=Clemons')
        self.assertEqual(page.status_code,200)
        self.assertIn(b'Test group',page.data)
        self.assertIn(b'2030-01-02',page.data)
        page=self.client.get('/groups?day=2&location=Shannon')
        self.assertNotIn(b'Test group',page.data)
        self.assertIn(b'No groups found',page.data)
        self.assertEqual(self.client.get('/groups?day=8').status_code,400)
        self.assertEqual(self.client.get('/groups?time_from=25:00').status_code,400)
