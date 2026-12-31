"""Sharing business rules: who may grant, the time box, revocation.

Only a note's author can grant or revoke a share. A share is
read-only, expires, and can only be granted to a registered user.
Those rules are enforced here, in the service layer, on every call;
expiry is re-checked on every read in app.security.
"""
from datetime import datetime, timedelta, timezone

from .. import audit, security
from ..errors import ApiError
from ..notes import repository as notes_repo
from ..timeutil import parse_time
from ..users import repository as users_repo
from . import repository


def _author_note_or_error(user, note_id, action):
    row = notes_repo.get_note(note_id)
    if row is None or not security.can_view(row, user):
        raise ApiError("note not found", 404)
    # Only the author grants or revokes shares, like only the
    # author deletes.
    if row["author"] != user:
        raise ApiError(f"only the author can {action}", 403)
    return row


def _expiry(data):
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
            raise ApiError("hours or expires_at is required", 400)
    except (ValueError, TypeError):
        raise ApiError("invalid expiry", 400)
    if expiry <= datetime.now(timezone.utc):
        raise ApiError("expiry must be in the future", 400)
    return expiry


def create_share(user, note_id, data):
    row = _author_note_or_error(user, note_id, "share this note")
    guest = str(data.get("user_id", "")).strip()
    if not guest:
        raise ApiError("user_id is required", 400)
    # Shares go only to registered users: an unregistered name is
    # an identity anyone could claim at the header.
    if users_repo.get_user(guest) is None:
        raise ApiError("user not found", 404)
    expiry = _expiry(data)
    repository.upsert_share(note_id, guest, expiry.isoformat())
    audit.record(user, "note.shared", team_id=row["team_id"],
                 note_id=note_id, target=guest,
                 detail=f"read-only until {expiry.isoformat()}")
    return {"note_id": note_id, "shared_with": guest,
            "expires_at": expiry.isoformat(), "access": "read-only"}


def revoke_share(user, note_id, guest):
    row = _author_note_or_error(user, note_id, "revoke shares")
    if not repository.delete_share(note_id, guest):
        raise ApiError("share not found", 404)
    audit.record(user, "note.share_revoked", team_id=row["team_id"],
                 note_id=note_id, target=guest)


def shared_with_me(user, limit, offset):
    rows = repository.list_shares_for_user(user)
    live = []
    for r in rows:
        if parse_time(r["shared_until"]) > datetime.now(timezone.utc):
            item = notes_repo.note_json(r)
            item["shared_until"] = r["shared_until"]
            live.append(item)
    return live[offset:offset + limit], len(live)
