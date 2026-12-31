"""Team and membership endpoints.

Membership is invite-only: only a current member can add someone,
and the new member must be a registered user. There is no self-join
endpoint, on purpose.
"""
from flask import Blueprint, jsonify

from .. import security
from ..errors import body, err
from ..pagination import page, pagination
from ..users import repository as users_repo
from . import repository

bp = Blueprint("teams", __name__)


@bp.post("/teams")
def create_team():
    user = security.current_user()
    data = body()
    if data is None:
        return err("JSON body required", 400)
    name = str(data.get("name", "")).strip()
    if not name:
        return err("name is required", 400)
    team_id = repository.create_team(name, user)
    if team_id is None:
        return err("team name already exists", 409)
    return jsonify(repository.team_json(
        repository.get_team(team_id))), 201


@bp.get("/teams")
def list_teams():
    # Only the caller's own teams, paginated. Listing every team
    # would leak team names and ids to outsiders.
    limit, offset, problem = pagination()
    if problem:
        return err(problem, 400)
    rows, total = repository.list_teams_for_user(
        security.current_user(), limit, offset)
    return page("teams", [repository.team_json(r) for r in rows],
                total, limit, offset)


@bp.post("/teams/<int:team_id>/members")
def add_member(team_id):
    user = security.current_user()
    if security.member_team_or_404(team_id, user) is None:
        return err("team not found", 404)
    data = body()
    if data is None:
        return err("JSON body required", 400)
    new_user = str(data.get("user_id", "")).strip()
    if not new_user:
        return err("user_id is required", 400)
    # Membership can only be granted to a registered user: no
    # phantom members, no typosquatted identities.
    if users_repo.get_user(new_user) is None:
        return err("user not found", 404)
    if not repository.add_member(team_id, new_user):
        return err("user is already a member", 409)
    return jsonify({"team_id": team_id, "user_id": new_user,
                    "role": "member"}), 201


@bp.get("/teams/<int:team_id>/members")
def list_members(team_id):
    if security.member_team_or_404(
            team_id, security.current_user()) is None:
        return err("team not found", 404)
    rows = repository.list_members(team_id)
    return jsonify([dict(r) for r in rows])
