"""Developer 3: course enrollment and membership page skeletons."""

from flask import Blueprint, render_template

memberships_bp = Blueprint("memberships", __name__)


@memberships_bp.get("/my-groups")
def my_groups():
    # TODO (Memberships): Implement the authenticated student's group dashboard
    # and join/leave/request actions with authorization and CSRF protection.
    return render_template("under_development.html", page_name="My groups")


@memberships_bp.get("/my-courses")
def my_courses():
    # TODO (Memberships): Query Takes for the authenticated user and implement
    # CSRF-protected add/remove endpoints with validated course IDs.
    return render_template("under_development.html", page_name="My courses")
