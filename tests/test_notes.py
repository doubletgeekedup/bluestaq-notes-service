from conftest import add_member, hdr, list_notes, make_note, make_team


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
