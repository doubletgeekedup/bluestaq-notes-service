from conftest import add_member, hdr, make_note, make_team, share


def versions(client, note_id, user="alice"):
    r = client.get(f"/notes/{note_id}/versions", headers=hdr(user))
    assert r.status_code == 200
    return r.get_json()


def test_create_records_version_1(client):
    team = make_team(client)
    note_id = make_note(client, team, title="Draft",
                        content="v1 body", tags=["a"]).get_json()["id"]
    data = versions(client, note_id)
    assert data["total"] == 1
    v1 = data["versions"][0]
    assert v1["version"] == 1
    assert v1["title"] == "Draft" and v1["content"] == "v1 body"
    assert v1["tags"] == ["a"] and v1["edited_by"] == "alice"


def test_edit_appends_and_old_versions_survive(client):
    team = make_team(client)
    add_member(client, team, "bob")
    note_id = make_note(client, team, title="Draft",
                        content="v1 body", tags=["a"]).get_json()["id"]
    client.put(f"/notes/{note_id}",
               json={"content": "v2 body", "tags": ["b"]},
               headers=hdr("bob"))  # collaborative edit, by Bob

    data = versions(client, note_id)
    assert data["total"] == 2
    v1, v2 = data["versions"]
    assert v1["content"] == "v1 body" and v1["tags"] == ["a"]
    assert v2["content"] == "v2 body" and v2["tags"] == ["b"]
    assert v2["edited_by"] == "bob"

    r = client.get(f"/notes/{note_id}/versions/1", headers=hdr("bob"))
    assert r.status_code == 200
    assert r.get_json()["content"] == "v1 body"
    r = client.get(f"/notes/{note_id}/versions/99",
                   headers=hdr("alice"))
    assert r.status_code == 404


def test_history_access_rules(client):
    team = make_team(client)
    note_id = make_note(client, team,
                        visibility="private").get_json()["id"]
    # A share holder can read the note but not its history.
    assert share(client, note_id, "carol", hours=24).status_code == 201
    r = client.get(f"/notes/{note_id}/versions", headers=hdr("carol"))
    assert r.status_code == 403
    # A registered non-member cannot even learn the note exists.
    from conftest import register
    register(client, "dave")
    r = client.get(f"/notes/{note_id}/versions", headers=hdr("dave"))
    assert r.status_code == 404
