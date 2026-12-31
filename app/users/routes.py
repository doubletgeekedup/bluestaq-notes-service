"""User registration and profile lookup.

Registration is, with /health, the only route that does not require
an already-registered caller (enforced in app.security).
"""
import re

from flask import Blueprint, jsonify

from ..errors import body, err
from . import repository

bp = Blueprint("users", __name__)

USER_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,50}$")


@bp.post("/users")
def register_user():
    data = body()
    if data is None:
        return err("JSON body required", 400)
    user_id = str(data.get("user_id", "")).strip()
    if not USER_ID_RE.match(user_id):
        return err("user_id must be 1-50 letters, digits, . _ -", 400)
    display = str(data.get("display_name", "")).strip() or user_id
    if not repository.create_user(user_id, display):
        return err("user_id already registered", 409)
    return jsonify({"user_id": user_id, "display_name": display}), 201


@bp.get("/users/<user_id>")
def get_user(user_id):
    row = repository.get_user(user_id)
    if row is None:
        return err("user not found", 404)
    return jsonify({"user_id": row["user_id"],
                    "display_name": row["display_name"],
                    "created_at": row["created_at"]})
