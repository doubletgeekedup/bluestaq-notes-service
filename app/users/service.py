"""User business rules: id format and duplicate handling.

Routes hand this layer plain values and get plain data back; rule
failures are raised as ApiError. Nothing here knows about HTTP, and
nothing here writes SQL: that is the repository's job.
"""
import re

from .. import audit
from ..errors import ApiError
from . import repository

USER_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,50}$")


def register_user(user_id, display_name):
    user_id = str(user_id or "").strip()
    if not USER_ID_RE.match(user_id):
        raise ApiError("user_id must be 1-50 letters, digits, . _ -",
                       400)
    display = str(display_name or "").strip() or user_id
    if not repository.create_user(user_id, display):
        raise ApiError("user_id already registered", 409)
    audit.record(user_id, "user.registered", target=user_id)
    return {"user_id": user_id, "display_name": display}


def get_user(user_id):
    row = repository.get_user(user_id)
    if row is None:
        raise ApiError("user not found", 404)
    return {"user_id": row["user_id"],
            "display_name": row["display_name"],
            "created_at": row["created_at"]}
