import pytest

from app import create_app


@pytest.fixture()
def client(tmp_path):
    app = create_app(str(tmp_path / "test.db"))
    app.config.update(TESTING=True)
    return app.test_client()


def hdr(user):
    return {"X-User-Id": user}


def make_team(client, name="Alpha", user="alice"):
    r = client.post("/teams", json={"name": name}, headers=hdr(user))
    assert r.status_code == 201
    return r.get_json()["id"]


def add_member(client, team_id, new_user, by="alice"):
    return client.post(f"/teams/{team_id}/members",
                       json={"user_id": new_user}, headers=hdr(by))


def make_note(client, team_id, user="alice", **kw):
    data = {"title": "First note", "content": "hello"}
    data.update(kw)
    return client.post(f"/teams/{team_id}/notes", json=data,
                       headers=hdr(user))


def test_health(client):
    assert client.get("/health").get_json() == {"status": "ok"}


def test_create_team_and_duplicate(client):
    make_team(client)
    r = client.post("/teams", json={"name": "Alpha"}, headers=hdr("bob"))
    assert r.status_code == 409
    r = client.post("/teams", json={}, headers=hdr("alice"))
    assert r.status_code == 400
    r = client.post("/teams", json={"name": "NoUser"})
    assert r.status_code == 400  # creator identity required


def test_teams_list_shows_only_my_teams(client):
    make_team(client, user="alice")
    assert len(client.get("/teams", headers=hdr("alice")).get_json()) == 1
    assert client.get("/teams", headers=hdr("bob")).get_json() == []


def test_membership_required_for_notes(client):
    team = make_team(client)  # alice only
    # Bob is not a member: the team looks nonexistent to him.
    assert make_note(client, team, user="bob").status_code == 404
    assert client.get(f"/teams/{team}/notes",
                      headers=hdr("bob")).status_code == 404

    # Alice adds Bob; now he can read and create.
    assert add_member(client, team, "bob").status_code == 201
    assert add_member(client, team, "bob").status_code == 409
    r = make_note(client, team, user="alice")
    note_id = r.get_json()["id"]
    assert client.get(f"/notes/{note_id}",
                      headers=hdr("bob")).status_code == 200


def test_non_member_cannot_add_members(client):
    team = make_team(client)
    r = add_member(client, team, "mallory", by="mallory")
    assert r.status_code == 404


def test_crud_round_trip(client):
    team = make_team(client)
    add_member(client, team, "bob")
    r = make_note(client, team)
    assert r.status_code == 201
    note = r.get_json()
    assert note["visibility"] == "team"

    r = client.get(f"/notes/{note['id']}", headers=hdr("bob"))
    assert r.status_code == 200  # team notes are shared with members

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
    assert r.status_code == 403  # bob can view it, but it is not his
    assert client.get(f"/notes/{note_id}",
                      headers=hdr("alice")).status_code == 200

    r = client.delete(f"/notes/{note_id}", headers=hdr("alice"))
    assert r.status_code == 204


def test_private_note_hidden_from_teammates(client):
    team = make_team(client)
    add_member(client, team, "bob")
    r = make_note(client, team, visibility="private")
    note_id = r.get_json()["id"]

    as_bob = client.get(f"/notes/{note_id}", headers=hdr("bob"))
    assert as_bob.status_code == 404  # not 403: no existence leak

    listed = client.get(f"/teams/{team}/notes",
                        headers=hdr("bob")).get_json()
    assert listed == []

    as_alice = client.get(f"/notes/{note_id}", headers=hdr("alice"))
    assert as_alice.status_code == 200


def test_author_controls_visibility(client):
    team = make_team(client)
    add_member(client, team, "bob")
    note_id = make_note(client, team).get_json()["id"]
    # Author shares it, then takes it private again.
    client.put(f"/notes/{note_id}", json={"visibility": "private"},
               headers=hdr("alice"))
    assert client.get(f"/notes/{note_id}",
                      headers=hdr("bob")).status_code == 404


def test_search(client):
    team = make_team(client)
    make_note(client, team, title="Deploy plan", content="ship it")
    make_note(client, team, title="Lunch", content="tacos")
    rows = client.get(f"/teams/{team}/notes?q=deploy",
                      headers=hdr("alice")).get_json()
    assert len(rows) == 1
    assert rows[0]["title"] == "Deploy plan"


def share(client, note_id, guest, by="alice", **kw):
    data = {"user_id": guest}
    data.update(kw)
    return client.post(f"/notes/{note_id}/shares", json=data,
                       headers=hdr(by))


def test_time_boxed_share_grants_read_only_access(client):
    team = make_team(client)
    note_id = make_note(client, team,
                        visibility="private").get_json()["id"]
    # Carol is not a team member and cannot see the private note.
    assert client.get(f"/notes/{note_id}",
                      headers=hdr("carol")).status_code == 404

    r = share(client, note_id, "carol", hours=24)
    assert r.status_code == 201
    assert r.get_json()["access"] == "read-only"

    # While the share is live, Carol can read it and find it listed.
    assert client.get(f"/notes/{note_id}",
                      headers=hdr("carol")).status_code == 200
    mine = client.get("/shared-with-me", headers=hdr("carol")).get_json()
    assert [n["id"] for n in mine] == [note_id]
    assert "shared_until" in mine[0]

    # Read-only means read-only: no edit, no delete, no re-share.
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

    # Backdate the expiry in the database: access must stop at once.
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    conn = sqlite3.connect(str(tmp_path / "test.db"))
    conn.execute("UPDATE shares SET expires_at = ?", (past,))
    conn.commit()
    conn.close()

    assert client.get(f"/notes/{note_id}",
                      headers=hdr("carol")).status_code == 404
    assert client.get("/shared-with-me",
                      headers=hdr("carol")).get_json() == []


def test_share_validation_and_revoke(client):
    team = make_team(client)
    add_member(client, team, "bob")
    note_id = make_note(client, team).get_json()["id"]

    # A teammate who is not the author cannot share it out.
    assert share(client, note_id, "carol",
                 by="bob", hours=24).status_code == 403
    # Expiry must exist and be in the future.
    assert share(client, note_id, "carol").status_code == 400
    past = "2000-01-01T00:00:00+00:00"
    assert share(client, note_id, "carol",
                 expires_at=past).status_code == 400

    assert share(client, note_id, "carol", hours=2).status_code == 201
    r = client.delete(f"/notes/{note_id}/shares/carol",
                      headers=hdr("alice"))
    assert r.status_code == 204  # author revokes early
    assert client.get(f"/notes/{note_id}",
                      headers=hdr("carol")).status_code == 404
    r = client.delete(f"/notes/{note_id}/shares/carol",
                      headers=hdr("alice"))
    assert r.status_code == 404  # already gone


def test_create_note_validation(client):
    team = make_team(client)
    assert make_note(client, team, title="  ").status_code == 400
    assert make_note(client, 999).status_code == 404
    assert make_note(client, team,
                     visibility="public").status_code == 400
