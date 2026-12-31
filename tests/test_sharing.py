from conftest import add_member, hdr, make_note, make_team, register, share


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
