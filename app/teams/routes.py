"""Team HTTP endpoints.

This layer only translates HTTP. Membership rules (invite-only, no
self-join, registered users only) are enforced in service.py.
"""
from flask import Blueprint, jsonify

from .. import security
from ..errors import body, err
from ..pagination import page, pagination
from . import service

bp = Blueprint("teams", __name__)


@bp.post("/teams")
def create_team():
    data = body()
    if data is None:
        return err("JSON body required", 400)
    team = service.create_team(security.current_user(),
                               data.get("name"))
    return jsonify(team), 201


@bp.get("/teams")
def list_teams():
    limit, offset, problem = pagination()
    if problem:
        return err(problem, 400)
    teams, total = service.list_teams(security.current_user(),
                                      limit, offset)
    return page("teams", teams, total, limit, offset)


@bp.post("/teams/<int:team_id>/members")
def add_member(team_id):
    data = body()
    if data is None:
        return err("JSON body required", 400)
    member = service.add_member(security.current_user(), team_id,
                                data.get("user_id"))
    return jsonify(member), 201


@bp.get("/teams/<int:team_id>/members")
def list_members(team_id):
    members = service.list_members(security.current_user(), team_id)
    return jsonify(members)


@bp.get("/teams/<int:team_id>/audit")
def audit_log(team_id):
    limit, offset, problem = pagination()
    if problem:
        return err(problem, 400)
    entries, total = service.audit_log(security.current_user(),
                                       team_id, limit, offset)
    return page("entries", entries, total, limit, offset)
