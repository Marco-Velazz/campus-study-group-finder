"""Developer 4: group details and collaboration page skeleton."""

from flask import Blueprint, render_template

collaboration_bp = Blueprint("collaboration", __name__)


@collaboration_bp.get("/groups/<int:group_id>")
def group_details(group_id):
    # TODO (Collaboration): Load group, members, sessions, attendance, messages,
    # and resources using parameterized SELECTs. Enforce visibility by membership.
    # Add CSRF-protected session/message/resource/RSVP POST handlers. Validate
    # resource URLs (http/https only), text lengths, dates, and allowed statuses.
    # Memberships owns join-request mutations; this module owns their interface.
    return render_template("under_development.html", page_name="Group details")
