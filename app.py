"""Note-taking service for small teams.

Single-module Flask app. Routes handle HTTP, helper functions handle
storage, and access rules live in one place: registered users only,
is_member() gates every team resource, and can_view() adds the
per-note visibility and time-boxed share rules.
"""
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone

from flask import Flask, g, jsonify, request

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS team_members (
    team_id INTEGER NOT NULL REFERENCES teams(id),
    user_id TEXT NOT NULL REFERENCES users(user_id),
    role TEXT NOT NULL DEFAULT 'member'
        CHECK (role IN ('owner', 'member')),
    joined_at TEXT NOT NULL,
    PRIMARY KEY (team_id, user_id)
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    team_id INTEGER NOT NULL REFERENCES teams(id),
    author TEXT NOT NULL REFERENCES users(user_id),
    title TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '',
    visibility TEXT NOT NULL DEFAULT 'team'
        CHECK (visibility IN ('team', 'private')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS note_tags (
    note_id INTEGER NOT NULL REFERENCES notes(id),
    tag TEXT NOT NULL,
    PRIMARY KEY (note_id, tag)
);
CREATE INDEX IF NOT EXISTS idx_note_tags_tag ON note_tags(tag);
CREATE TABLE IF NOT EXISTS shares (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER NOT NULL REFERENCES notes(id),
    shared_with TEXT NOT NULL REFERENCES users(user_id),
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (note_id, shared_with)
);
"""

USER_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,50}$")
TAG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,29}$")
MAX_TAGS = 10
DEFAULT_LIMIT = 20
MAX_LIMIT = 100


def now():
    return datetime.now(timezone.utc).isoformat()


def parse_time(value):
    """Parse an ISO 8601 timestamp; naive values are treated as UTC."""
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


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

    def user_or_none(user_id):
        return db().execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()

    @app.before_request
    def require_registered_user():
        # Every route except health and registration requires a
        # registered user. An asserted name that was never registered
        # is not an identity: 401, before any handler runs.
        if request.path == "/health":
            return None
        if request.path == "/users" and request.method == "POST":
            return None
        user = current_user()
        if not user or user_or_none(user) is None:
            return err("unknown user: register first", 401)
        return None

    def team_or_none(team_id):
        return db().execute(
            "SELECT * FROM teams WHERE id = ?", (team_id,)
        ).fetchone()

    def is_member(team_id, user):
        row = db().execute(
            "SELECT 1 FROM team_members WHERE team_id = ? AND user_id = ?",
            (team_id, user),
        ).fetchone()
        return row is not None

    def member_team_or_404(team_id, user):
        # A team the caller does not belong to looks exactly like a
        # team that does not exist: 404 either way, no existence leak.
        team = team_or_none(team_id)
        if team is None or not is_member(team_id, user):
            return None
        return team

    def note_or_none(note_id):
        return db().execute(
            "SELECT * FROM notes WHERE id = ? AND deleted_at IS NULL",
            (note_id,),
        ).fetchone()

    def has_active_share(note_id, user):
        # A time-boxed share grants read access until its expiry.
        # Expired shares grant nothing; they stay in the table as a
        # record of the grant.
        row = db().execute(
            "SELECT expires_at FROM shares "
            "WHERE note_id = ? AND shared_with = ?",
            (note_id, user),
        ).fetchone()
        if row is None:
            return False
        return parse_time(row["expires_at"]) > datetime.now(timezone.utc)

    def can_view(note, user):
        # Membership first, then visibility: team notes are shared
        # with members only, private notes with the author only.
        # A live time-boxed share is the one exception to membership.
        if is_member(note["team_id"], user):
            if note["visibility"] == "team" or note["author"] == user:
                return True
        return has_active_share(note["id"], user)

    def can_edit(note, user):
        # Editing requires membership. A time-boxed share is
        # read-only: it grants can_view, never can_edit.
        if not is_member(note["team_id"], user):
            return False
        return note["visibility"] == "team" or note["author"] == user

    def tags_of(note_id):
        rows = db().execute(
            "SELECT tag FROM note_tags WHERE note_id = ? ORDER BY tag",
            (note_id,),
        ).fetchall()
        return [r["tag"] for r in rows]

    def set_tags(note_id, tags):
        db().execute("DELETE FROM note_tags WHERE note_id = ?", (note_id,))
        db().executemany(
            "INSERT INTO note_tags (note_id, tag) VALUES (?, ?)",
            [(note_id, t) for t in tags],
        )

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

    def team_json(row):
        return {"id": row["id"], "name": row["name"],
                "created_at": row["created_at"]}

    def valid_tags(data):
        """Return (tags, error). Tags are normalized to lowercase so
        search is case-insensitive and duplicates collapse."""
        if "tags" not in data:
            return None, None
        raw = data["tags"]
        if not isinstance(raw, list):
            return None, "tags must be a list of strings"
        tags = []
        for item in raw:
            tag = str(item).strip().lower()
            if not TAG_RE.match(tag):
                return None, f"invalid tag: {item!r}"
            if tag not in tags:
                tags.append(tag)
        if len(tags) > MAX_TAGS:
            return None, f"at most {MAX_TAGS} tags per note"
        return tags, None

    def valid_note(data, partial=False):
        if not partial or "title" in data:
            if not str(data.get("title", "")).strip():
                return "title is required"
        if "visibility" in data:
            if data["visibility"] not in ("team", "private"):
                return "visibility must be 'team' or 'private'"
        return None

    def pagination():
        """Return (limit, offset, error). Defaults 20, hard cap 100,
        so no caller can pull an unbounded result set."""
        try:
            limit = int(request.args.get("limit", DEFAULT_LIMIT))
            offset = int(request.args.get("offset", 0))
        except ValueError:
            return None, None, "limit and offset must be integers"
        if limit < 1 or offset < 0:
            return None, None, "limit must be >= 1 and offset >= 0"
        return min(limit, MAX_LIMIT), offset, None

    def page(key, items, total, limit, offset):
        return jsonify({key: items, "total": total, "limit": limit,
                        "offset": offset})

    # ---------- users ----------

    @app.get("/health")
    def health():
        return jsonify({"status": "ok"})

    @app.post("/users")
    def register_user():
        data = body()
        if data is None:
            return err("JSON body required", 400)
        user_id = str(data.get("user_id", "")).strip()
        if not USER_ID_RE.match(user_id):
            return err("user_id must be 1-50 letters, digits, . _ -", 400)
        display = str(data.get("display_name", "")).strip() or user_id
        try:
            db().execute(
                "INSERT INTO users (user_id, display_name, created_at) "
                "VALUES (?, ?, ?)",
                (user_id, display, now()),
            )
            db().commit()
        except sqlite3.IntegrityError:
            return err("user_id already registered", 409)
        return jsonify({"user_id": user_id, "display_name": display}), 201

    @app.get("/users/<user_id>")
    def get_user(user_id):
        row = user_or_none(user_id)
        if row is None:
            return err("user not found", 404)
        return jsonify({"user_id": row["user_id"],
                        "display_name": row["display_name"],
                        "created_at": row["created_at"]})

    # ---------- teams and membership ----------

    @app.post("/teams")
    def create_team():
        user = current_user()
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
            # The creator is the team's first member, with owner role.
            db().execute(
                """INSERT INTO team_members (team_id, user_id, role, joined_at)
                   VALUES (?, ?, 'owner', ?)""",
                (cur.lastrowid, user, now()),
            )
            db().commit()
        except sqlite3.IntegrityError:
            return err("team name already exists", 409)
        return jsonify(team_json(team_or_none(cur.lastrowid))), 201

    @app.get("/teams")
    def list_teams():
        # Only the caller's own teams, paginated. Listing every team
        # would leak team names and ids to outsiders.
        limit, offset, problem = pagination()
        if problem:
            return err(problem, 400)
        user = current_user()
        total = db().execute(
            "SELECT COUNT(*) AS c FROM team_members WHERE user_id = ?",
            (user,),
        ).fetchone()["c"]
        rows = db().execute(
            """SELECT t.* FROM teams t
               JOIN team_members m ON m.team_id = t.id
               WHERE m.user_id = ? ORDER BY t.id LIMIT ? OFFSET ?""",
            (user, limit, offset),
        ).fetchall()
        return page("teams", [team_json(r) for r in rows],
                    total, limit, offset)

    @app.post("/teams/<int:team_id>/members")
    def add_member(team_id):
        user = current_user()
        if member_team_or_404(team_id, user) is None:
            return err("team not found", 404)
        data = body()
        if data is None:
            return err("JSON body required", 400)
        new_user = str(data.get("user_id", "")).strip()
        if not new_user:
            return err("user_id is required", 400)
        # Membership can only be granted to a registered user: no
        # phantom members, no typosquatted identities.
        if user_or_none(new_user) is None:
            return err("user not found", 404)
        # Invite-only: only a current member can add someone. There is
        # no self-join endpoint, on purpose.
        try:
            db().execute(
                """INSERT INTO team_members (team_id, user_id, role, joined_at)
                   VALUES (?, ?, 'member', ?)""",
                (team_id, new_user, now()),
            )
            db().commit()
        except sqlite3.IntegrityError:
            return err("user is already a member", 409)
        return jsonify({"team_id": team_id, "user_id": new_user,
                        "role": "member"}), 201

    @app.get("/teams/<int:team_id>/members")
    def list_members(team_id):
        if member_team_or_404(team_id, current_user()) is None:
            return err("team not found", 404)
        rows = db().execute(
            "SELECT user_id, role, joined_at FROM team_members "
            "WHERE team_id = ? ORDER BY joined_at",
            (team_id,),
        ).fetchall()
        return jsonify([dict(r) for r in rows])

    # ---------- notes ----------

    @app.post("/teams/<int:team_id>/notes")
    def create_note(team_id):
        author = current_user()
        if member_team_or_404(team_id, author) is None:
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
        if tags:
            set_tags(cur.lastrowid, tags)
        db().commit()
        return jsonify(note_json(note_or_none(cur.lastrowid))), 201

    @app.get("/teams/<int:team_id>/notes")
    def list_notes(team_id):
        user = current_user()
        if member_team_or_404(team_id, user) is None:
            return err("team not found", 404)
        limit, offset, problem = pagination()
        if problem:
            return err(problem, 400)
        q = request.args.get("q", "").strip()
        tag = request.args.get("tag", "").strip().lower()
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
        rows = db().execute(sql, args).fetchall()
        # Visibility filter in Python so the rule lives in one place;
        # pagination is applied to what the caller may actually see,
        # and total counts visible notes only.
        visible = [note_json(r) for r in rows if can_view(r, user)]
        return page("notes", visible[offset:offset + limit],
                    len(visible), limit, offset)

    @app.get("/notes/<int:note_id>")
    def get_note(note_id):
        row = note_or_none(note_id)
        # 404 (not 403) if the caller may not see it: do not leak
        # that the note exists.
        if row is None or not can_view(row, current_user()):
            return err("note not found", 404)
        return jsonify(note_json(row))

    @app.put("/notes/<int:note_id>")
    def update_note(note_id):
        # Editing a team note is collaborative: any member who can
        # view it may edit it. Deleting is not (see delete_note),
        # and a time-boxed share holder may not edit at all.
        row = note_or_none(note_id)
        if row is None or not can_view(row, current_user()):
            return err("note not found", 404)
        if not can_edit(row, current_user()):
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
        title = str(data.get("title", row["title"])).strip()
        content = str(data.get("content", row["content"]))
        visibility = data.get("visibility", row["visibility"])
        db().execute(
            """UPDATE notes SET title = ?, content = ?,
               visibility = ?, updated_at = ? WHERE id = ?""",
            (title, content, visibility, now(), note_id),
        )
        if tags is not None:
            set_tags(note_id, tags)
        db().commit()
        return jsonify(note_json(note_or_none(note_id)))

    @app.delete("/notes/<int:note_id>")
    def delete_note(note_id):
        user = current_user()
        row = note_or_none(note_id)
        if row is None or not can_view(row, user):
            return err("note not found", 404)
        # Only the author may delete. A teammate can view and edit a
        # shared note, but deletion is destructive, so it stays with
        # the author. The caller can see this note, so 403 is honest
        # here (unlike the 404 above, which protects hidden notes).
        if row["author"] != user:
            return err("only the author can delete this note", 403)
        # Soft delete: shared work should be recoverable, not gone.
        db().execute(
            "UPDATE notes SET deleted_at = ? WHERE id = ?",
            (now(), note_id),
        )
        db().commit()
        return "", 204

    # ---------- time-boxed sharing ----------

    @app.post("/notes/<int:note_id>/shares")
    def create_share(note_id):
        user = current_user()
        row = note_or_none(note_id)
        if row is None or not can_view(row, user):
            return err("note not found", 404)
        # Only the author grants shares, like only the author deletes.
        if row["author"] != user:
            return err("only the author can share this note", 403)
        data = body()
        if data is None:
            return err("JSON body required", 400)
        guest = str(data.get("user_id", "")).strip()
        if not guest:
            return err("user_id is required", 400)
        # Shares go only to registered users: an unregistered name is
        # an identity anyone could claim at the header.
        if user_or_none(guest) is None:
            return err("user not found", 404)
        # Two ways to set the box: "hours" (a number from now) or an
        # explicit "expires_at" ISO timestamp. One is required, and
        # it must be in the future: an already-expired share is a
        # client error, not a silent no-op.
        try:
            if "hours" in data:
                hours = float(data["hours"])
                if hours <= 0:
                    raise ValueError
                expiry = datetime.now(timezone.utc) + timedelta(hours=hours)
            elif "expires_at" in data:
                expiry = parse_time(data["expires_at"])
            else:
                return err("hours or expires_at is required", 400)
        except (ValueError, TypeError):
            return err("invalid expiry", 400)
        if expiry <= datetime.now(timezone.utc):
            return err("expiry must be in the future", 400)
        db().execute(
            """INSERT INTO shares (note_id, shared_with, expires_at, created_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(note_id, shared_with)
               DO UPDATE SET expires_at = excluded.expires_at""",
            (note_id, guest, expiry.isoformat(), now()),
        )
        db().commit()
        return jsonify({"note_id": note_id, "shared_with": guest,
                        "expires_at": expiry.isoformat(),
                        "access": "read-only"}), 201

    @app.delete("/notes/<int:note_id>/shares/<user_id>")
    def revoke_share(note_id, user_id):
        user = current_user()
        row = note_or_none(note_id)
        if row is None or not can_view(row, user):
            return err("note not found", 404)
        if row["author"] != user:
            return err("only the author can revoke shares", 403)
        cur = db().execute(
            "DELETE FROM shares WHERE note_id = ? AND shared_with = ?",
            (note_id, user_id),
        )
        db().commit()
        if cur.rowcount == 0:
            return err("share not found", 404)
        return "", 204

    @app.get("/shared-with-me")
    def shared_with_me():
        limit, offset, problem = pagination()
        if problem:
            return err(problem, 400)
        user = current_user()
        rows = db().execute(
            """SELECT n.*, s.expires_at AS shared_until FROM shares s
               JOIN notes n ON n.id = s.note_id
               WHERE s.shared_with = ? AND n.deleted_at IS NULL
               ORDER BY s.expires_at""",
            (user,),
        ).fetchall()
        live = []
        for r in rows:
            if parse_time(r["shared_until"]) > datetime.now(timezone.utc):
                item = note_json(r)
                item["shared_until"] = r["shared_until"]
                live.append(item)
        return page("notes", live[offset:offset + limit],
                    len(live), limit, offset)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(port=5000)
