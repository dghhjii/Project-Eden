"""V2 player selection/upload and new-save lifecycle; no legacy player fixture."""
import base64
import io
from PIL import Image

from app.database import CURRENT_SCHEMA_VERSION, get_connection, create_database_backup, restore_database_backup
from app.repositories.sessions import create_session, get_session
from test_local_npc_behavior import offline, fixture
from test_f6_exit_matrix import NEUTRAL
from test_f11_full_portraits import install_catalogue


def test_player_select_cas_ownership_and_restore(offline, tmp_path, monkeypatch):
    install_catalogue(tmp_path, monkeypatch)
    world, _ = fixture()
    session = create_session(world, NEUTRAL)["session_id"]
    other = create_session(world, NEUTRAL)["session_id"]
    url = f"/api/sessions/{session}/appearances/hero"
    before = get_session(session)
    generation = offline.get(url).json()["generation"]
    first = {"generation": generation, "expected_profile": None, "portrait_id": "fixture_a"}
    response = offline.patch(url, json=first)
    assert response.status_code == 200, response.text
    selected = response.json()["profile"]
    assert selected["portraitId"] == "fixture_a"
    assert offline.patch(url, json=first).status_code == 409
    assert offline.patch(f"/api/sessions/{session}/appearances/mira", json=first).status_code == 403
    assert offline.patch(url, json={**first, "expected_profile": selected, "portrait_id": "missing"}).status_code == 409
    assert offline.get(f"/api/sessions/{other}/appearances/hero").json()["profile"] is None
    assert offline.put(url + "/full", json={"generation": generation}).json()["profile"] == selected
    assert get_session(session)["world_state"] == before["world_state"]
    backup = create_database_backup()
    assert restore_database_backup(backup) == 2
    assert offline.get(url).json()["profile"] == selected
    assert offline.patch(url, json={**first, "expected_profile": selected}).status_code == 409


def test_upload_actual_pixels_private_image_and_backup(offline):
    world, _ = fixture()
    session = create_session(world, NEUTRAL)["session_id"]
    other = create_session(world, NEUTRAL)["session_id"]
    url = f"/api/sessions/{session}/appearances/hero"
    generation = offline.get(url).json()["generation"]
    buffer = io.BytesIO()
    Image.new("RGB", (30, 60), (22, 55, 180)).save(buffer, "JPEG")
    request = {"generation": generation, "expected_profile": None, "sex": "male",
               "image_base64": base64.b64encode(buffer.getvalue()).decode("ascii")}
    response = offline.patch(url, json={**request, "image_base64": "PHN2Zz4="})
    assert response.status_code == 409
    assert offline.get(url).json()["profile"] is None
    result = offline.patch(url, json=request)
    assert result.status_code == 200, result.text
    profile = result.json()["profile"]
    assert profile["source"] == "player-upload" and "png" not in profile
    image_url = url + "/image/" + profile["portraitId"]
    image_response = offline.get(image_url)
    assert image_response.status_code == 200
    assert image_response.headers["cache-control"] == "no-store"
    with Image.open(io.BytesIO(image_response.content)) as image:
        assert image.size == (512, 768) and image.mode == "RGBA"
        assert image.getpixel((0,0))[3] == 0
    assert offline.get(image_url.replace(session, other)).status_code == 404
    assert offline.get(image_url.replace("/hero/", "/mira/")).status_code == 404
    backup = create_database_backup()
    assert restore_database_backup(backup) == 2
    assert offline.get(image_url).content == image_response.content
    assert offline.delete(f"/api/sessions/{session}").status_code == 200
    assert offline.get(image_url).status_code == 404


def test_v11_schema_upgrade_preserves_other_data(offline):
    world, _ = fixture()
    sid = create_session(world, NEUTRAL)["session_id"]
    before = get_session(sid)["world_state"]
    with get_connection() as db:
        db.execute("DROP TABLE session_appearances")
        db.execute("PRAGMA user_version=10")
    assert offline.get(f"/api/sessions/{sid}/appearances/hero").json()["profile"] is None
    assert get_session(sid)["world_state"] == before
    with get_connection() as db:
        db.execute("PRAGMA user_version=10")
    assert offline.get(f"/api/sessions/{sid}/appearances/hero").status_code == 200
    with get_connection() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION


def test_player_appearance_patch_cors_preflight(offline):
    response = offline.options("/api/sessions/test/appearances/hero", headers={
        "Origin":"http://127.0.0.1:5173",
        "Access-Control-Request-Method":"PATCH",
        "Access-Control-Request-Headers":"content-type"})
    assert response.status_code == 200
    assert "PATCH" in response.headers["access-control-allow-methods"]
