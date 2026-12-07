"""Developer 2: group discovery and management page skeletons."""

from datetime import datetime

import mysql.connector

from flask import (
    abort,
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from db import get_connection
from routes.auth import csrf_token, require_csrf

groups_bp = Blueprint("groups", __name__)

def authenticated_user_id():
    return session.get("user_id")

def require_login():
    user_id = authenticated_user_id()
    if user_id is None:
        flash("Please log in before managing study groups.", "error")
        return None
    return user_id

def positive_integer(value):
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None

def validate_optional_text(value, field_name, maximum_length):
    value = (value or "").strip()
    if len(value) > maximum_length:
        return None, f"{field_name} must be {maximum_length} characters or fewer."
    return value or None, None


def load_courses(connection):
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT course_id, department, course_number, course_name
            FROM Courses
            ORDER BY department, course_number
            """
        )
        return cursor.fetchall()
    finally:
        cursor.close()

@groups_bp.get("/groups")
def find_groups():
    # TODO (Core Study Groups): Implement group discovery and filtering.
    course_id = positive_integer(request.args.get("course_id"))
    department = (request.args.get("department") or "").strip()
    topic = (request.args.get("topic") or "").strip()
    availability = request.args.get("availability", "all")

    day = request.args.get('day', '')
    time_from = request.args.get('time_from', '')
    time_to = request.args.get('time_to', '')
    location = request.args.get('location', '').strip()
    if day and day not in tuple(str(i) for i in range(7)):
        abort(400, 'Choose a valid weekday.')
    try:
        for value in (time_from, time_to):
            if value:
                datetime.strptime(value, '%H:%M')
        if time_from and time_to and time_from > time_to:
            raise ValueError()
    except ValueError:
        abort(400, 'Enter a valid time range.')
    if len(location) > 200:
        abort(400, 'Location is too long.')
    schedule_conditions = []
    schedule_params = []
    for value, clause in ((day, 'WEEKDAY(candidate.meeting_date)=%s'),
                          (time_from, 'candidate.start_time>=%s'),
                          (time_to, 'candidate.start_time<=%s'),
                          (location, 'candidate.location LIKE %s')):
        if value:
            schedule_conditions.append(clause)
            schedule_params.append('%'+value+'%' if clause.endswith('LIKE %s') else value)

    connection = None
    cursor = None
    groups = []
    courses = []
    departments = []

    try:
        connection = get_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT DISTINCT department
            FROM Courses
            WHERE department IN (
                SELECT DISTINCT department
                FROM Courses
            )
            ORDER BY department
            """
        )
        departments = [row["department"] for row in cursor.fetchall()]

        cursor.execute(
            """
            SELECT course_id, department, course_number, course_name
            FROM Courses
            ORDER BY department, course_number
            """
        )
        courses = cursor.fetchall()

        sql = """
            SELECT
                sg.group_id,
                sg.group_name,
                sg.description,
                sg.topic,
                sg.maximum_size,
                S.meeting_date, S.start_time, S.end_time, S.location,
                c.course_id,
                c.department,
                c.course_number,
                c.course_name,
                u.user_id AS creator_id,
                u.name AS creator_name,
                COUNT(DISTINCT p.user_id) AS member_count,
                EXISTS(SELECT 1 FROM Participates mine
                       WHERE mine.group_id = sg.group_id AND mine.user_id = %s) AS is_member,
                EXISTS(SELECT 1 FROM JoinRequests pending
                       WHERE pending.group_id = sg.group_id AND pending.user_id = %s
                       AND pending.status = 'pending') AS pending
            FROM StudyGroups sg
            JOIN Courses c ON c.course_id = sg.course_id
            JOIN Users u ON u.user_id = sg.creator_id
            LEFT JOIN Participates p ON p.group_id = sg.group_id
            LEFT JOIN StudySessions S ON S.session_id = (
                SELECT candidate.session_id FROM StudySessions candidate
                WHERE candidate.group_id=sg.group_id
                {schedule_filter}
                ORDER BY candidate.meeting_date, candidate.start_time, candidate.session_id LIMIT 1
            )
            WHERE 1 = 1
        """.format(schedule_filter=(' AND ' + ' AND '.join(schedule_conditions)) if schedule_conditions else '')
        parameters = [authenticated_user_id(), authenticated_user_id(), *schedule_params]
        if schedule_conditions:
            sql += " AND S.session_id IS NOT NULL"

        if course_id:
            sql += " AND c.course_id = %s"
            parameters.append(course_id)
        if department:
            sql += " AND c.department = %s"
            parameters.append(department)

        if topic:
            sql += " AND sg.topic LIKE %s"
            parameters.append(f"%{topic}%")

        sql += """
            GROUP BY
                sg.group_id, sg.group_name, sg.description, sg.topic,
                sg.maximum_size, c.course_id, c.department,
                c.course_number, c.course_name, u.user_id, u.name,
                S.meeting_date, S.start_time, S.end_time, S.location
        """

        if availability == "open":
            sql += " HAVING COUNT(DISTINCT p.user_id) < sg.maximum_size"
        elif availability == "full":
            sql += " HAVING COUNT(DISTINCT p.user_id) >= sg.maximum_size"

        sql += " ORDER BY c.department, c.course_number, sg.group_name"

        cursor.execute(sql, tuple(parameters))
        groups = cursor.fetchall()

    except RuntimeError:
        # Allows database-free route previews without a database configuration.
        flash("Database configuration is unavailable in this preview.", "error")
    except mysql.connector.Error:
        flash("Study groups could not be loaded. Please try again.", "error")
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None:
            connection.close()

    return render_template(
        "groups/find_groups.html",
        groups=groups,
        courses=courses,
        departments=departments,
        selected_course_id=course_id,
        selected_department=department,
        selected_topic=topic,
        selected_availability=availability,
        selected_day=day, selected_time_from=time_from, selected_time_to=time_to, selected_location=location,
    )


@groups_bp.route("/groups/create", methods=["GET", "POST"])
def create_group():
    # TODO (Core Study Groups): Require authentication; validate a CSRF-protected
    # POST and atomically insert StudyGroups plus the initial StudySessions row.
    # Coordinate creator participation policy with Memberships.
    user_id = require_login()
    if user_id is None:
        return redirect(url_for("auth.login"))

    connection = None
    cursor = None

    if request.method == "GET":
        try:
            connection = get_connection()
            courses = load_courses(connection)
        except (RuntimeError, mysql.connector.Error):
            courses = []
            flash("Courses could not be loaded. Please try again.", "error")
        finally:
            if cursor is not None:
                cursor.close()
            if connection is not None:
                connection.close()

        return render_template(
            "groups/create_group.html",
            courses=courses,
            groups_csrf_token=csrf_token(),
            form={},
        )

    require_csrf()

    course_id = positive_integer(request.form.get("course_id"))
    maximum_size = positive_integer(request.form.get("maximum_size"))
    meeting_date_text = (request.form.get("meeting_date") or "").strip()
    start_time_text = (request.form.get("start_time") or "").strip()
    end_time_text = (request.form.get("end_time") or "").strip()

    group_name, name_error = validate_optional_text(
        request.form.get("group_name"),
        "Group name",
        150,
    )
    description, description_error = validate_optional_text(
        request.form.get("description"),
        "Description",
        10000,
    )
    topic, topic_error = validate_optional_text(
        request.form.get("topic"),
        "Topic",
        150,
    )
    location, location_error = validate_optional_text(
        request.form.get("location"),
        "Location",
        200,
    )

    errors = [
        error
        for error in (
            name_error,
            description_error,
            topic_error,
            location_error,
        )
        if error
    ]

    if not course_id:
        errors.append("Select a valid course.")
    if not maximum_size:
        errors.append("Maximum size must be a positive whole number.")
    if not group_name:
        errors.append("Group name is required.")

    meeting_date = None
    start_time = None
    end_time = None

    try:
        meeting_date = datetime.strptime(meeting_date_text, "%Y-%m-%d").date()
    except ValueError:
        errors.append("Meeting date is required and must use YYYY-MM-DD.")

    try:
        start_time = datetime.strptime(start_time_text, "%H:%M").time()
    except ValueError:
        errors.append("Start time is required and must use HH:MM.")

    try:
        end_time = datetime.strptime(end_time_text, "%H:%M").time()
    except ValueError:
        errors.append("End time is required and must use HH:MM.")

    if start_time and end_time and end_time <= start_time:
        errors.append("End time must be later than start time.")

    form = dict(request.form)
    
    if errors:
        try:
            connection = get_connection()
            courses = load_courses(connection)
        except (RuntimeError, mysql.connector.Error):
            courses = []
        finally:
            if connection is not None:
                connection.close()

        for error in errors:
            flash(error, "error")

        return (
            render_template(
                "groups/create_group.html",
                courses=courses,
                groups_csrf_token=csrf_token(),
                form=form,
            ),
            400,
        )
    try:
        connection = get_connection()
        cursor = connection.cursor(dictionary=True)
        connection.start_transaction()

        cursor.execute(
            "SELECT course_id FROM Courses WHERE course_id = %s",
            (course_id,),
        )
        if cursor.fetchone() is None:
            flash("The selected course no longer exists.", "error")
            return (
                render_template(
                    "groups/create_group.html",
                    courses=load_courses(connection),
                    groups_csrf_token=csrf_token(),
                    form=form,
                ),
                400,
            )

        cursor.execute(
            """
            INSERT INTO StudyGroups
                (creator_id, course_id, group_name, description, topic, maximum_size)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                user_id,
                course_id,
                group_name,
                description,
                topic,
                maximum_size,
            ),
        )
        group_id = cursor.lastrowid

        cursor.execute(
            "INSERT INTO Participates (user_id, group_id) VALUES (%s, %s)",
            (user_id, group_id),
        )
        cursor.execute(
            """
            INSERT INTO StudySessions
                (group_id, meeting_date, start_time, end_time, location)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                group_id,
                meeting_date,
                start_time,
                end_time,
                location,
            ),
        )

        connection.commit()
        flash("Study group created.", "success")
        return redirect(url_for("memberships.my_groups"))

    except mysql.connector.IntegrityError:
        if connection is not None:
            connection.rollback()
        flash("The group could not be created. Check the entered information.", "error")
        return redirect(url_for("groups.create_group"))

    except mysql.connector.Error:
        if connection is not None:
            connection.rollback()
        flash("The study group could not be created. Please try again.", "error")
        return redirect(url_for("groups.create_group"))

    except RuntimeError:
        flash("Database configuration is unavailable.", "error")
        return redirect(url_for("groups.create_group"))

    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None:
            connection.close()


@groups_bp.route("/groups/<int:group_id>/edit", methods=["GET", "POST"])
def edit_group(group_id):
    # TODO (Core Study Groups): SELECT by ID; enforce creator authorization on
    # both GET and future update/delete handlers. Define session edit semantics.
    user_id = require_login()
    if user_id is None:
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        require_csrf()

    connection = None
    cursor = None

    try:
        connection = get_connection()
        cursor = connection.cursor(dictionary=True)

        if request.method == "GET":
            cursor.execute(
                """
                SELECT
                    sg.*,
                    c.department,
                    c.course_number,
                    c.course_name,
                    COUNT(DISTINCT p.user_id) AS member_count
                FROM StudyGroups sg
                JOIN Courses c ON c.course_id = sg.course_id
                LEFT JOIN Participates p ON p.group_id = sg.group_id
                WHERE sg.group_id = %s
                GROUP BY
                    sg.group_id, sg.creator_id, sg.course_id,
                    sg.group_name, sg.description, sg.topic,
                    sg.maximum_size, c.department,
                    c.course_number, c.course_name
                """,
                (group_id,),
            )
            group = cursor.fetchone()

            if group is None:
                abort(404)
            if group["creator_id"] != user_id:
                abort(403)

            courses = load_courses(connection)
            return render_template(
                "groups/edit_group.html",
                group=group,
                courses=courses,
                groups_csrf_token=csrf_token(),
            )

        connection.start_transaction()

        cursor.execute(
            "SELECT creator_id, maximum_size FROM StudyGroups "
            "WHERE group_id = %s FOR UPDATE",
            (group_id,),
        )
        current = cursor.fetchone()

        if current is None:
            abort(404)
        if current["creator_id"] != user_id:
            abort(403)

        cursor.execute(
            "SELECT COUNT(*) AS member_count FROM Participates "
            "WHERE group_id = %s",
            (group_id,),
        )
        member_count = cursor.fetchone()["member_count"]

        course_id = positive_integer(request.form.get("course_id"))
        maximum_size = positive_integer(request.form.get("maximum_size"))

        group_name, name_error = validate_optional_text(
            request.form.get("group_name"),
            "Group name",
            150,
        )
        description, description_error = validate_optional_text(
            request.form.get("description"),
            "Description",
            10000,
        )
        topic, topic_error = validate_optional_text(
            request.form.get("topic"),
            "Topic",
            150,
        )

        errors = [
            error
            for error in (name_error, description_error, topic_error)
            if error
        ]

        if not course_id:
            errors.append("Select a valid course.")
        if not group_name:
            errors.append("Group name is required.")
        if maximum_size is None:
            errors.append("Maximum size must be a positive whole number.")
        elif maximum_size < member_count:
            errors.append(
                f"Maximum size cannot be lower than the current "
                f"{member_count} members."
            )

        cursor.execute(
            "SELECT course_id FROM Courses WHERE course_id = %s",
            (course_id,),
        )
        if course_id and cursor.fetchone() is None:
            errors.append("The selected course no longer exists.")

        if errors:
            connection.rollback()
            for error in errors:
                flash(error, "error")
            return redirect(url_for("groups.edit_group", group_id=group_id))

        cursor.execute(
            """
            UPDATE StudyGroups
            SET course_id = %s,
                group_name = %s,
                description = %s,
                topic = %s,
                maximum_size = %s
            WHERE group_id = %s
            """,
            (
                course_id,
                group_name,
                description,
                topic,
                maximum_size,
                group_id,
            ),
        )

        connection.commit()
        flash("Study group updated.", "success")
        return redirect(url_for("memberships.my_groups"))

    except mysql.connector.IntegrityError:
        if connection is not None:
            connection.rollback()
        flash("The group could not be updated. Check the entered information.", "error")
        return redirect(url_for("groups.edit_group", group_id=group_id))

    except mysql.connector.Error:
        if connection is not None:
            connection.rollback()
        flash("The group could not be updated. Please try again.", "error")
        return redirect(url_for("groups.edit_group", group_id=group_id))

    except RuntimeError:
        flash("Database configuration is unavailable.", "error")
        return redirect(url_for("groups.edit_group", group_id=group_id))

    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None:
            connection.close()

@groups_bp.post("/groups/<int:group_id>/delete")
def delete_group(group_id):
    user_id = require_login()
    if user_id is None:
        return redirect(url_for("auth.login"))

    require_csrf()

    connection = None
    cursor = None

    try:
        connection = get_connection()
        cursor = connection.cursor(dictionary=True)
        connection.start_transaction()

        cursor.execute(
            "SELECT creator_id FROM StudyGroups "
            "WHERE group_id = %s FOR UPDATE",
            (group_id,),
        )
        group = cursor.fetchone()

        if group is None:
            connection.rollback()
            abort(404)

        if group["creator_id"] != user_id:
            connection.rollback()
            abort(403)

        cursor.execute(
            "DELETE FROM StudyGroups WHERE group_id = %s",
            (group_id,),
        )

        connection.commit()
        flash("Study group deleted.", "success")
        return redirect(url_for("groups.find_groups"))

    except mysql.connector.Error:
        if connection is not None:
            connection.rollback()
        flash("The group could not be deleted. Please try again.", "error")
        return redirect(url_for("groups.find_groups"))

    except RuntimeError:
        if connection is not None:
            connection.rollback()
        flash("Database configuration is unavailable.", "error")
        return redirect(url_for("groups.find_groups"))

    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None:
            connection.close()
