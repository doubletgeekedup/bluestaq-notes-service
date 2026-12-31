import pytest

from app import create_app


@pytest.fixture()
def client(tmp_path):
    app = create_app(str(tmp_path / "test.db"))
    app.config.update(TESTING=True)
    return app.test_client()


def hdr(user):
    return {"X-User-Id": user}


def register(client, user, name=None):
    r = client.post("/users", json={"user_id": user,
                                    "display_name": name or user.title()})
    assert r.status_code in (201, 409)  # 409 = already registered
    return r


def make_team(client, name="Alpha", user="alice"):
    register(client, user)
    r = client.post("/teams", json={"name": name}, headers=hdr(user))
    assert r.status_code == 201
    return r.get_json()["id"]


def add_member(client, team_id, new_user, by="alice"):
    register(client, new_user)
    return client.post(f"/teams/{team_id}/members",
                       json={"user_id": new_user}, headers=hdr(by))


def make_note(client, team_id, user="alice", **kw):
    data = {"title": "First note", "content": "hello"}
    data.update(kw)
    return client.post(f"/teams/{team_id}/notes", json=data,
                       headers=hdr(user))


def list_notes(client, team_id, user="alice", query=""):
    r = client.get(f"/teams/{team_id}/notes{query}", headers=hdr(user))
    assert r.status_code == 200
    return r.get_json()


def share(client, note_id, guest, by="alice", **kw):
    register(client, guest)
    data = {"user_id": guest}
    data.update(kw)
    return client.post(f"/notes/{note_id}/shares", json=data,
                       headers=hdr(by))


# ---------- users ----------

def test_health(client):
    assert client.get("/health").get_json() == {"status": "ok"}


def test_user_registration(client):
    r = client.post("/users", json={"user_id": "alice",
                                    "display_name": "Alice A"})
    assert r.status_code == 201
    r = client.post("/users", json={"user_id": "alice"})
    assert r.status_code == 409  # duplicate
    r = client.post("/users", json={"user_id": "bad id!"})
    assert r.status_code == 400  # invalid user_id
    r = client.get("/users/alice", headers=hdr("alice"))
    assert r.get_json()["display_name"] == "Alice A"


def test_unregistered_caller_rejected_everywhere(client):
    # No header, and a made-up header, both fail: 401.
    assert client.get("/teams").status_code == 401
    assert client.get("/teams", headers=hdr("ghost")).status_code == 401
    assert client.post("/teams", json={"name": "X"},
                       headers=hdr("ghost")).status_code == 401


def test_membership_requires_registered_user(client):
    team = make_team(client)
    r = client.post(f"/teams/{team}/members",
                    json={"user_id": "never-registered"},
                    headers=hdr("alice"))
    assert r.status_code == 404


def test_share_requires_registered_guest(client):
    team = make_team(client)
    note_id = make_note(client, team).get_json()["id"]
    r = client.post(f"/notes/{note_id}/shares",
                    json={"user_id": "never-registered", "hours": 1},
                    headers=hdr("alice"))
    assert r.status_code == 404


# ---------- teams and membership ----------

def test_create_team_and_duplicate(client):
    make_team(client)
    register(client, "bob")
    r = client.post("/teams", json={"name": "Alpha"}, headers=hdr("bob"))
    assert r.status_code == 409
    r = client.post("/teams", json={}, headers=hdr("alice"))
    assert r.status_code == 400


def test_teams_list_shows_only_my_teams(client):
    make_team(client, user="alice")
    register(client, "bob")
    mine = client.get("/teams", headers=hdr("alice")).get_json()
    assert mine["total"] == 1 and len(mine["teams"]) == 1
    theirs = client.get("/teams", headers=hdr("bob")).get_json()
    assert theirs["total"] == 0 and theirs["teams"] == []


def test_membership_required_for_notes(client):
    team = make_team(client)  # alice only
    register(client, "bob")
    # Bob is registered but not a member: team looks nonexistent.
    assert make_note(client, team, user="bob").status_code == 404
    assert client.get(f"/teams/{team}/notes",
                      headers=hdr("bob")).status_code == 404

    assert add_member(client, team, "bob").status_code == 201
    assert add_member(client, team, "bob").status_code == 409
    note_id = make_note(client, team, user="alice").get_json()["id"]
    assert client.get(f"/notes/{note_id}",
                      headers=hdr("bob")).status_code == 200


def test_non_member_cannot_add_members(client):
    team = make_team(client)
    register(client, "mallory")
    r = add_member(client, team, "mallory", by="mallory")
    assert r.status_code == 404


# ---------- notes ----------

def test_crud_round_trip(client):
    team = make_team(client)
    add_member(client, team, "bob")
    r = make_note(client, team)
    assert r.status_code == 201
    note = r.get_json()
    assert note["visibility"] == "team"
    assert note["tags"] == []

    r = client.get(f"/notes/{note['id']}", headers=hdr("bob"))
    assert r.status_code == 200

    r = client.put(f"/notes/{note['id']}", json={"title": "Updated"},
                   headers=hdr("bob"))
    assert r.get_json()["title"] == "Updated"  # editing is collaborative

    r = client.delete(f"/notes/{note['id']}", headers=hdr("alice"))
    assert r.status_code == 204
    assert client.get(f"/notes/{note['id']}",
                      headers=hdr("alice")).status_code == 404


def test_only_author_can_delete(client):
    team = make_team(client)
    add_member(client, team, "bob")
    note_id = make_note(client, team, user="alice").get_json()["id"]

    r = client.delete(f"/notes/{note_id}", headers=hdr("bob"))
    assert r.status_code == 403
    assert client.get(f"/notes/{note_id}",
                      headers=hdr("alice")).status_code == 200

    assert client.delete(f"/notes/{note_id}",
                         headers=hdr("alice")).status_code == 204


def test_private_note_hidden_from_teammates(client):
    team = make_team(client)
    add_member(client, team, "bob")
    note_id = make_note(client, team,
                        visibility="private").get_json()["id"]

    assert client.get(f"/notes/{note_id}",
                      headers=hdr("bob")).status_code == 404
    assert list_notes(client, team, user="bob")["notes"] == []
    assert client.get(f"/notes/{note_id}",
                      headers=hdr("alice")).status_code == 200


def test_author_controls_visibility(client):
    team = make_team(client)
    add_member(client, team, "bob")
    note_id = make_note(client, team).get_json()["id"]
    client.put(f"/notes/{note_id}", json={"visibility": "private"},
               headers=hdr("alice"))
    assert client.get(f"/notes/{note_id}",
                      headers=hdr("bob")).status_code == 404


def test_search(client):
    team = make_team(client)
    make_note(client, team, title="Deploy plan", content="ship it")
    make_note(client, team, title="Lunch", content="tacos")
    data = list_notes(client, team, query="?q=deploy")
    assert data["total"] == 1
    assert data["notes"][0]["title"] == "Deploy plan"


def test_create_note_validation(client):
    team = make_team(client)
    assert make_note(client, team, title="  ").status_code == 400
    assert make_note(client, 999).status_code == 404
    assert make_note(client, team,
                     visibility="public").status_code == 400


# ---------- pagination ----------

def test_pagination(client):
    team = make_team(client)
    for i in range(5):
        make_note(client, team, title=f"Note {i}")
    page1 = list_notes(client, team, query="?limit=2&offset=0")
    assert page1["total"] == 5 and len(page1["notes"]) == 2
    assert page1["limit"] == 2 and page1["offset"] == 0
    page3 = list_notes(client, team, query="?limit=2&offset=4")
    assert len(page3["notes"]) == 1
    ids = {n["id"] for n in page1["notes"]}
    ids |= {n["id"] for n in
            list_notes(client, team, query="?limit=2&offset=2")["notes"]}
    assert len(ids) == 4  # pages do not overlap


def test_pagination_limits_enforced(client):
    team = make_team(client)
    make_note(client, team)
    # Over the cap: clamped to 100, not an error and not unbounded.
    data = list_notes(client, team, query="?limit=10000")
    assert data["limit"] == 100
    r = client.get(f"/teams/{team}/notes?limit=0", headers=hdr("alice"))
    assert r.status_code == 400
    r = client.get(f"/teams/{team}/notes?limit=abc",
                   headers=hdr("alice"))
    assert r.status_code == 400
    r = client.get(f"/teams/{team}/notes?offset=-1",
                   headers=hdr("alice"))
    assert r.status_code == 400


# ---------- tags ----------

def test_tags_create_and_search(client):
    team = make_team(client)
    r = make_note(client, team, title="Deploy plan",
                  tags=["Deploy", " infra ", "deploy"])
    assert r.status_code == 201
    # Normalized: lowercased, trimmed, de-duplicated, sorted.
    assert r.get_json()["tags"] == ["deploy", "infra"]
    make_note(client, team, title="Lunch", tags=["food"])

    by_tag = list_notes(client, team, query="?tag=DEPLOY")
    assert by_tag["total"] == 1
    assert by_tag["notes"][0]["title"] == "Deploy plan"
    assert list_notes(client, team,
                      query="?tag=missing")["total"] == 0
    # Tag search combines with text search.
    both = list_notes(client, team, query="?tag=infra&q=lunch")
    assert both["total"] == 0


def test_tags_update_and_validation(client):
    team = make_team(client)
    note_id = make_note(client, team, tags=["a"]).get_json()["id"]
    r = client.put(f"/notes/{note_id}", json={"tags": ["B", "c"]},
                   headers=hdr("alice"))
    assert r.get_json()["tags"] == ["b", "c"]
    r = client.put(f"/notes/{note_id}", json={"tags": "notalist"},
                   headers=hdr("alice"))
    assert r.status_code == 400
    assert make_note(client, team,
                     tags=["bad tag!"]).status_code == 400
    too_many = [f"t{i}" for i in range(11)]
    assert make_note(client, team, tags=too_many).status_code == 400


# ---------- time-boxed sharing ----------

def test_time_boxed_share_grants_read_only_access(client):
    team = make_team(client)
    note_id = make_note(client, team,
                        visibility="private").get_json()["id"]
    register(client, "carol")
    assert client.get(f"/notes/{note_id}",
                      headers=hdr("carol")).status_code == 404

    r = share(client, note_id, "carol", hours=24)
    assert r.status_code == 201
    assert r.get_json()["access"] == "read-only"

    assert client.get(f"/notes/{note_id}",
                      headers=hdr("carol")).status_code == 200
    mine = client.get("/shared-with-me",
                      headers=hdr("carol")).get_json()
    assert [n["id"] for n in mine["notes"]] == [note_id]
    assert "shared_until" in mine["notes"][0]

    assert client.put(f"/notes/{note_id}", json={"title": "Hacked"},
                      headers=hdr("carol")).status_code == 403
    assert client.delete(f"/notes/{note_id}",
                         headers=hdr("carol")).status_code == 403
    assert share(client, note_id, "dave",
                 by="carol", hours=1).status_code == 403


def test_expired_share_grants_nothing(client, tmp_path):
    import sqlite3
    from datetime import datetime, timedelta, timezone

    team = make_team(client)
    note_id = make_note(client, team,
                        visibility="private").get_json()["id"]
    assert share(client, note_id, "carol", hours=24).status_code == 201

    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    conn = sqlite3.connect(str(tmp_path / "test.db"))
    conn.execute("UPDATE shares SET expires_at = ?", (past,))
    conn.commit()
    conn.close()

    assert client.get(f"/notes/{note_id}",
                      headers=hdr("carol")).status_code == 404
    mine = client.get("/shared-with-me",
                      headers=hdr("carol")).get_json()
    assert mine["notes"] == []


def test_share_validation_and_revoke(client):
    team = make_team(client)
    add_member(client, team, "bob")
    note_id = make_note(client, team).get_json()["id"]

    assert share(client, note_id, "carol",
                 by="bob", hours=24).status_code == 403
    assert share(client, note_id, "carol").status_code == 400
    past = "2000-01-01T00:00:00+00:00"
    assert share(client, note_id, "carol",
                 expires_at=past).status_code == 400

    assert share(client, note_id, "carol", hours=2).status_code == 201
    r = client.delete(f"/notes/{note_id}/shares/carol",
                      headers=hdr("alice"))
    assert r.status_code == 204
    assert client.get(f"/notes/{note_id}",
                      headers=hdr("carol")).status_code == 404
    r = client.delete(f"/notes/{note_id}/shares/carol",
                      headers=hdr("alice"))
    assert r.status_code == 404
