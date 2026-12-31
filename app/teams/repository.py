"""All SQL for teams and team membership."""
import sqlite3

from ..db import get_db
from ..timeutil import now


def get_team(team_id):
    return get_db().execute(
        "SELECT * FROM teams WHERE id = ?", (team_id,)
    ).fetchone()


def create_team(name, owner_id):
    """Create a team and make its creator the owner-member.
    Return the new team id, or None if the name is taken."""
    try:
        cur = get_db().execute(
            "INSERT INTO teams (name, created_at) VALUES (?, ?)",
            (name, now()),
        )
        get_db().execute(
            """INSERT INTO team_members (team_id, user_id, role, joined_at)
               VALUES (?, ?, 'owner', ?)""",
            (cur.lastrowid, owner_id, now()),
        )
        get_db().commit()
        return cur.lastrowid
    except sqlite3.IntegrityError:
        return None


def list_teams_for_user(user_id, limit, offset):
    total = get_db().execute(
        "SELECT COUNT(*) AS c FROM team_members WHERE user_id = ?",
        (user_id,),
    ).fetchone()["c"]
    rows = get_db().execute(
        """SELECT t.* FROM teams t
           JOIN team_members m ON m.team_id = t.id
           WHERE m.user_id = ? ORDER BY t.id LIMIT ? OFFSET ?""",
        (user_id, limit, offset),
    ).fetchall()
    return rows, total


def is_member(team_id, user_id):
    row = get_db().execute(
        "SELECT 1 FROM team_members WHERE team_id = ? AND user_id = ?",
        (team_id, user_id),
    ).fetchone()
    return row is not None


def add_member(team_id, user_id):
    """Return True on success, False if already a member."""
    try:
        get_db().execute(
            """INSERT INTO team_members (team_id, user_id, role, joined_at)
               VALUES (?, ?, 'member', ?)""",
            (team_id, user_id, now()),
        )
        get_db().commit()
        return True
    except sqlite3.IntegrityError:
        return False


def list_members(team_id):
    return get_db().execute(
        "SELECT user_id, role, joined_at FROM team_members "
        "WHERE team_id = ? ORDER BY joined_at",
        (team_id,),
    ).fetchall()


def team_json(row):
    return {"id": row["id"], "name": row["name"],
            "created_at": row["created_at"]}
