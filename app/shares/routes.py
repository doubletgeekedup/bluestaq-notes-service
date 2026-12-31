"""Time-boxed sharing endpoints.

Only a note's author can grant or revoke a share. A share is
read-only, expires, and can only be granted to a registered user.
"""
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify

from .. import security
from ..errors import body, err
from ..notes import repository as notes_repo
from ..pagination import page, pagination
from ..timeutil import parse_time
from ..users import repository as users_repo
from . import repository

bp = Blueprint("shares", __name__)


@bp.post("/notes/<int:note_id>/shares")
def create_share(note_id):
    user = security.current_user()
    row = notes_repo.get_note(note_id)
    if row is None or not security.can_view(row, user):
        return err("note not found", 404)
    # Only the author grants shares, like only the author deletes.
    if row["author"] != user:
        return err("only the author can share this note", 403)
    data = body()
    if data is None:
        return err("JSON body required", 400)
    guest = str(data.get("user_id", "")).strip()
    if not guest:
        return err("user_id is required", 400)
    # Shares go only to registered users: an unregistered name is
    # an identity anyone could claim at the header.
    if users_repo.get_user(guest) is None:
        return err("user not found", 404)
    # Two ways to set the box: "hours" (a number from now) or an
    # explicit "expires_at" ISO timestamp. One is required, and it
    # must be in the future: an already-expired share is a client
    # error, not a silent no-op.
    try:
        if "hours" in data:
            hours = float(data["hours"])
            if hours <= 0:
                raise ValueError
            expiry = datetime.now(timezone.utc) + timedelta(hours=hours)
        elif "expires_at" in data:
            expiry = parse_time(data["expires_at"])
        else:
            return err("hours or expires_at is required", 400)
    except (ValueError, TypeError):
        return err("invalid expiry", 400)
    if expiry <= datetime.now(timezone.utc):
        return err("expiry must be in the future", 400)
    repository.upsert_share(note_id, guest, expiry.isoformat())
    return jsonify({"note_id": note_id, "shared_with": guest,
                    "expires_at": expiry.isoformat(),
                    "access": "read-only"}), 201


@bp.delete("/notes/<int:note_id>/shares/<user_id>")
def revoke_share(note_id, user_id):
    user = security.current_user()
    row = notes_repo.get_note(note_id)
    if row is None or not security.can_view(row, user):
        return err("note not found", 404)
    if row["author"] != user:
        return err("only the author can revoke shares", 403)
    if not repository.delete_share(note_id, user_id):
        return err("share not found", 404)
    return "", 204


@bp.get("/shared-with-me")
def shared_with_me():
    limit, offset, problem = pagination()
    if problem:
        return err(problem, 400)
    rows = repository.list_shares_for_user(security.current_user())
    live = []
    for r in rows:
        if parse_time(r["shared_until"]) > datetime.now(timezone.utc):
            item = notes_repo.note_json(r)
            item["shared_until"] = r["shared_until"]
            live.append(item)
    return page("notes", live[offset:offset + limit],
                len(live), limit, offset)
