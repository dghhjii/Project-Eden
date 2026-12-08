"""V2 real HTTP + session-owned SQLite; catalogue is a synthetic test fixture."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json

from app.database import create_database_backup, restore_database_backup
from app.repositories import full_portraits
from app.repositories.sessions import create_session, get_session
from test_local_npc_behavior import offline, fixture
from test_f6_exit_matrix import NEUTRAL


def install_catalogue(tmp_path, monkeypatch):
    manifest = tmp_path / "manifest.json"
    entries = [
        {"id": key, "sex": "female", "age": age,
         "src": f"/assets/eden-pack/full-portraits/female/{key}.png",
         "width": 512, "height": 768, "sha256": hashlib.sha256(key.encode()).hexdigest()}
        for key, age in [("fixture_a", "young"), ("fixture_b", "young"), ("fixture_c", "old")]
    ]
    data = {"version": 2, "packVersion": "test-only", "portraits": entries}
    manifest.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(full_portraits, "MANIFEST", manifest)
    return manifest, data


def world_fixture():
    world, _ = fixture()
    npc = world.world_bible.characters[1]
    npc.appearance = "性别：女；年龄：25岁"
    other = npc.model_copy(update={"id": "fixture_other", "name": "测试角色乙"})
    world.world_bible.characters.append(other)
    return world


def assign(client, session, character):
    url = f"/api/sessions/{session}/appearances/{character}"
    generation = client.get(url).json()["generation"]
    response = client.put(url + "/full", json={"generation": generation})
    assert response.status_code == 200, response.text
    return response.json()["profile"]


def test_assignment_is_balanced_fixed_and_restorable(offline, tmp_path, monkeypatch):
    manifest, data = install_catalogue(tmp_path, monkeypatch)
    world = world_fixture()
    session = create_session(world, NEUTRAL)["session_id"]
    original = get_session(session)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, same = list(pool.map(lambda _: assign(offline, session, "mira"), range(2)))
    assert first == same and first["version"] == 2
    second = assign(offline, session, "fixture_other")
    assert {first["portraitId"], second["portraitId"]} == {"fixture_a", "fixture_b"}
    # Existing binding is independent of current catalogue and ordering.
    data["portraits"] = []
    manifest.write_text(json.dumps(data), encoding="utf-8")
    assert assign(offline, session, "mira") == first
    assert get_session(session)["world_state"] == original["world_state"]
    backup = create_database_backup()
    assert restore_database_backup(backup) == 1
    assert assign(offline, session, "mira") == first
    assert assign(offline, session, "fixture_other") == second


def test_unknown_identity_and_bad_catalogue(offline, tmp_path, monkeypatch):
    manifest, data = install_catalogue(tmp_path, monkeypatch)
    world = world_fixture()
    world.world_bible.characters[1].appearance = "未知"
    session = create_session(world, NEUTRAL)["session_id"]
    assert assign(offline, session, "mira") is None
    url = f"/api/sessions/{session}/appearances/mira"
    generation = offline.get(url).json()["generation"]
    assert offline.put(url, json={"generation": generation, "profile": {"version": 1}}).status_code == 405
    assert assign(offline, session, "mira") is None
    data["portraits"][0]["src"] = "/../private.png"
    manifest.write_text(json.dumps(data), encoding="utf-8")
    assert assign(offline, session, "fixture_other") is None
    assert offline.put(url + "/full", json={"generation": generation, "portraitId": "evil"}).status_code == 422
    assert offline.put(f"/api/sessions/{session}/appearances/unknown/full", json={"generation": generation}).status_code == 404


def test_catalogue_rejects_duplicate_hash_and_empty_manifest(tmp_path, monkeypatch):
    manifest, data = install_catalogue(tmp_path, monkeypatch)
    data["portraits"][1]["sha256"] = data["portraits"][0]["sha256"]
    manifest.write_text(json.dumps(data), encoding="utf-8")
    assert full_portraits.load_catalogue() is None

    data["portraits"] = []
    manifest.write_text(json.dumps(data), encoding="utf-8")
    assert full_portraits.load_catalogue() is None


def test_known_sex_without_age_does_not_guess_an_age_group(offline, tmp_path, monkeypatch):
    install_catalogue(tmp_path, monkeypatch)
    world = world_fixture()
    world.world_bible.characters[1].appearance = "性别：女"
    session = create_session(world, NEUTRAL)["session_id"]
    assert assign(offline, session, "mira") is None

def test_npc_portraits_survive_scene_departure_return_and_remain_session_scoped(
    offline, tmp_path, monkeypatch
):
    from app.repositories.sessions import append_turn
    from app.schemas import SceneCharacterPlan, ScenePlan, StoryTurn

    install_catalogue(tmp_path, monkeypatch)
    world = world_fixture()
    opening = StoryTurn(
        chapter="序章", narration="开始", speaker_name=world.protagonist_name,
        speaker_role="玩家", dialogue="开始游戏"
    )
    session = create_session(world, opening)["session_id"]
    first = assign(offline, session, "mira")
    second = assign(offline, session, "fixture_other")
    assert first["portraitId"] != second["portraitId"]

    other_session = create_session(world, opening)["session_id"]
    assert offline.get(
        f"/api/sessions/{other_session}/appearances/mira"
    ).json()["profile"] is None

    def change_scene(character_id, chapter, action):
        saved = get_session(session)
        next_state = saved["world_state"].model_copy(deep=True)
        next_state.turn_index = saved["turn_count"] + 1
        next_turn = StoryTurn(
            chapter=chapter, narration=chapter, speaker_name=world.protagonist_name,
            speaker_role="玩家", dialogue=action,
            scene=ScenePlan(characters=[
                SceneCharacterPlan(character_id=character_id, slot="center")
            ])
        )
        return append_turn(
            session, action, next_turn, saved["history"] + [action],
            next_state, saved["turn_count"]
        )

    assert change_scene("fixture_other", "第二场景", "前往另一地点") == 1
    second_scene = get_session(session)
    assert [p.character_id for p in second_scene["current_turn"].scene.characters] == ["fixture_other"]
    assert assign(offline, session, "mira") == first
    assert assign(offline, session, "fixture_other") == second

    assert change_scene("mira", "第三场景", "返回原地点") == 2
    third_scene = get_session(session)
    assert [p.character_id for p in third_scene["current_turn"].scene.characters] == ["mira"]
    assert assign(offline, session, "mira") == first
    assert assign(offline, session, "fixture_other") == second


def test_conflicting_ages_do_not_assign_adult_portraits(offline, tmp_path, monkeypatch):
    install_catalogue(tmp_path, monkeypatch)
    for description in (
        "性别：女；年龄：12岁；年龄：25岁；年龄段：青年；",
        "性别：女；年龄：25岁；年龄：52岁；年龄段：青年；",
    ):
        world = world_fixture()
        world.world_bible.characters[1].appearance = description
        session = create_session(world, NEUTRAL)["session_id"]
        assert assign(offline, session, "mira") is None
