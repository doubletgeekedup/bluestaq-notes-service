from conftest import hdr, make_team, register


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
    from conftest import make_note
    team = make_team(client)
    note_id = make_note(client, team).get_json()["id"]
    r = client.post(f"/notes/{note_id}/shares",
                    json={"user_id": "never-registered", "hours": 1},
                    headers=hdr("alice"))
    assert r.status_code == 404
