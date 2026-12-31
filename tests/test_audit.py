from conftest import add_member, hdr, make_note, make_team, share


def audit(client, team_id, user="alice", query=""):
    r = client.get(f"/teams/{team_id}/audit{query}", headers=hdr(user))
    assert r.status_code == 200
    return r.get_json()


def test_audit_records_the_whole_lifecycle(client):
    team = make_team(client)
    add_member(client, team, "bob")
    note_id = make_note(client, team).get_json()["id"]
    client.put(f"/notes/{note_id}", json={"title": "Edited"},
               headers=hdr("bob"))
    assert share(client, note_id, "carol", hours=2).status_code == 201
    client.delete(f"/notes/{note_id}/shares/carol",
                  headers=hdr("alice"))
    client.delete(f"/notes/{note_id}", headers=hdr("alice"))

    data = audit(client, team)
    actions = [e["action"] for e in data["entries"]]
    # Newest first: the delete is the most recent event.
    assert actions[0] == "note.deleted"
    assert actions == ["note.deleted", "note.share_revoked",
                       "note.shared", "note.updated", "note.created",
                       "team.member_added", "team.created"]

    by_action = {e["action"]: e for e in data["entries"]}
    assert by_action["team.member_added"]["target"] == "bob"
    assert by_action["team.member_added"]["actor"] == "alice"
    assert by_action["note.updated"]["actor"] == "bob"
    assert by_action["note.shared"]["target"] == "carol"
    assert "read-only until" in by_action["note.shared"]["detail"]
    assert by_action["note.created"]["note_id"] == note_id


def test_audit_is_members_only(client):
    team = make_team(client)
    from conftest import register
    register(client, "mallory")
    r = client.get(f"/teams/{team}/audit", headers=hdr("mallory"))
    assert r.status_code == 404


def test_audit_pagination(client):
    team = make_team(client)
    for i in range(3):
        make_note(client, team, title=f"N{i}")
    data = audit(client, team, query="?limit=2")
    assert data["total"] == 4  # team.created + 3 note.created
    assert len(data["entries"]) == 2
    assert data["limit"] == 2
