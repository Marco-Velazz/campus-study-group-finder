"""Developer 3: authentication page skeletons."""

from flask import Blueprint, render_template

auth_bp = Blueprint("auth", __name__)


@auth_bp.get("/login")
def login():
    # TODO (Authentication): Add a CSRF-protected POST handler, parameterized
    # user lookup, password hash verification, and session establishment.
    return render_template("under_development.html", page_name="Log in")


@auth_bp.get("/register")
def register():
    # TODO (Authentication): Validate all fields server-side, hash passwords,
    # enforce unique email via SQL, and implement a CSRF-protected POST handler.
    # Preserve the Users.password column name; store only password hashes there.
    return render_template("under_development.html", page_name="Register")
