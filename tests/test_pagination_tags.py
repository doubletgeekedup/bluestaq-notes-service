from conftest import hdr, list_notes, make_note, make_team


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
