"""All SQL for users. Routes never write SQL themselves."""
import sqlite3

from ..db import get_db
from ..timeutil import now


def get_user(user_id):
    return get_db().execute(
        "SELECT * FROM users WHERE user_id = ?", (user_id,)
    ).fetchone()


def create_user(user_id, display_name):
    """Return True on success, False if the id is already taken."""
    try:
        get_db().execute(
            "INSERT INTO users (user_id, display_name, created_at) "
            "VALUES (?, ?, ?)",
            (user_id, display_name, now()),
        )
        get_db().commit()
        return True
    except sqlite3.IntegrityError:
        return False
