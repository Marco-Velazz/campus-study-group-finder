"""Campus Study Group Finder application entry point."""

import os

from dotenv import load_dotenv
from flask import Flask, render_template

from routes.auth import auth_bp
from routes.collaboration import collaboration_bp
from routes.groups import groups_bp
from routes.memberships import memberships_bp


def create_app(test_config=None):
    """Create the app without opening a database connection."""
    load_dotenv()
    app = Flask(__name__)
    # No fallback secret: read-only previews work without session writes.
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY") or None,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "false").lower()
        in {"1", "true", "yes"},
    )
    if test_config:
        app.config.update(test_config)

    for blueprint in (auth_bp, groups_bp, memberships_bp, collaboration_bp):
        app.register_blueprint(blueprint)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/healthz")
    def health_check():
        return {"status": "ok"}, 200

    @app.errorhandler(404)
    def not_found(error):
        return render_template("404.html"), 404

    # TODO (Infrastructure): Configure production serving, HTTPS, secure cookies,
    # secret management, and error logging before deployment to GCP.
    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5002")), debug=False)
