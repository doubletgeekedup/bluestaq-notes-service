"""All SQL for notes and their tags."""
from ..db import get_db
from ..timeutil import now


def get_note(note_id):
    return get_db().execute(
        "SELECT * FROM notes WHERE id = ? AND deleted_at IS NULL",
        (note_id,),
    ).fetchone()


def create_note(team_id, author, title, content, visibility):
    ts = now()
    cur = get_db().execute(
        """INSERT INTO notes
           (team_id, author, title, content, visibility,
            created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (team_id, author, title, content, visibility, ts, ts),
    )
    get_db().commit()
    return cur.lastrowid


def update_note(note_id, title, content, visibility):
    get_db().execute(
        """UPDATE notes SET title = ?, content = ?,
           visibility = ?, updated_at = ? WHERE id = ?""",
        (title, content, visibility, now(), note_id),
    )
    get_db().commit()


def soft_delete(note_id):
    get_db().execute(
        "UPDATE notes SET deleted_at = ? WHERE id = ?",
        (now(), note_id),
    )
    get_db().commit()


def list_notes(team_id, q="", tag=""):
    sql = ("SELECT * FROM notes WHERE team_id = ? "
           "AND deleted_at IS NULL")
    args = [team_id]
    if q:
        sql += " AND (title LIKE ? OR content LIKE ?)"
        args += [f"%{q}%", f"%{q}%"]
    if tag:
        # Tag search goes through the normalized note_tags table,
        # never through pattern-matching note content.
        sql += (" AND EXISTS (SELECT 1 FROM note_tags "
                "WHERE note_id = notes.id AND tag = ?)")
        args.append(tag)
    sql += " ORDER BY updated_at DESC"
    return get_db().execute(sql, args).fetchall()


def tags_of(note_id):
    rows = get_db().execute(
        "SELECT tag FROM note_tags WHERE note_id = ? ORDER BY tag",
        (note_id,),
    ).fetchall()
    return [r["tag"] for r in rows]


def set_tags(note_id, tags):
    get_db().execute(
        "DELETE FROM note_tags WHERE note_id = ?", (note_id,))
    get_db().executemany(
        "INSERT INTO note_tags (note_id, tag) VALUES (?, ?)",
        [(note_id, t) for t in tags],
    )
    get_db().commit()


def note_json(row):
    return {
        "id": row["id"],
        "team_id": row["team_id"],
        "author": row["author"],
        "title": row["title"],
        "content": row["content"],
        "visibility": row["visibility"],
        "tags": tags_of(row["id"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
