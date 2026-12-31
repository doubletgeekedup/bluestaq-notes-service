"""Note endpoints: create, list (search + pagination), read,
update, and author-only delete."""
from flask import Blueprint, jsonify, request

from .. import security
from ..errors import body, err
from ..pagination import page, pagination
from . import repository
from .validation import valid_note, valid_tags

bp = Blueprint("notes", __name__)


@bp.post("/teams/<int:team_id>/notes")
def create_note(team_id):
    author = security.current_user()
    if security.member_team_or_404(team_id, author) is None:
        return err("team not found", 404)
    data = body()
    if data is None:
        return err("JSON body required", 400)
    problem = valid_note(data)
    if problem:
        return err(problem, 400)
    tags, problem = valid_tags(data)
    if problem:
        return err(problem, 400)
    note_id = repository.create_note(
        team_id, author, str(data["title"]).strip(),
        str(data.get("content", "")), data.get("visibility", "team"))
    if tags:
        repository.set_tags(note_id, tags)
    return jsonify(repository.note_json(
        repository.get_note(note_id))), 201


@bp.get("/teams/<int:team_id>/notes")
def list_notes(team_id):
    user = security.current_user()
    if security.member_team_or_404(team_id, user) is None:
        return err("team not found", 404)
    limit, offset, problem = pagination()
    if problem:
        return err(problem, 400)
    rows = repository.list_notes(
        team_id,
        q=request.args.get("q", "").strip(),
        tag=request.args.get("tag", "").strip().lower(),
    )
    # Visibility filter in Python so the rule lives in one place;
    # pagination applies to what the caller may actually see, and
    # total counts visible notes only.
    visible = [repository.note_json(r) for r in rows
               if security.can_view(r, user)]
    return page("notes", visible[offset:offset + limit],
                len(visible), limit, offset)


@bp.get("/notes/<int:note_id>")
def get_note(note_id):
    row = repository.get_note(note_id)
    # 404 (not 403) if the caller may not see it: do not leak
    # that the note exists.
    if row is None or not security.can_view(
            row, security.current_user()):
        return err("note not found", 404)
    return jsonify(repository.note_json(row))


@bp.put("/notes/<int:note_id>")
def update_note(note_id):
    # Editing a team note is collaborative: any member who can view
    # it may edit it. Deleting is not (see delete_note), and a
    # time-boxed share holder may not edit at all.
    user = security.current_user()
    row = repository.get_note(note_id)
    if row is None or not security.can_view(row, user):
        return err("note not found", 404)
    if not security.can_edit(row, user):
        return err("this share is read-only", 403)
    data = body()
    if data is None:
        return err("JSON body required", 400)
    problem = valid_note(data, partial=True)
    if problem:
        return err(problem, 400)
    tags, problem = valid_tags(data)
    if problem:
        return err(problem, 400)
    repository.update_note(
        note_id,
        str(data.get("title", row["title"])).strip(),
        str(data.get("content", row["content"])),
        data.get("visibility", row["visibility"]),
    )
    if tags is not None:
        repository.set_tags(note_id, tags)
    return jsonify(repository.note_json(
        repository.get_note(note_id)))


@bp.delete("/notes/<int:note_id>")
def delete_note(note_id):
    user = security.current_user()
    row = repository.get_note(note_id)
    if row is None or not security.can_view(row, user):
        return err("note not found", 404)
    # Only the author may delete. A teammate can view and edit a
    # shared note, but deletion is destructive, so it stays with the
    # author. The caller can see this note, so 403 is honest here
    # (unlike the 404 above, which protects hidden notes).
    if row["author"] != user:
        return err("only the author can delete this note", 403)
    # Soft delete: shared work should be recoverable, not gone.
    repository.soft_delete(note_id)
    return "", 204
