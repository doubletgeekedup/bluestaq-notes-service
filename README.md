# Team Notes Service

A small REST backend for a note-taking service shared by several small
teams. Users register, form teams, and keep notes in them. Notes are
shared with the team's members by default; the author can keep a note
private, control its tags, delete it, and grant a specific person
temporary, read-only access to it with an expiry time. List endpoints
are paginated, and notes can be searched by text or by tag. Every
note keeps a full version history, and every significant action
(creation, edits, shares, revocations, deletes) is written to an
audit trail the team can read.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py          # serves on http://localhost:5000
```

The database is a SQLite file (`notes.db` by default, override with the
`NOTES_DB` environment variable). It is created automatically on start.
Delete the file to start over.

### Running it with Docker

A `Dockerfile` is included as a template for containerized runs:

```bash
docker build -t team-notes .
docker run -p 5000:5000 -v team-notes-data:/data team-notes
# API on http://localhost:5000, check GET /health
```

The named volume keeps the database across container restarts and
rebuilds; leave the `-v` flag off for a throwaway run.

Full disclosure on that file: I do not currently have Docker
installed on my system, so the image itself has not been
build-tested; the service is fully tested running natively (see
Test it). The Dockerfile follows the standard shape for a small
Flask service (slim Python base, install requirements, copy the
package, database on a volume), and it should work as written, but
treat it as a starting template: depending on your Docker version
and environment you may need small adjustments, for example pinning
a different base image tag or changing the published port.

## Test it

```bash
pip install -r requirements.txt
pytest -q
```

Tests use a temporary database per test run, so they never touch real
data. They live under `tests/`, split by domain to match the code.

## Project structure

```
run.py                  Entry point only: creates the app, runs it
app/
  __init__.py           create_app() factory: wires everything, no logic
  config.py             DB path, pagination defaults and cap
  db.py                 Connection handling and schema, nothing else
  errors.py             The JSON error shape, in one place
  pagination.py         limit/offset parsing and the list envelope
  timeutil.py           UTC timestamp helpers
  security.py           current_user, the registered-user check,
                        is_member, can_view, can_edit
  audit.py              Audit trail: record() plus team-scoped reads
  users/     routes.py + service.py + repository.py
  teams/     routes.py + service.py + repository.py
  notes/     routes.py + service.py + repository.py + validation.py
  shares/    routes.py + service.py + repository.py
tests/                  One test module per domain, shared conftest
```

### Why not one file?

The first version of this service was a single module, and that was
the right call at that size: everything in view, nothing to wire up.
It stopped being the right call as the service grew, for concrete
reasons rather than taste:

- **Different concerns were sharing one namespace.** HTTP parsing,
  SQL, validation, timestamps, and the access rules all lived side by
  side. In the layout above, a route handler cannot accidentally grow
  a SQL query, because routes call a repository; and SQL cannot leak
  into a handler's status-code logic. The separation is enforced by
  where code lives, not by discipline alone.
- **The access rules are shared, and sharing needs a home.** Notes
  and shares both depend on membership and visibility. In one file
  that is easy; in several files without a plan it becomes either a
  copy or a circular import. So cross-cutting rules live in
  `app/security.py`, above the domains, and both domains call down
  into it.
- **Domains change independently.** Users, teams, notes, and shares
  are separate folders because they change for separate reasons and
  are reviewed by separate eyes in a team setting. Everything about
  tags, for example, is inside `notes/`; a reviewer of a tag change
  never has to read the sharing code. This is organization by domain,
  not by file type: the alternative (all routes in one folder, all
  SQL in another) means one feature change touches every folder.
- **Tests mirror the code.** A failure in `tests/test_sharing.py`
  points at one package. When the tests were one file, every failure
  pointed at everything.
- **It scales by addition, not by editing.** A new domain (say,
  comments) is a new folder with a blueprint registered in
  `create_app`, not another 200 lines in a file everyone is editing.

Each domain is layered the way a Java service would be: **routes
are controllers** (HTTP in, HTTP out, nothing else), **services hold
the business rules**, and **repositories hold the SQL**. The service
layer is not ceremony; it is where the security rules are enforced.
Membership, visibility, author-only actions, and share expiry are
decided in the services, using the shared primitives in
`security.py`, so the rules apply to every caller of the service
layer, not just to whoever comes through these routes. A route
cannot skip a check, because a route never touches a repository;
and a future second entry point (a CLI, a background job, another
API version) inherits the same enforcement instead of re-implementing
it. Services raise a plain `ApiError` (message plus status) rather
than building HTTP responses, and one error handler turns it into
the API's error shape, so the layering does not leak: services know
nothing about Flask, and routes know nothing about rules.

One deliberate limit, so the structure does not become ceremony:
services may read another domain's repository for a check (shares
look up the note and the recipient), but all rule decisions stay in
the calling domain's own service. And the entry point moved from
`app.py` to `run.py`, because a file named `app.py` and the `app`
package cannot cleanly coexist; `run.py` only creates the app and
runs it, and everything testable lives in the package.

## Language choice: Python, because of the time box

My day-to-day work is Java, and this design would look natural in
Java: the domain packages map to Spring components, the routes to
controllers, the services to the service layer, the repositories to
Spring Data repositories, and `security.py` to a filter plus
authorization checks. I built it in
Python with Flask anyway, and the reason is the clock, not the
language:

- **Setup cost.** A credible Java version means a Spring Boot
  project, a Maven or Gradle build, and the JDK toolchain just to run
  it. Flask is one dependency and `python run.py`; a reviewer needs
  nothing but Python to run and test this.
- **Boilerplate cost.** The same endpoints in Java run roughly twice
  the lines once classes, constructors, and type declarations are
  counted. In a fixed time box, those lines come directly out of the
  budget for the access model, the tests, and this README, which are
  what the exercise actually tests.
- **What did not change.** The architecture is language-agnostic on
  purpose: package boundaries, the repository split, and the
  centralized access rules are the decisions that matter, and they
  port to Java mechanically. Python's readability also helps here:
  the logic under review is not hidden behind framework ceremony.

If this were a production service on a Java team, I would build it
in Java and take the setup cost, because the team's stack and
operations matter more than my typing speed. Under a time limit,
with the design as the deliverable, Python was the honest trade.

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
| GET | `/notes/<id>/versions` | Version history, oldest first. Team members only (share holders get 403). Paginated |
| GET | `/notes/<id>/versions/<n>` | One version snapshot: title, content, visibility, tags, `edited_by` |
| GET | `/teams/<id>/audit` | The team's audit trail, newest first. Members only. Paginated |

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
four layers, enforced in the service layer with shared primitives
(`require_registered_user`, `is_member`, `can_view`) so the rules
cannot drift between endpoints and cannot be bypassed by a caller
that skips the routes:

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

Scope note: the code is organized as a package of domain modules
(see Project structure above, including why it is not one file).
Route handlers only translate HTTP, services own the business rules
and make the authorization decisions using `app/security.py`, and
repositories own the SQL, so each concern can change and be tested
on its own.

### 4. Version history and an audit trail

Shared work needs a memory, so two records are kept:

- **Version history.** Creating a note writes version 1; every edit
  appends an immutable snapshot (title, content, visibility, tags,
  and who made the edit). Nothing is overwritten in place, so "what
  did this note say yesterday, and who changed it" is always
  answerable. History is restricted to team members: a time-boxed
  share grants the note as it stands now, not every draft it went
  through, so a share holder gets 403 on the versions endpoints.
- **Audit trail.** Every mutating action is recorded with actor,
  timestamp, and the team and note it touched: registrations, team
  creation, member adds, note creates, updates and deletes, share
  grants (with the recipient and the expiry) and revocations. The
  services write the entry in the same operation as the change, so
  no caller can make a change without leaving the record. The trail
  is read at `GET /teams/<id>/audit`, members only, because it names
  actors, recipients, and deleted notes. This is what makes the
  time-boxed sharing model complete: temporary access that leaves
  no record is only half a control.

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
- Cursor-based pagination as an alternative to offset, which can
  skip or repeat rows when notes are edited mid-scroll.
- A purge job for soft-deleted notes (for example, hard delete after
  30 days) and a cleanup policy for expired share rows.
- Structured logging / request ids, so the service can be debugged
  the same way in every environment.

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
time-boxed sharing) with its tests, then users, pagination, and tags
with their tests, and finally the refactor from a single module into
the domain package layout described above, with the test suite split
to match and passing unchanged in behavior, so each step can be
reviewed on its own. A service layer was then added between the
routes and the repositories in each domain, again with the full test
suite passing unchanged: the behavior was never the point of that
change, the enforcement point was. Finally, note version history, a
full audit trail, and a Dockerfile were added, with their own tests,
so the service can be run in a container and every change it accepts
can be accounted for.
