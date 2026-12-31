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
