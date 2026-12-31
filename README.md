# Team Notes Service

A small REST backend for a note-taking service shared by several small
teams. A user belongs to work through a team: notes created in a team are
shared with that team by default, and a note can be marked private when
it should only be visible to its author.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py          # serves on http://localhost:5000
```

The database is a SQLite file (`notes.db` by default, override with the
`NOTES_DB` environment variable). It is created automatically on start.
Delete the file to start over.

## Test it

```bash
pip install -r requirements.txt
pytest -q
```

Tests use a temporary database per test run, so they never touch real
data.

## Quick tour

```bash
# who am I in these examples? the X-User-Id header (see Design choice 1)
curl -X POST localhost:5000/teams -H 'Content-Type: application/json' \
  -d '{"name": "Alpha"}'

curl -X POST localhost:5000/teams/1/notes \
  -H 'Content-Type: application/json' -H 'X-User-Id: alice' \
  -d '{"title": "Deploy plan", "content": "Ship on Friday"}'

curl localhost:5000/teams/1/notes -H 'X-User-Id: bob'      # shared: bob sees it
curl "localhost:5000/teams/1/notes?q=deploy" -H 'X-User-Id: alice'
curl -X PUT localhost:5000/notes/1 -H 'Content-Type: application/json' \
  -H 'X-User-Id: bob' -d '{"title": "Deploy plan v2"}'
curl -X DELETE localhost:5000/notes/1 -H 'X-User-Id: alice'
```

## API

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | Liveness check |
| POST | `/teams` | Body: `{"name": "..."}`. 409 if the name is taken |
| GET | `/teams` | List teams |
| POST | `/teams/<id>/notes` | Requires `X-User-Id`. Body: `title` (required), `content`, `visibility` (`team` default, or `private`) |
| GET | `/teams/<id>/notes` | List visible notes, newest first. `?q=` searches title and content |
| GET | `/notes/<id>` | One note, if visible to the caller |
| PUT | `/notes/<id>` | Partial update: `title`, `content`, and/or `visibility` |
| DELETE | `/notes/<id>` | Soft delete (see Design choice 2). Returns 204 |

Errors are JSON (`{"error": "..."}`) with a 400 for invalid input, 404
for a missing (or not visible) resource, and 409 for a duplicate team
name.

## Design choices I spent the most time on

### 1. The sharing and visibility model

The prompt is about notes "used and shared amongst several small teams",
so the sharing rule is the product, not an afterthought. I kept it to
two values: a note is either visible to its whole team (the default,
because the common case in a small team is sharing) or private to its
author. Every read, update, and delete goes through one function,
`can_view`, so the rule cannot drift between endpoints.

Two details follow from treating this as a security boundary, even in a
small service:

- A private note returns **404, not 403**, to anyone but its author.
  A 403 confirms the note exists and invites enumeration.
- Identity is an `X-User-Id` header, deliberately. Real authentication
  (OIDC tokens, sessions) and a team-membership table are the first
  things this service needs in production, but building a half-real
  login inside this exercise would have produced something that looks
  secure and is not. The header is an explicit, replaceable stub: all
  authorization decisions already sit behind `current_user()` and
  `can_view()`, so swapping in verified token claims later changes one
  function, not every endpoint. I would rather ship an honest stub than
  a pretend security model.

The tradeoff: with no membership table, "team visibility" means anyone
who knows a team id can read its team notes. That is acceptable for
this scope and is called out here rather than hidden.

### 2. SQLite storage, with soft deletes

I chose SQLite over two obvious alternatives:

- **In-memory storage** is less code, but notes that vanish on restart
  fail the basic job of a note-taking service, and reviewers cannot run
  the service twice and see the same data.
- **Postgres** is the production-shaped answer, but it adds a server to
  install and configure just to review this exercise. SQLite gives real
  persistence, transactions, and uniqueness enforcement (duplicate team
  names are a database constraint, surfaced as 409) with zero setup.
  The SQL is standard and the access is isolated in helper functions,
  so moving to Postgres is a contained change, not a rewrite.

Deletes are **soft**: `DELETE` sets `deleted_at` and reads filter it
out. In a shared workspace, an accidental delete of someone else's note
should be recoverable, and a hard delete makes that impossible for the
cost of one nullable column and one `WHERE` clause. The tradeoff is
that deleted rows accumulate and a real deployment needs a retention /
purge job, which is listed below.

### 3. Scope: one module, complete core, no extras

The service is a single Flask module, about 230 lines. That is a
deliberate time-box decision, not the production shape. The boundaries
that matter are kept inside the module: route handlers only do HTTP
work (parse, validate, status codes), storage helpers own the SQL, and
`can_view` owns authorization. Splitting into `routes.py` /
`store.py` / `models.py` later is mechanical because those seams
already exist as functions.

What I included, because a note service is not credible without it:
validation with useful error messages, search over title and content,
timestamps, and tests for the visibility rules, not just the happy
path.

What I deliberately left out: user accounts and team membership,
pagination, tags, note history, and file attachments. Each is a real
feature; none of them changes the core design, and adding any of them
half-finished would have weakened the parts that are finished.

## What I would change, add, or stop doing with more time

**Change**

- Replace the `X-User-Id` stub with OIDC authentication and add a
  membership table (`user`, `team_member`) so team visibility means
  "member of this team", enforced in `can_view`.
- Move from SQLite to Postgres once there is more than one service
  instance, since SQLite allows only one writer at a time.

**Add**

- Pagination on the list endpoint (`limit` / `offset` with a stable
  ordering) before any team has thousands of notes.
- Note version history: the update endpoint overwrites today, and in a
  shared editor, who changed what matters.
- Per-note sharing with named users, as a third visibility option,
  once membership exists to build it on.
- A purge job for soft-deleted notes (for example, hard delete after
  30 days) and an index on `(team_id, updated_at)`.
- A `Dockerfile` and structured logging / request ids, so the service
  can be run and debugged the same way in every environment.

**Stop doing**

- Filtering visibility in Python after the SQL query. It keeps the
  rule in one obvious place at this scale, but it reads rows the caller
  may not see; with membership in place, that filter belongs in the
  query.
- String search with `LIKE`. Fine for small teams, but I would move to
  a real full-text index rather than tuning patterns.

## Commit history

The history is part of the submission and is in this repository:
the service was committed first, then its tests, then this README,
so each step can be reviewed on its own.
