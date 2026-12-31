"""Note-taking service for small teams.

Single-module Flask app. Routes handle HTTP, helper functions handle
storage, and visibility rules live in one place (can_view).
"""
import os
import sqlite3
from datetime import datetime, timezone

from flask import Flask, g, jsonify, request

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    team_id INTEGER NOT NULL REFERENCES teams(id),
    author TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '',
    visibility TEXT NOT NULL DEFAULT 'team'
        CHECK (visibility IN ('team', 'private')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
"""


def now():
    return datetime.now(timezone.utc).isoformat()


def create_app(db_path=None):
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path or os.environ.get("NOTES_DB", "notes.db")

    def db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DB_PATH"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    with app.app_context():
        db().executescript(SCHEMA)
        db().commit()

    # ---------- helpers ----------

    def err(message, status):
        return jsonify({"error": message}), status

    def body():
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else None

    def current_user():
        # Identity stub: real auth (OIDC) would replace this header.
        # See README "What I would change with more time".
        return request.headers.get("X-User-Id", "").strip()

    def team_or_404(team_id):
        row = db().execute(
            "SELECT * FROM teams WHERE id = ?", (team_id,)
        ).fetchone()
        return row

    def note_or_none(note_id):
        return db().execute(
            "SELECT * FROM notes WHERE id = ? AND deleted_at IS NULL",
            (note_id,),
        ).fetchone()

    def can_view(note, user):
        return note["visibility"] == "team" or note["author"] == user

    def note_json(row):
        return {
            "id": row["id"],
            "team_id": row["team_id"],
            "author": row["author"],
            "title": row["title"],
            "content": row["content"],
            "visibility": row["visibility"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def valid_note(data, partial=False):
        if not partial or "title" in data:
            if not str(data.get("title", "")).strip():
                return "title is required"
        if "visibility" in data:
            if data["visibility"] not in ("team", "private"):
                return "visibility must be 'team' or 'private'"
        return None

    # ---------- routes ----------

    @app.get("/health")
    def health():
        return jsonify({"status": "ok"})

    @app.post("/teams")
    def create_team():
        data = body()
        if data is None:
            return err("JSON body required", 400)
        name = str(data.get("name", "")).strip()
        if not name:
            return err("name is required", 400)
        try:
            cur = db().execute(
                "INSERT INTO teams (name, created_at) VALUES (?, ?)",
                (name, now()),
            )
            db().commit()
        except sqlite3.IntegrityError:
            return err("team name already exists", 409)
        row = team_or_404(cur.lastrowid)
        return jsonify({"id": row["id"], "name": row["name"],
                        "created_at": row["created_at"]}), 201

    @app.get("/teams")
    def list_teams():
        rows = db().execute("SELECT * FROM teams ORDER BY id").fetchall()
        return jsonify([{"id": r["id"], "name": r["name"],
                         "created_at": r["created_at"]} for r in rows])

    @app.post("/teams/<int:team_id>/notes")
    def create_note(team_id):
        if team_or_404(team_id) is None:
            return err("team not found", 404)
        author = current_user()
        if not author:
            return err("X-User-Id header is required", 400)
        data = body()
        if data is None:
            return err("JSON body required", 400)
        problem = valid_note(data)
        if problem:
            return err(problem, 400)
        ts = now()
        cur = db().execute(
            """INSERT INTO notes
               (team_id, author, title, content, visibility,
                created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (team_id, author, str(data["title"]).strip(),
             str(data.get("content", "")), data.get("visibility", "team"),
             ts, ts),
        )
        db().commit()
        return jsonify(note_json(note_or_none(cur.lastrowid))), 201

    @app.get("/teams/<int:team_id>/notes")
    def list_notes(team_id):
        if team_or_404(team_id) is None:
            return err("team not found", 404)
        user = current_user()
        q = request.args.get("q", "").strip()
        sql = ("SELECT * FROM notes WHERE team_id = ? "
               "AND deleted_at IS NULL")
        args = [team_id]
        if q:
            sql += " AND (title LIKE ? OR content LIKE ?)"
            args += [f"%{q}%", f"%{q}%"]
        sql += " ORDER BY updated_at DESC"
        rows = db().execute(sql, args).fetchall()
        # Filter in Python so the visibility rule lives in one place.
        return jsonify([note_json(r) for r in rows if can_view(r, user)])

    @app.get("/notes/<int:note_id>")
    def get_note(note_id):
        row = note_or_none(note_id)
        # 404 (not 403) for private notes: do not leak that they exist.
        if row is None or not can_view(row, current_user()):
            return err("note not found", 404)
        return jsonify(note_json(row))

    @app.put("/notes/<int:note_id>")
    def update_note(note_id):
        row = note_or_none(note_id)
        if row is None or not can_view(row, current_user()):
            return err("note not found", 404)
        data = body()
        if data is None:
            return err("JSON body required", 400)
        problem = valid_note(data, partial=True)
        if problem:
            return err(problem, 400)
        title = str(data.get("title", row["title"])).strip()
        content = str(data.get("content", row["content"]))
        visibility = data.get("visibility", row["visibility"])
        db().execute(
            """UPDATE notes SET title = ?, content = ?,
               visibility = ?, updated_at = ? WHERE id = ?""",
            (title, content, visibility, now(), note_id),
        )
        db().commit()
        return jsonify(note_json(note_or_none(note_id)))

    @app.delete("/notes/<int:note_id>")
    def delete_note(note_id):
        row = note_or_none(note_id)
        if row is None or not can_view(row, current_user()):
            return err("note not found", 404)
        # Soft delete: shared work should be recoverable, not gone.
        db().execute(
            "UPDATE notes SET deleted_at = ? WHERE id = ?",
            (now(), note_id),
        )
        db().commit()
        return "", 204

    return app


app = create_app()

if __name__ == "__main__":
    app.run(port=5000)
