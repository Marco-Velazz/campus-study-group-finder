"""Developer 3: enrollment, membership, and join-request actions."""
from datetime import datetime
from zoneinfo import ZoneInfo

from flask import Blueprint, abort, flash, redirect, render_template, session, url_for
from mysql.connector import Error
from db import get_connection
from database.membership import approve_join_request
from routes.auth import database, login_required, require_csrf

memberships_bp = Blueprint("memberships", __name__)


def lock_group(cursor, group_id):
    cursor.execute("SELECT creator_id, maximum_size FROM StudyGroups WHERE group_id=%s FOR UPDATE", (group_id,))
    group = cursor.fetchone()
    if not group:
        abort(404)
    return group


def back(endpoint, message, category="success"):
    flash(message, category)
    return redirect(url_for(endpoint))


@memberships_bp.get("/my-courses")
@login_required
def my_courses():
    with database() as (_, cursor):
        cursor.execute("""SELECT C.*, EXISTS(SELECT 1 FROM Takes T
                       WHERE T.course_id=C.course_id AND T.user_id=%s) AS enrolled
                       FROM Courses C ORDER BY department, course_number""", (session["user_id"],))
        courses = cursor.fetchall()
    return render_template("my_courses.html", courses=courses)


@memberships_bp.post("/my-courses/<int:course_id>/add")
@login_required
def add_course(course_id):
    require_csrf()
    try:
        with database() as (_, cursor):
            cursor.execute("SELECT course_id FROM Courses WHERE course_id=%s", (course_id,))
            if not cursor.fetchone():
                abort(404)
            cursor.execute("INSERT INTO Takes (user_id,course_id) VALUES (%s,%s)",
                           (session["user_id"], course_id))
    except Error as error:
        if error.errno != 1062:
            raise
        return back("memberships.my_courses", "You already take this course.", "error")
    return back("memberships.my_courses", "Course added.")


@memberships_bp.post("/my-courses/<int:course_id>/remove")
@login_required
def remove_course(course_id):
    require_csrf()
    with database() as (_, cursor):
        cursor.execute("DELETE FROM Takes WHERE user_id=%s AND course_id=%s",
                       (session["user_id"], course_id))
    return back("memberships.my_courses", "Course removed from your list.")


@memberships_bp.get("/my-groups")
@login_required
def my_groups():
    uid = session["user_id"]
    with database() as (_, cursor):
        cursor.execute("""SELECT G.group_id,G.group_name,G.topic,G.creator_id,G.maximum_size,
                       C.department,C.course_number,
                       (SELECT COUNT(*) FROM Participates P WHERE P.group_id=G.group_id) AS member_count
                       FROM StudyGroups G JOIN Courses C ON C.course_id=G.course_id
                       JOIN Participates P ON G.group_id=P.group_id WHERE P.user_id=%s
                       ORDER BY G.group_name""", (uid,))
        groups = cursor.fetchall()
        # Also provide discovery here while Developer 2 builds their page.
        cursor.execute("""SELECT G.group_id,G.group_name,
                       (SELECT COUNT(*) FROM Participates P WHERE P.group_id=G.group_id) AS member_count,
                       G.maximum_size, EXISTS(SELECT 1 FROM JoinRequests J WHERE
                       J.group_id=G.group_id AND J.user_id=%s AND J.status='pending') AS pending
                       FROM StudyGroups G WHERE NOT EXISTS (SELECT 1 FROM Participates P
                       WHERE P.group_id=G.group_id AND P.user_id=%s) AND G.creator_id<>%s ORDER BY G.group_name""",
                       (uid, uid, uid))
        available = cursor.fetchall()
        cursor.execute("""SELECT J.request_id,J.status,J.requested_at,G.group_name
                       FROM JoinRequests J JOIN StudyGroups G ON G.group_id=J.group_id
                       WHERE J.user_id=%s ORDER BY J.requested_at DESC,J.request_id DESC""", (uid,))
        history = cursor.fetchall()
        cursor.execute("""SELECT S.*, G.group_name FROM StudySessions S
                       JOIN StudyGroups G ON G.group_id=S.group_id
                       JOIN Participates P ON P.group_id=S.group_id
                       WHERE P.user_id=%s AND TIMESTAMP(S.meeting_date,S.start_time)>%s
                       ORDER BY S.meeting_date,S.start_time,S.session_id""",
                       (uid, datetime.now(ZoneInfo('America/New_York')).replace(tzinfo=None)))
        upcoming = cursor.fetchall()
    return render_template("my_groups.html", groups=groups, available=available, history=history, upcoming=upcoming)


@memberships_bp.post("/groups/<int:group_id>/join")
@login_required
def request_join(group_id):
    require_csrf()
    uid = session["user_id"]
    with database() as (_, cursor):
        group = lock_group(cursor, group_id)
        cursor.execute("SELECT user_id FROM Participates WHERE group_id=%s FOR UPDATE", (group_id,))
        members = [row["user_id"] for row in cursor.fetchall()]
        if uid in members or uid == group["creator_id"]:
            return back("memberships.my_groups", "You already belong to this group.", "error")
        if len(members) >= group["maximum_size"]:
            return back("memberships.my_groups", "This group is full.", "error")
        cursor.execute("""SELECT request_id FROM JoinRequests WHERE group_id=%s AND user_id=%s
                       AND status='pending' FOR UPDATE""", (group_id, uid))
        if cursor.fetchone():
            return back("memberships.my_groups", "You already have a pending request.", "error")
        cursor.execute("INSERT INTO JoinRequests (user_id,group_id,status) VALUES (%s,%s,'pending')",
                       (uid, group_id))
    return back("memberships.my_groups", "Join request submitted.")


@memberships_bp.post("/groups/<int:group_id>/leave")
@login_required
def leave_group(group_id):
    require_csrf()
    uid = session["user_id"]
    with database() as (_, cursor):
        group = lock_group(cursor, group_id)
        if group["creator_id"] == uid:
            return back("memberships.my_groups", "Group creators cannot leave their own group.", "error")
        cursor.execute("DELETE FROM Participates WHERE user_id=%s AND group_id=%s", (uid, group_id))
        if not cursor.rowcount:
            return back("memberships.my_groups", "You are not a member.", "error")
        cursor.execute("""DELETE A FROM SessionAttendance A JOIN StudySessions S
                       ON S.session_id=A.session_id WHERE A.user_id=%s AND S.group_id=%s
                       AND TIMESTAMP(S.meeting_date,S.start_time)>%s""",
                       (uid, group_id, datetime.now(ZoneInfo("America/New_York")).replace(tzinfo=None)))
    return back("memberships.my_groups", "You left the group.")


@memberships_bp.get("/join-requests")
@login_required
def join_requests():
    with database() as (_, cursor):
        cursor.execute("""SELECT J.request_id,J.group_id,J.requested_at,U.name,G.group_name
                       FROM JoinRequests J JOIN Users U ON U.user_id=J.user_id
                       JOIN StudyGroups G ON G.group_id=J.group_id
                       WHERE G.creator_id=%s AND J.status='pending'
                       ORDER BY J.requested_at,J.request_id""", (session["user_id"],))
        pending = cursor.fetchall()
    return render_template("join_requests.html", pending=pending)


@memberships_bp.post("/groups/<int:group_id>/requests/<int:request_id>/approve")
@login_required
def approve_request(group_id, request_id):
    require_csrf()
    conn = get_connection()
    try:
        approve_join_request(conn, session["user_id"], group_id, request_id)
    except Error as error:
        if error.errno == 30004:
            abort(403)
        if error.errno in (30003, 30005):
            abort(404)
        messages = {30002: "Invalid request.", 30006: "Request is no longer pending.",
                    30007: "Student is already a member.", 30008: "Creator membership is missing.",
                    30009: "This group is full."}
        if error.errno not in messages:
            raise
        return back("memberships.join_requests", messages[error.errno], "error")
    finally:
        conn.close()
    return back("memberships.join_requests", "Request approved.")


@memberships_bp.post("/groups/<int:group_id>/requests/<int:request_id>/reject")
@login_required
def reject_request(group_id, request_id):
    require_csrf()
    with database() as (_, cursor):
        group = lock_group(cursor, group_id)
        if group["creator_id"] != session["user_id"]:
            abort(403)
        cursor.execute("SELECT status FROM JoinRequests WHERE group_id=%s AND request_id=%s FOR UPDATE",
                       (group_id, request_id))
        row = cursor.fetchone()
        if not row:
            abort(404)
        if row["status"] != "pending":
            return back("memberships.join_requests", "Request is no longer pending.", "error")
        cursor.execute("UPDATE JoinRequests SET status='rejected' WHERE request_id=%s", (request_id,))
    return back("memberships.join_requests", "Request rejected.")
