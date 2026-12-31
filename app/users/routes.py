"""User HTTP endpoints: registration and profile lookup.

This layer only translates HTTP (parse the body, call the service,
set the status code). All rules live in service.py. Registration is,
with /health, the only route that does not require an
already-registered caller (enforced in app.security).
"""
from flask import Blueprint, jsonify

from ..errors import body, err
from . import service

bp = Blueprint("users", __name__)


@bp.post("/users")
def register_user():
    data = body()
    if data is None:
        return err("JSON body required", 400)
    user = service.register_user(data.get("user_id"),
                                 data.get("display_name"))
    return jsonify(user), 201


@bp.get("/users/<user_id>")
def get_user(user_id):
    return jsonify(service.get_user(user_id))
