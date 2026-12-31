"""Team business rules: creation, membership, and who may see what.

The membership checks live here, in the service layer, not in the
routes: any caller of this layer, HTTP or not, gets the same rules
enforced. Rule failures are raised as ApiError; SQL lives in the
repository.
"""
from .. import audit, security
from ..errors import ApiError
from ..users import repository as users_repo
from . import repository


def create_team(user, name):
    name = str(name or "").strip()
    if not name:
        raise ApiError("name is required", 400)
    team_id = repository.create_team(name, user)
    if team_id is None:
        raise ApiError("team name already exists", 409)
    audit.record(user, "team.created", team_id=team_id, detail=name)
    return repository.team_json(repository.get_team(team_id))


def list_teams(user, limit, offset):
    # Only the caller's own teams. Listing every team would leak
    # team names and ids to outsiders.
    rows, total = repository.list_teams_for_user(user, limit, offset)
    return [repository.team_json(r) for r in rows], total


def add_member(user, team_id, new_user):
    if security.member_team_or_404(team_id, user) is None:
        raise ApiError("team not found", 404)
    new_user = str(new_user or "").strip()
    if not new_user:
        raise ApiError("user_id is required", 400)
    # Membership can only be granted to a registered user: no
    # phantom members, no typosquatted identities.
    if users_repo.get_user(new_user) is None:
        raise ApiError("user not found", 404)
    if not repository.add_member(team_id, new_user):
        raise ApiError("user is already a member", 409)
    audit.record(user, "team.member_added", team_id=team_id,
                 target=new_user)
    return {"team_id": team_id, "user_id": new_user, "role": "member"}


def list_members(user, team_id):
    if security.member_team_or_404(team_id, user) is None:
        raise ApiError("team not found", 404)
    return [dict(r) for r in repository.list_members(team_id)]


def audit_log(user, team_id, limit, offset):
    # The audit trail is members-only: it names actors, recipients,
    # and deleted notes, so it gets the same gate as the team itself.
    if security.member_team_or_404(team_id, user) is None:
        raise ApiError("team not found", 404)
    return audit.list_for_team(team_id, limit, offset)
