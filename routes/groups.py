"""Developer 2: group discovery and management page skeletons."""

from flask import Blueprint, render_template

groups_bp = Blueprint("groups", __name__)


@groups_bp.get("/groups")
def find_groups():
    # TODO (Core Study Groups): Implement group discovery and filtering.
    return render_template("under_development.html", page_name="Find study groups")


@groups_bp.get("/groups/create")
def create_group():
    # TODO (Core Study Groups): Require authentication; validate a CSRF-protected
    # POST and atomically insert StudyGroups plus the initial StudySessions row.
    # Coordinate creator participation policy with Memberships.
    return render_template("under_development.html", page_name="Create a group")


@groups_bp.get("/groups/<int:group_id>/edit")
def edit_group(group_id):
    # TODO (Core Study Groups): SELECT by ID; enforce creator authorization on
    # both GET and future update/delete handlers. Define session edit semantics.
    return render_template("under_development.html", page_name="Edit group")
