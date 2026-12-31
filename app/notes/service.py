"""Note business rules: validation, visibility, and author rights.

Every authorization decision for notes is made here, in the service
layer, using the shared rules in app.security: membership, can_view,
can_edit, and author-only delete. Routes only translate HTTP; the
repository only runs SQL.
"""
from .. import audit, security
from ..errors import ApiError
from . import repository
from .validation import valid_note, valid_tags


def _visible_note_or_404(user, note_id):
    row = repository.get_note(note_id)
    # 404 (not 403) if the caller may not see it: do not leak
    # that the note exists.
    if row is None or not security.can_view(row, user):
        raise ApiError("note not found", 404)
    return row


def create_note(user, team_id, data):
    if security.member_team_or_404(team_id, user) is None:
        raise ApiError("team not found", 404)
    problem = valid_note(data)
    if problem:
        raise ApiError(problem, 400)
    tags, problem = valid_tags(data)
    if problem:
        raise ApiError(problem, 400)
    note_id = repository.create_note(
        team_id, user, str(data["title"]).strip(),
        str(data.get("content", "")), data.get("visibility", "team"))
    if tags:
        repository.set_tags(note_id, tags)
    # Version 1 is the note as created; every later edit appends.
    row = repository.get_note(note_id)
    repository.add_version(note_id, row["title"], row["content"],
                           row["visibility"], tags or [], user)
    audit.record(user, "note.created", team_id=team_id,
                 note_id=note_id)
    return repository.note_json(row)


def list_notes(user, team_id, q, tag, limit, offset):
    if security.member_team_or_404(team_id, user) is None:
        raise ApiError("team not found", 404)
    rows = repository.list_notes(team_id, q=q, tag=tag)
    # Visibility filter here so the rule lives in one place;
    # pagination applies to what the caller may actually see, and
    # total counts visible notes only.
    visible = [repository.note_json(r) for r in rows
               if security.can_view(r, user)]
    return visible[offset:offset + limit], len(visible)


def get_note(user, note_id):
    return repository.note_json(_visible_note_or_404(user, note_id))


def update_note(user, note_id, data):
    row = _visible_note_or_404(user, note_id)
    # Editing a team note is collaborative: any member who can view
    # it may edit it. A time-boxed share holder may not edit at all.
    if not security.can_edit(row, user):
        raise ApiError("this share is read-only", 403)
    problem = valid_note(data, partial=True)
    if problem:
        raise ApiError(problem, 400)
    tags, problem = valid_tags(data)
    if problem:
        raise ApiError(problem, 400)
    repository.update_note(
        note_id,
        str(data.get("title", row["title"])).strip(),
        str(data.get("content", row["content"])),
        data.get("visibility", row["visibility"]),
    )
    if tags is not None:
        repository.set_tags(note_id, tags)
    # Snapshot the new state as the next version, tags included.
    updated = repository.get_note(note_id)
    repository.add_version(note_id, updated["title"],
                           updated["content"], updated["visibility"],
                           repository.tags_of(note_id), user)
    audit.record(user, "note.updated", team_id=row["team_id"],
                 note_id=note_id)
    return repository.note_json(updated)


def delete_note(user, note_id):
    row = _visible_note_or_404(user, note_id)
    # Only the author may delete. A teammate can view and edit a
    # shared note, but deletion is destructive, so it stays with the
    # author. The caller can see this note, so 403 is honest here
    # (unlike the 404 above, which protects hidden notes).
    if row["author"] != user:
        raise ApiError("only the author can delete this note", 403)
    # Soft delete: shared work should be recoverable, not gone.
    repository.soft_delete(note_id)
    audit.record(user, "note.deleted", team_id=row["team_id"],
                 note_id=note_id)


def _history_note_or_error(user, note_id):
    row = _visible_note_or_404(user, note_id)
    # History is for the team, not for share holders: a time-boxed
    # share grants the note as it stands now, not every draft it
    # went through. A share holder knows the note exists, so 403 is
    # honest here.
    if not security.can_edit(row, user):
        raise ApiError(
            "version history is limited to team members", 403)
    return row


def list_versions(user, note_id, limit, offset):
    _history_note_or_error(user, note_id)
    rows = repository.list_versions(note_id)
    versions = [repository.version_json(r) for r in rows]
    return versions[offset:offset + limit], len(versions)


def get_version(user, note_id, version):
    _history_note_or_error(user, note_id)
    row = repository.get_version(note_id, version)
    if row is None:
        raise ApiError("version not found", 404)
    return repository.version_json(row)
