"""All SQL for time-boxed shares, plus the expiry rule."""
from datetime import datetime, timezone

from ..db import get_db
from ..timeutil import now, parse_time


def get_share(note_id, user_id):
    return get_db().execute(
        "SELECT * FROM shares WHERE note_id = ? AND shared_with = ?",
        (note_id, user_id),
    ).fetchone()


def has_active_share(note_id, user_id):
    """A share grants access only while its expiry is in the future.
    Expired rows grant nothing; they remain as a record of the grant."""
    row = get_share(note_id, user_id)
    if row is None:
        return False
    return parse_time(row["expires_at"]) > datetime.now(timezone.utc)


def upsert_share(note_id, user_id, expiry_iso):
    get_db().execute(
        """INSERT INTO shares (note_id, shared_with, expires_at, created_at)
           VALUES (?, ?, ?, ?)
           ON CONFLICT(note_id, shared_with)
           DO UPDATE SET expires_at = excluded.expires_at""",
        (note_id, user_id, expiry_iso, now()),
    )
    get_db().commit()


def delete_share(note_id, user_id):
    cur = get_db().execute(
        "DELETE FROM shares WHERE note_id = ? AND shared_with = ?",
        (note_id, user_id),
    )
    get_db().commit()
    return cur.rowcount > 0


def list_shares_for_user(user_id):
    """All shares for a user, joined to their (not deleted) notes.
    Callers filter to live shares; each row carries shared_until."""
    return get_db().execute(
        """SELECT n.*, s.expires_at AS shared_until FROM shares s
           JOIN notes n ON n.id = s.note_id
           WHERE s.shared_with = ? AND n.deleted_at IS NULL
           ORDER BY s.expires_at""",
        (user_id,),
    ).fetchall()
