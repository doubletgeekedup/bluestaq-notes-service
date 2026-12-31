"""Application factory.

create_app() wires the service together: configuration, the
database, the registered-user check, and one blueprint per domain.
It contains no business logic on purpose; that lives in the domain
packages (users, teams, notes, shares) and in security.py.
"""
import os

from flask import Flask, jsonify

from . import config, db, security
from .errors import ApiError
from .notes import routes as notes_routes
from .shares import routes as shares_routes
from .teams import routes as teams_routes
from .users import routes as users_routes


def create_app(db_path=None):
    app = Flask(__name__)
    app.config["DB_PATH"] = (
        db_path or os.environ.get("NOTES_DB", config.DB_PATH))

    db.init_db(app)
    app.before_request(security.require_registered_user)

    @app.errorhandler(ApiError)
    def handle_api_error(error):
        return jsonify({"error": error.message}), error.status

    app.register_blueprint(users_routes.bp)
    app.register_blueprint(teams_routes.bp)
    app.register_blueprint(notes_routes.bp)
    app.register_blueprint(shares_routes.bp)

    @app.get("/health")
    def health():
        return jsonify({"status": "ok"})

    return app
