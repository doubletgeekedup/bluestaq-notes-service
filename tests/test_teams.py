from conftest import add_member, hdr, make_note, make_team, register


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
