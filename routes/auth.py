"""Developer 3: authentication and shared session/CSRF helpers."""
import re
import secrets
from functools import wraps
from contextlib import contextmanager

from flask import (Blueprint, abort, current_app, flash, redirect,
                   render_template, request, session, url_for)
from mysql.connector import Error
from werkzeug.security import check_password_hash, generate_password_hash
from db import get_connection

auth_bp = Blueprint("auth", __name__)
YEARS = ("first_year", "second_year", "third_year", "fourth_year", "graduate", "other")


@contextmanager
def database():
    """One connection/cursor per operation; rollback on errors."""
    conn = get_connection()
    cursor = None
    try:
        cursor = conn.cursor(dictionary=True, buffered=True)
        yield conn, cursor
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()


@auth_bp.app_context_processor
def shared_template_helpers():
    return {"csrf_token": csrf_token}


def csrf_token():
    if not current_app.secret_key:
        return ""
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]


def require_csrf():
    if not current_app.secret_key:
        abort(503)
    expected = session.get("_csrf", "")
    supplied = request.form.get("csrf_token", "")
    if not expected or not secrets.compare_digest(expected.encode(), supplied.encode()):
        abort(400, "Invalid CSRF token.")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)
    return wrapped


@auth_bp.app_errorhandler(Error)
@auth_bp.app_errorhandler(RuntimeError)
def database_error(error):
    current_app.logger.error("Application operation failed: %s", type(error).__name__)
    return "The service is temporarily unavailable. Please try again.", 503


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        require_csrf()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if len(email) > 254 or not password or len(password) > 1024:
            flash("Invalid email or password.", "error")
            return render_template("login.html"), 400
        with database() as (_, cursor):
            cursor.execute("SELECT user_id, name, password FROM Users WHERE email=%s", (email,))
            user = cursor.fetchone()
        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["user_id"]
            session["name"] = user["name"]
            flash("Welcome back!")
            return redirect(url_for("memberships.my_groups"))
        flash("Invalid email or password.", "error")
        return render_template("login.html"), 401
    return render_template("login.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        require_csrf()
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        year = request.form.get("year", "") or None
        major = request.form.get("major", "").strip() or None
        if (not 1 <= len(name) <= 100 or len(email) > 254
                or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
                or not 8 <= len(password) <= 128
                or password != request.form.get("confirm_password")
                or (year is not None and year not in YEARS)
                or (major and len(major) > 100)):
            flash("Check your fields. Passwords must match and contain 8–128 characters.", "error")
            return render_template("register.html", years=YEARS), 400
        try:
            with database() as (_, cursor):
                cursor.execute(
                    "INSERT INTO Users (name,email,password,year,major) VALUES (%s,%s,%s,%s,%s)",
                    (name, email, generate_password_hash(password), year, major))
        except Error as error:
            if error.errno != 1062:
                raise
            flash("An account with that email already exists.", "error")
            return render_template("register.html", years=YEARS), 409
        flash("Account created. Please log in.")
        return redirect(url_for("auth.login"))
    return render_template("register.html", years=YEARS)


@auth_bp.post("/logout")
@login_required
def logout():
    require_csrf()
    session.clear()
    return redirect(url_for("auth.login"))
