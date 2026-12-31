"""The audit trail: who did what, when.

Cross-cutting like security.py: every domain's service records its
own mutating actions here, in the same operation as the change
itself, so the trail cannot be skipped by a caller that forgets.
Reads are team-scoped and members-only (see teams service).

Actions recorded: user.registered, team.created, team.member_added,
note.created, note.updated, note.deleted, note.shared,
note.share_revoked.
"""
from .db import get_db
from .timeutil import now


def record(actor, action, team_id=None, note_id=None, target=None,
           detail=None):
    get_db().execute(
        """INSERT INTO audit_log
           (ts, actor, action, team_id, note_id, target, detail)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (now(), actor, action, team_id, note_id, target, detail),
    )
    get_db().commit()


def list_for_team(team_id, limit, offset):
    """Newest first, paginated, with the total for the envelope."""
    total = get_db().execute(
        "SELECT COUNT(*) AS c FROM audit_log WHERE team_id = ?",
        (team_id,),
    ).fetchone()["c"]
    rows = get_db().execute(
        """SELECT * FROM audit_log WHERE team_id = ?
           ORDER BY id DESC LIMIT ? OFFSET ?""",
        (team_id, limit, offset),
    ).fetchall()
    return [entry_json(r) for r in rows], total


def entry_json(row):
    return {
        "id": row["id"],
        "ts": row["ts"],
        "actor": row["actor"],
        "action": row["action"],
        "team_id": row["team_id"],
        "note_id": row["note_id"],
        "target": row["target"],
        "detail": row["detail"],
    }
