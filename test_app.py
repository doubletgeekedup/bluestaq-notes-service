import pytest

from app import create_app


@pytest.fixture()
def client(tmp_path):
    app = create_app(str(tmp_path / "test.db"))
    app.config.update(TESTING=True)
    return app.test_client()


def make_team(client, name="Alpha"):
    r = client.post("/teams", json={"name": name})
    assert r.status_code == 201
    return r.get_json()["id"]


def make_note(client, team_id, user="alice", **kw):
    data = {"title": "First note", "content": "hello"}
    data.update(kw)
    return client.post(f"/teams/{team_id}/notes", json=data,
                       headers={"X-User-Id": user})


def test_health(client):
    assert client.get("/health").get_json() == {"status": "ok"}


def test_create_team_and_duplicate(client):
    make_team(client)
    r = client.post("/teams", json={"name": "Alpha"})
    assert r.status_code == 409
    r = client.post("/teams", json={})
    assert r.status_code == 400


def test_create_note_requires_user_and_title(client):
    team = make_team(client)
    r = client.post(f"/teams/{team}/notes", json={"title": "x"})
    assert r.status_code == 400  # no X-User-Id
    r = make_note(client, team, title="  ")
    assert r.status_code == 400  # blank title
    r = make_note(client, 999)
    assert r.status_code == 404  # no such team


def test_crud_round_trip(client):
    team = make_team(client)
    r = make_note(client, team)
    assert r.status_code == 201
    note = r.get_json()
    assert note["visibility"] == "team"

    r = client.get(f"/notes/{note['id']}",
                   headers={"X-User-Id": "bob"})
    assert r.status_code == 200  # team notes are shared

    r = client.put(f"/notes/{note['id']}", json={"title": "Updated"},
                   headers={"X-User-Id": "bob"})
    assert r.get_json()["title"] == "Updated"

    r = client.delete(f"/notes/{note['id']}",
                      headers={"X-User-Id": "alice"})
    assert r.status_code == 204
    assert client.get(f"/notes/{note['id']}").status_code == 404


def test_private_note_hidden_from_teammates(client):
    team = make_team(client)
    r = make_note(client, team, visibility="private")
    note_id = r.get_json()["id"]

    as_bob = client.get(f"/notes/{note_id}",
                        headers={"X-User-Id": "bob"})
    assert as_bob.status_code == 404  # not 403: no existence leak

    listed = client.get(f"/teams/{team}/notes",
                        headers={"X-User-Id": "bob"}).get_json()
    assert listed == []

    as_alice = client.get(f"/notes/{note_id}",
                          headers={"X-User-Id": "alice"})
    assert as_alice.status_code == 200


def test_search(client):
    team = make_team(client)
    make_note(client, team, title="Deploy plan", content="ship it")
    make_note(client, team, title="Lunch", content="tacos")
    rows = client.get(f"/teams/{team}/notes?q=deploy",
                      headers={"X-User-Id": "alice"}).get_json()
    assert len(rows) == 1
    assert rows[0]["title"] == "Deploy plan"


def test_bad_visibility_rejected(client):
    team = make_team(client)
    r = make_note(client, team, visibility="public")
    assert r.status_code == 400
