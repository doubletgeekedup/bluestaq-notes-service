"""Note HTTP endpoints.

This layer only translates HTTP: parse, call the service, set the
status code. Validation, visibility, and the author-only delete
rule are enforced in service.py.
"""
from flask import Blueprint, jsonify, request

from .. import security
from ..errors import body, err
from ..pagination import page, pagination
from . import service

bp = Blueprint("notes", __name__)


@bp.post("/teams/<int:team_id>/notes")
def create_note(team_id):
    data = body()
    if data is None:
        return err("JSON body required", 400)
    note = service.create_note(security.current_user(), team_id, data)
    return jsonify(note), 201


@bp.get("/teams/<int:team_id>/notes")
def list_notes(team_id):
    limit, offset, problem = pagination()
    if problem:
        return err(problem, 400)
    notes, total = service.list_notes(
        security.current_user(), team_id,
        q=request.args.get("q", "").strip(),
        tag=request.args.get("tag", "").strip().lower(),
        limit=limit, offset=offset)
    return page("notes", notes, total, limit, offset)


@bp.get("/notes/<int:note_id>")
def get_note(note_id):
    return jsonify(service.get_note(security.current_user(), note_id))


@bp.put("/notes/<int:note_id>")
def update_note(note_id):
    data = body()
    if data is None:
        return err("JSON body required", 400)
    note = service.update_note(security.current_user(), note_id, data)
    return jsonify(note)


@bp.delete("/notes/<int:note_id>")
def delete_note(note_id):
    service.delete_note(security.current_user(), note_id)
    return "", 204


@bp.get("/notes/<int:note_id>/versions")
def list_versions(note_id):
    limit, offset, problem = pagination()
    if problem:
        return err(problem, 400)
    versions, total = service.list_versions(
        security.current_user(), note_id, limit, offset)
    return page("versions", versions, total, limit, offset)


@bp.get("/notes/<int:note_id>/versions/<int:version>")
def get_version(note_id, version):
    return jsonify(service.get_version(
        security.current_user(), note_id, version))
