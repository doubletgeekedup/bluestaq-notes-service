"""Sharing HTTP endpoints.

This layer only translates HTTP. The sharing rules (author-only,
registered recipients, the time box, revocation) are enforced in
service.py.
"""
from flask import Blueprint, jsonify

from .. import security
from ..errors import body, err
from ..pagination import page, pagination
from . import service

bp = Blueprint("shares", __name__)


@bp.post("/notes/<int:note_id>/shares")
def create_share(note_id):
    data = body()
    if data is None:
        return err("JSON body required", 400)
    share = service.create_share(security.current_user(), note_id,
                                 data)
    return jsonify(share), 201


@bp.delete("/notes/<int:note_id>/shares/<user_id>")
def revoke_share(note_id, user_id):
    service.revoke_share(security.current_user(), note_id, user_id)
    return "", 204


@bp.get("/shared-with-me")
def shared_with_me():
    limit, offset, problem = pagination()
    if problem:
        return err(problem, 400)
    notes, total = service.shared_with_me(security.current_user(),
                                          limit, offset)
    return page("notes", notes, total, limit, offset)
