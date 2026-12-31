# Team Notes Service

A small REST backend for a note-taking service shared by several small
teams. Users register, form teams, and keep notes in them. Notes are
shared with the team's members by default; the author can keep a note
private, control its tags, delete it, and grant a specific person
temporary, read-only access to it with an expiry time. List endpoints
are paginated, and notes can be searched by text or by tag.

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

Callers identify themselves with an `X-User-Id` header, and the id
must belong to a registered user (see Design choice 1).

```bash
# Register two users
curl -X POST localhost:5000/users -H 'Content-Type: application/json' \
  -d '{"user_id": "alice", "display_name": "Alice"}'
curl -X POST localhost:5000/users -H 'Content-Type: application/json' \
  -d '{"user_id": "bob", "display_name": "Bob"}'

# Alice creates a team; she becomes its owner and first member
curl -X POST localhost:5000/teams -H 'Content-Type: application/json' \
  -H 'X-User-Id: alice' -d '{"name": "Alpha"}'

# Alice adds Bob. Membership is invite-only: there is no self-join.
curl -X POST localhost:5000/teams/1/members \
  -H 'Content-Type: application/json' -H 'X-User-Id: alice' \
  -d '{"user_id": "bob"}'

curl -X POST localhost:5000/teams/1/notes \
  -H 'Content-Type: application/json' -H 'X-User-Id: alice' \
  -d '{"title": "Deploy plan", "content": "Ship on Friday", "tags": ["deploy"]}'

curl localhost:5000/teams/1/notes -H 'X-User-Id: bob'    # member: sees it
curl localhost:5000/teams/1/notes -H 'X-User-Id: carol'  # unregistered: 401
curl "localhost:5000/teams/1/notes?tag=deploy&limit=10" -H 'X-User-Id: bob'

# Alice gives Carol (registered, outside the team) 24 hours of
# read-only access to note 1. Carol cannot edit, delete, or re-share
# it, and her access ends on its own when the time runs out.
curl -X POST localhost:5000/users -H 'Content-Type: application/json' \
  -d '{"user_id": "carol", "display_name": "Carol"}'
curl -X POST localhost:5000/notes/1/shares \
  -H 'Content-Type: application/json' -H 'X-User-Id: alice' \
  -d '{"user_id": "carol", "hours": 24}'
curl localhost:5000/shared-with-me -H 'X-User-Id: carol'

# Only the author can delete a note. Bob's attempt would return 403.
curl -X DELETE localhost:5000/notes/1 -H 'X-User-Id: alice'
```

## API

List endpoints return an envelope: `{"<key>": [...], "total": N,
"limit": L, "offset": O}`. `total` counts only what the caller is
allowed to see.

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | Liveness check, the only open route besides registration |
| POST | `/users` | Register: `{"user_id": "...", "display_name": "..."}`. 409 if taken, 400 for an invalid id |
| GET | `/users/<id>` | A registered user's public profile |
| POST | `/teams` | Creator becomes owner. Body: `{"name": "..."}`. 409 if the name is taken |
| GET | `/teams` | Only the caller's own teams. Paginated |
| POST | `/teams/<id>/members` | Members only, and the new member must be a registered user. 409 if already a member |
| GET | `/teams/<id>/members` | Members only |
| POST | `/teams/<id>/notes` | Members only. Body: `title` (required), `content`, `visibility` (`team` default, or `private`), `tags` (list, max 10) |
| GET | `/teams/<id>/notes` | Members only. Visible notes, newest first. Paginated. Filters: `?q=` text search, `?tag=` tag search, combinable |
| GET | `/notes/<id>` | One note, if the caller may view it (member, author, or live share) |
| PUT | `/notes/<id>` | Members who can view it. Partial update incl. `tags` (replaces the tag set). Share holders get 403 |
| DELETE | `/notes/<id>` | **Author only** (403 for other members). Soft delete, returns 204 |
| POST | `/notes/<id>/shares` | **Author only**, recipient must be registered. Body: `{"user_id": "...", "hours": 24}` or `{"user_id": "...", "expires_at": "<ISO 8601>"}` |
| DELETE | `/notes/<id>/shares/<user_id>` | Author only. Revokes a share early |
| GET | `/shared-with-me` | Notes shared with the caller that have not expired, with `shared_until`. Paginated |

Errors are JSON (`{"error": "..."}`): 400 for invalid input, 401 for
an unregistered or missing identity, 403 when the caller may see a
resource but may not do this to it (deleting or sharing someone else's
note), 404 for a missing resource *or one the caller may not see at
all*, and 409 for a duplicate user id, team name, or member.

### Pagination

`limit` defaults to 20 and is capped at 100; `offset` defaults to 0.
Non-integer or negative values are 400. The cap is a security and
cost decision as much as a usability one: no caller, including a
compromised client, can pull an unbounded result set in one request.

### Tags

Tags are stored in a normalized `note_tags` table with an index on
the tag, not as a string inside the note, so tag search is an indexed
lookup and cannot be confused with text search. Tags are normalized
on write (lowercased, trimmed, de-duplicated) and validated (letters,
digits, `-` and `_`, max 30 characters, max 10 per note), so
`?tag=Deploy` and `?tag=deploy` find the same notes and junk tags
cannot be stored.

## Design choices I spent the most time on

### 1. The access model: registered users, membership, and who can do what

The prompt is about notes "used and shared amongst several small
teams", so access control is the product, not an afterthought. It has
four layers, enforced centrally (`require_registered_user`,
`is_member`, `can_view`) so the rules cannot drift between endpoints:

- **Users are real records.** Every route except `/health` and
  registration requires an `X-User-Id` that belongs to a registered
  user; anything else is 401 before a handler runs. An asserted name
  that was never registered is not an identity. Memberships and
  shares can only be granted to registered users, so there are no
  phantom members and no shares to names anyone could claim.
- **Membership gates the team.** Creating a team makes the creator
  its owner. Only a current member can add a new member; there is no
  self-join endpoint, on purpose. A non-member gets 404 for the
  team's notes and member list, exactly as if the team did not exist,
  and `GET /teams` only ever returns the caller's own teams. Knowing
  a team id is worth nothing on its own.
- **Visibility is the author's choice.** A note is `team` (the
  default, because the common case in a small team is sharing) or
  `private` (author only). Only the author changes visibility. A
  private note returns **404, not 403**, to a teammate: a 403 confirms
  the note exists and invites enumeration.
- **Destructive and granting actions belong to the author.** Any
  member who can view a team note may edit it, because a shared note
  nobody else can fix is not really shared. But only the author can
  delete a note or share it onward. A teammate who tries gets 403:
  they are allowed to see the note, so there is nothing to hide, and
  403 says honestly "you may not do that".

Identity is still an `X-User-Id` header, deliberately. Real
authentication (OIDC tokens, passwords, sessions) is the first thing
this service needs in production, but a half-real login built inside
this exercise would look secure and not be. What registration buys
today is a checked identity namespace and real foreign keys for
members, authors, and share recipients; the authorization rules
behind it are the real thing, and they sit behind `current_user()` so
verified token claims can replace the header without touching them. I
would rather ship an honest stub with real rules behind it than a
pretend security model.

### 2. Time-boxed sharing

Sometimes the right answer is neither "team" nor "private": a person
outside the team needs to see one note, for a while. So the author
can grant a named, registered user a share with an expiry, set either
as a number of hours or an explicit timestamp. The design points I
cared about:

- **Read-only.** A share grants `can_view`, never the right to edit,
  delete, or re-share. Least privilege by default.
- **Expiry is enforced on every read**, not just when the share is
  created, and an already-past expiry is rejected with 400 at
  creation instead of silently granting nothing. Expired shares stay
  in the table as a record that the grant happened; they grant no
  access.
- **Revocable.** The author can end a share early with DELETE,
  because a time box you cannot cut short is only half a control.
- The recipient finds shared notes at `GET /shared-with-me`, with
  the expiry shown as `shared_until`, so temporary access is visible
  to the person who has it, not a surprise.

The tradeoff: shares are per user, not link-based. A shareable link
would be more convenient and much easier to leak or forward, so I
chose named recipients whose access can be checked and revoked.

### 3. SQLite storage, with soft deletes

I chose SQLite over two obvious alternatives:

- **In-memory storage** is less code, but notes that vanish on
  restart fail the basic job of a note-taking service, and reviewers
  cannot run the service twice and see the same data.
- **Postgres** is the production-shaped answer, but it adds a server
  to install and configure just to review this exercise. SQLite gives
  real persistence, transactions, and uniqueness enforcement
  (duplicate user ids, team names, memberships, and tags are database
  constraints) with zero setup. The SQL is standard and the access is
  isolated in helper functions, so moving to Postgres is a contained
  change, not a rewrite.

Deletes are **soft**: `DELETE` sets `deleted_at` and reads filter it
out. Even with author-only deletion, an author can delete the wrong
note, and in a shared workspace that should be recoverable. The cost
is one nullable column and one `WHERE` clause. The tradeoff is that
deleted rows accumulate and a real deployment needs a retention /
purge job, which is listed below.

Scope note: the service is a single Flask module. That is a
deliberate time-box decision, not the production shape. The
boundaries that matter are kept inside the module: route handlers
only do HTTP work (parse, validate, status codes), storage helpers
own the SQL, and the access functions own authorization. Splitting
into `routes.py` / `store.py` / `models.py` later is mechanical
because those seams already exist as functions.

## What I would change, add, or stop doing with more time

**Change**

- Replace the `X-User-Id` header with OIDC authentication, so
  identity is verified rather than asserted against the user table.
  The membership, visibility, and share rules behind it would not
  change.
- Move from SQLite to Postgres once there is more than one service
  instance, since SQLite allows only one writer at a time.

**Add**

- Roles beyond owner/member (for example, a read-only member role),
  now that users and membership exist to attach them to.
- An audit trail for shares and deletes: who granted access, who
  used it, and who revoked it. Time-boxed access without a record of
  it is only half finished.
- Note version history: the update endpoint overwrites today, and in
  a shared editor, who changed what matters.
- Cursor-based pagination as an alternative to offset, which can
  skip or repeat rows when notes are edited mid-scroll.
- A purge job for soft-deleted notes (for example, hard delete after
  30 days) and a cleanup policy for expired share rows.
- A `Dockerfile` and structured logging / request ids, so the
  service can be run and debugged the same way in every environment.

**Stop doing**

- Filtering visibility in Python after the SQL query in the list
  endpoint. It keeps the rule in one obvious place at this scale and
  lets `total` count only visible notes, but it reads rows the caller
  may not see; the filter belongs in the query once the access model
  settles.
- String search with `LIKE`. Fine for small teams, but I would move
  to a real full-text index rather than tuning patterns. Tag search
  already uses an indexed table and would not change.

## Commit history

The history is part of the submission and is in this repository: the
service was committed first, then its tests, then this README, then
the access-control hardening (membership, author-only delete, and
time-boxed sharing) with its tests, and then users, pagination, and
tags with their tests, so each step can be reviewed on its own.
