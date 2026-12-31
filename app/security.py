"""Access rules for the whole service, in one module.

Security is cross-cutting: notes and shares both depend on these
functions, so they cannot live inside either domain package without
circular imports or copies. Every authorization decision in the
service is made here or through a function defined here.

Layers, in the order they are checked:
1. require_registered_user: is this a registered user at all? (401)
2. is_member / member_team_or_404: does the team exist for them? (404)
3. can_view / can_edit: may they see or change this note? (404 / 403)
"""
from flask import request

from .errors import err
from .shares import repository as shares_repo
from .teams import repository as teams_repo
from .users import repository as users_repo


def current_user():
    # Identity stub: real auth (OIDC) would replace this header.
    # See README "What I would change with more time".
    return request.headers.get("X-User-Id", "").strip()


def require_registered_user():
    """before_request hook. Every route except /health and
    registration requires a registered user; an asserted name that
    was never registered is not an identity."""
    if request.path == "/health":
        return None
    if request.path == "/users" and request.method == "POST":
        return None
    user = current_user()
    if not user or users_repo.get_user(user) is None:
        return err("unknown user: register first", 401)
    return None


def is_member(team_id, user_id):
    return teams_repo.is_member(team_id, user_id)


def member_team_or_404(team_id, user_id):
    """Return the team if the caller belongs to it, else None.
    A team the caller does not belong to looks exactly like a team
    that does not exist, so callers turn None into a 404 and nothing
    about the team's existence leaks."""
    team = teams_repo.get_team(team_id)
    if team is None or not is_member(team_id, user_id):
        return None
    return team


def can_view(note, user_id):
    # Membership first, then visibility: team notes are shared with
    # members only, private notes with the author only. A live
    # time-boxed share is the one exception to membership.
    if is_member(note["team_id"], user_id):
        if note["visibility"] == "team" or note["author"] == user_id:
            return True
    return shares_repo.has_active_share(note["id"], user_id)


def can_edit(note, user_id):
    # Editing requires membership. A time-boxed share is read-only:
    # it grants can_view, never can_edit.
    if not is_member(note["team_id"], user_id):
        return False
    return note["visibility"] == "team" or note["author"] == user_id
