"""Member collaboration and creator-managed study sessions."""
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from routes.auth import database, login_required, require_csrf

collaboration_bp = Blueprint('collaboration', __name__)


def access(cursor, group_id, creator=False, write=False):
    cursor.execute('SELECT * FROM StudyGroups WHERE group_id=%s' + (' FOR UPDATE' if write else ''), (group_id,))
    group = cursor.fetchone()
    if not group:
        abort(404)
    cursor.execute('SELECT user_id FROM Participates WHERE group_id=%s AND user_id=%s', (group_id, session['user_id']))
    if not cursor.fetchone() or (creator and group['creator_id'] != session['user_id']):
        abort(403)
    return group


def back(group_id):
    return redirect(url_for('collaboration.group_details', group_id=group_id))


def text_field(name, limit):
    value = request.form.get(name, '').strip()
    if not value or len(value) > limit:
        abort(400, f'{name.replace("_", " ").title()} must contain 1–{limit} characters.')
    return value


@collaboration_bp.get('/groups/<int:group_id>')
@login_required
def group_details(group_id):
    with database() as (_, q):
        group = access(q, group_id)
        q.execute('SELECT U.user_id,U.name FROM Participates P JOIN Users U ON U.user_id=P.user_id WHERE P.group_id=%s ORDER BY U.name', (group_id,))
        members = q.fetchall()
        q.execute('SELECT S.*, A.attendance_status FROM StudySessions S LEFT JOIN SessionAttendance A ON A.session_id=S.session_id AND A.user_id=%s WHERE S.group_id=%s ORDER BY meeting_date,start_time', (session['user_id'], group_id))
        sessions = q.fetchall()
        now = datetime.now(ZoneInfo('America/New_York')).replace(tzinfo=None)
        for item in sessions:
            item['upcoming'] = datetime.combine(item['meeting_date'], datetime.min.time()) + item['start_time'] > now
            item['start_input'] = str(item['start_time']).zfill(8)[:5]
            item['end_input'] = str(item['end_time']).zfill(8)[:5]
        q.execute('SELECT A.session_id,A.attendance_status,U.name FROM SessionAttendance A JOIN StudySessions S ON S.session_id=A.session_id JOIN Users U ON U.user_id=A.user_id WHERE S.group_id=%s ORDER BY U.name', (group_id,))
        attendance = q.fetchall()
        q.execute('SELECT M.*,U.name FROM GroupMessages M JOIN Users U ON U.user_id=M.sender_id WHERE M.group_id=%s ORDER BY sent_at,message_id', (group_id,))
        messages = q.fetchall()
        q.execute('SELECT R.*,U.name FROM StudyResources R JOIN Users U ON U.user_id=R.uploader_id WHERE R.group_id=%s ORDER BY uploaded_at,resource_id', (group_id,))
        resources = q.fetchall()
    return render_template('group_details.html', group=group, members=members, sessions=sessions, attendance=attendance, messages=messages, resources=resources)


@collaboration_bp.post('/groups/<int:group_id>/messages')
@login_required
def add_message(group_id):
    require_csrf()
    value = text_field('message_text', 5000)
    with database() as (_, q):
        access(q, group_id, write=True)
        q.execute('INSERT INTO GroupMessages(group_id,sender_id,message_text) VALUES (%s,%s,%s)', (group_id, session['user_id'], value))
    return back(group_id)


@collaboration_bp.post('/groups/<int:group_id>/resources')
@login_required
def add_resource(group_id):
    require_csrf()
    name = text_field('resource_name', 200)
    url = text_field('resource_url', 2048)
    try:
        parsed = urlsplit(url)
        valid = parsed.scheme.lower() in ('http', 'https') and parsed.hostname and not parsed.username and not parsed.password and not any(c.isspace() or ord(c)<32 for c in url)
        parsed.port
    except ValueError:
        valid = False
    if not valid:
        abort(400, 'Use a valid HTTP or HTTPS resource URL.')
    with database() as (_, q):
        access(q, group_id, write=True)
        q.execute('INSERT INTO StudyResources(group_id,uploader_id,resource_name,resource_url) VALUES (%s,%s,%s,%s)', (group_id, session['user_id'], name, url))
    return back(group_id)


@collaboration_bp.post('/groups/<int:group_id>/sessions')
@collaboration_bp.post('/groups/<int:group_id>/sessions/<int:session_id>/edit')
@login_required
def save_session(group_id, session_id=None):
    require_csrf()
    try:
        day = datetime.strptime(request.form.get('meeting_date',''), '%Y-%m-%d').date()
        start = datetime.strptime(request.form.get('start_time',''), '%H:%M').time()
        end = datetime.strptime(request.form.get('end_time',''), '%H:%M').time()
        if day.year < 1000 or end <= start:
            raise ValueError()
    except ValueError:
        abort(400, 'Enter a valid date and times, with end after start on the same day.')
    location = request.form.get('location','').strip()
    if len(location)>200:
        abort(400, 'Location must be 200 characters or fewer.')
    with database() as (_, q):
        access(q, group_id, creator=True, write=True)
        if session_id is None:
            q.execute('INSERT INTO StudySessions(group_id,meeting_date,start_time,end_time,location) VALUES (%s,%s,%s,%s,%s)', (group_id, day, start, end, location or None))
        else:
            find_session(q, group_id, session_id)
            q.execute('UPDATE StudySessions SET meeting_date=%s,start_time=%s,end_time=%s,location=%s WHERE session_id=%s AND group_id=%s', (day,start,end,location or None,session_id,group_id))
    flash('Session saved.')
    return back(group_id)


def find_session(q, group_id, session_id):
    q.execute('SELECT session_id FROM StudySessions WHERE group_id=%s AND session_id=%s FOR UPDATE', (group_id,session_id))
    if not q.fetchone():
        abort(404)


@collaboration_bp.post('/groups/<int:group_id>/sessions/<int:session_id>/delete')
@login_required
def delete_session(group_id, session_id):
    require_csrf()
    with database() as (_, q):
        access(q, group_id, creator=True, write=True)
        find_session(q, group_id, session_id)
        q.execute('DELETE FROM StudySessions WHERE session_id=%s AND group_id=%s',(session_id,group_id))
    return back(group_id)


@collaboration_bp.post('/groups/<int:group_id>/sessions/<int:session_id>/rsvp')
@login_required
def rsvp(group_id, session_id):
    require_csrf()
    status = request.form.get('attendance_status','')
    if status not in ('attending','maybe','not_attending','clear'):
        abort(400, 'Choose a valid attendance response.')
    with database() as (_, q):
        access(q, group_id, write=True)
        find_session(q, group_id, session_id)
        if status == 'clear':
            q.execute('DELETE FROM SessionAttendance WHERE session_id=%s AND user_id=%s',(session_id,session['user_id']))
        else:
            q.execute('INSERT INTO SessionAttendance(session_id,user_id,attendance_status) VALUES (%s,%s,%s) ON DUPLICATE KEY UPDATE attendance_status=%s',(session_id,session['user_id'],status,status))
    return back(group_id)
