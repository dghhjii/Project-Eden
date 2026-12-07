
"""Real HTTP/SQLite presentation persistence. No real providers or player saves."""
from app.database import get_connection, create_database_backup, restore_database_backup
from app.repositories.sessions import create_session, get_session
from test_local_npc_behavior import offline, fixture
from test_f6_exit_matrix import NEUTRAL

PROFILE = {"version": 1, "packVersion": "pilot-1", "seed": 12, "body": "female",
           "skin": "skin_1", "hairColor": "black",
           "parts": {name: name + "_1" for name in
                     ("hair_back", "body", "outfit", "face", "eyes", "eyebrows",
                      "nose", "mouth", "hair_front")}}


def test_saved_appearance_first_display_backup_and_isolation(offline):
    world, _ = fixture()
    a = create_session(world, NEUTRAL)["session_id"]
    b = create_session(world, NEUTRAL)["session_id"]
    url = f"/api/sessions/{a}/appearances/mira"
    before = get_session(a)
    empty = offline.get(url).json()
    assert empty["profile"] is None
    body = {"generation": empty["generation"], "profile": PROFILE}
    response = offline.put(url, json=body)
    assert response.status_code == 200, response.text
    assert response.json()["profile"] == PROFILE
    changed = {**PROFILE, "seed": 42}
    assert offline.put(url, json={**body, "profile": changed}).json()["profile"] == PROFILE
    assert offline.get(f"/api/sessions/{b}/appearances/mira").json()["profile"] is None
    assert offline.put(f"/api/sessions/{a}/appearances/unknown", json=body).status_code == 404
    invalid = {**PROFILE, "parts": {**PROFILE["parts"], "face": "../private.png"}}
    assert offline.put(url, json={**body, "profile": invalid}).status_code == 422
    after = get_session(a)
    for key in ("world_state", "history", "turn_count", "runtime_metadata", "current_turn"):
        assert before[key] == after[key]
    backup = create_database_backup()
    assert offline.delete(f"/api/sessions/{a}").status_code == 200
    with get_connection() as db:
        assert db.execute("SELECT count(*) FROM session_appearances WHERE session_id=?", (a,)).fetchone()[0] == 0
    assert restore_database_backup(backup) == 2
    assert offline.get(url).json()["profile"] == PROFILE
    assert offline.put(url, json=body).status_code == 409
    assert get_session(a)["world_state"] == before["world_state"]


def test_v10_upgrade_empty_presentation_table(offline):
    world, _ = fixture()
    sid = create_session(world, NEUTRAL)["session_id"]
    snapshot = get_session(sid)["world_state"]
    with get_connection() as db:
        db.execute("DROP TABLE session_appearances")
        db.execute("PRAGMA user_version = 10")
    url = f"/api/sessions/{sid}/appearances/hero"
    response = offline.get(url)
    assert response.status_code == 200
    assert response.json()["profile"] is None
    with get_connection() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 11
    assert get_session(sid)["world_state"] == snapshot


def test_explicit_player_edit_compare_and_swap_and_restore_fence(offline):
    world, _ = fixture()
    sid = create_session(world, NEUTRAL)["session_id"]
    url = f"/api/sessions/{sid}/appearances/hero"
    empty = offline.get(url).json()
    before = get_session(sid)
    request = {"generation": empty["generation"], "expected_profile": None, "profile": PROFILE}
    first = offline.patch(url, json=request)
    assert first.status_code == 200, first.text
    changed = {**PROFILE, "seed": 42, "parts": {**PROFILE["parts"], "eyes": "eyes_2"}}
    edit = {**request, "expected_profile": PROFILE, "profile": changed}
    assert offline.patch(url, json=edit).json()["profile"] == changed
    assert offline.patch(url, json=request).status_code == 409
    assert offline.patch(url, json=edit).status_code == 409
    assert offline.get(url).json()["profile"] == changed
    npc = f"/api/sessions/{sid}/appearances/mira"
    assert offline.patch(npc, json=request).status_code == 403
    assert offline.get(npc).json()["profile"] is None
    invalid = {**changed, "parts": {**changed["parts"], "face": "../invalid"}}
    assert offline.patch(url, json={**edit, "profile": invalid}).status_code == 422
    # Ordinary initialization cannot replace a player-selected profile.
    assert offline.put(url, json={"generation": empty["generation"], "profile": PROFILE}).json()["profile"] == changed
    backup = create_database_backup()
    assert restore_database_backup(backup) == 1
    assert offline.patch(url, json={**edit, "expected_profile": changed}).status_code == 409
    assert offline.get(url).json()["profile"] == changed
    after = get_session(sid)
    for key in ("world_state", "history", "turn_count", "runtime_metadata", "current_turn"):
        assert before[key] == after[key]


def test_player_appearance_patch_cors_preflight(offline):
    response = offline.options("/api/sessions/test/appearances/hero", headers={
        "Origin": "http://127.0.0.1:5173",
        "Access-Control-Request-Method": "PATCH",
        "Access-Control-Request-Headers": "content-type",
    })
    assert response.status_code == 200
    assert "PATCH" in response.headers["access-control-allow-methods"]
