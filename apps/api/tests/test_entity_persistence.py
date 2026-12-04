import pytest

from app.database import create_database_backup, get_connection, restore_database_backup
from app.domain.entities import AttributeDefinition, EntityDefinition, EntityRef, EntityState
from app.repositories.sessions import append_turn, create_session, get_session
from app.schemas import StoryTurn, WorldDefinition
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION


def make_extension_world() -> WorldDefinition:
    return WorldDefinition(
        id="extension-persistence-world",
        title="多题材扩展实体测试",
        tagline="持久化测试",
        premise="同一世界中可以同时包含不同题材的对象。",
        setting="测试环境。",
        protagonist_name="主角",
        protagonist_role="探索者",
        opening_narration="故事开始。",
        opening_line="系统已启动。",
        world_bible={
            "locations": [
                {"id": "station", "name": "空间站", "description": "环绕行星运行的空间站。"}
            ],
            "entities": [
                {
                    "ref": {"kind": "device", "id": "fusion-reactor"},
                    "name": "聚变反应堆",
                    "attribute_schema": {
                        "temperature": {
                            "key": "temperature",
                            "label": "温度",
                            "value_type": "number",
                            "default": 20.0,
                            "minimum": 0.0,
                            "maximum": 2_000.0,
                        }
                    },
                    "components": {
                        "power_system": {
                            "type_id": "power_system",
                            "schema_version": 1,
                            "data": {"fuel": "deuterium"},
                        }
                    },
                },
                {
                    "ref": {"kind": "item", "id": "quantum-key"},
                    "name": "量子钥匙",
                    "attribute_schema": {
                        "charges": {
                            "key": "charges",
                            "label": "剩余次数",
                            "value_type": "integer",
                            "default": 3,
                            "minimum": 0,
                            "maximum": 3,
                        }
                    },
                },
                {
                    "ref": {"kind": "building", "id": "campus-library"},
                    "name": "校园图书馆",
                },
            ],
        },
    )


def make_turn(dialogue: str) -> StoryTurn:
    return StoryTurn(
        chapter="测试章节",
        narration="测试叙述。",
        speaker_name="主角",
        speaker_role="探索者",
        dialogue=dialogue,
    )


def test_extension_entities_and_dynamic_states_survive_session_and_backup_restore(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "eden.db"))
    world = make_extension_world()
    created = create_session(world, make_turn("系统已启动。"))
    session_id = created["session_id"]

    loaded = get_session(session_id)
    assert loaded is not None
    assert {item.ref.storage_key for item in loaded["world"].world_bible.entities} == {
        "device:fusion-reactor",
        "item:quantum-key",
        "building:campus-library",
    }
    assert loaded["world_state"].schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION

    updated_state = loaded["world_state"].model_copy(update={
        "turn_index": 1,
        "entity_states": [
            EntityState(
                ref=EntityRef(kind="device", id="fusion-reactor"),
                attributes={"temperature": 875.5},
                location_ref=EntityRef(kind="location", id="station"),
            ),
            EntityState(
                ref=EntityRef(kind="item", id="quantum-key"),
                attributes={"charges": 2},
            ),
        ]
    }, deep=True)
    saved_turn = make_turn("反应堆温度已稳定，量子钥匙剩余两次使用机会。")
    assert append_turn(
        session_id=session_id,
        player_action="检查设备",
        turn=saved_turn,
        history=["检查设备"],
        world_state=updated_state,
        expected_turn_count=0,
    ) == 1

    backup = create_database_backup()
    with get_connection() as connection:
        connection.execute("DELETE FROM game_sessions WHERE id = ?", (session_id,))
    assert get_session(session_id) is None

    assert restore_database_backup(backup) == 1
    restored = get_session(session_id)
    assert restored is not None
    assert restored["world_state"].schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert {
        item.ref.storage_key: item.attributes
        for item in restored["world_state"].entity_states
    } == {
        "device:fusion-reactor": {"temperature": 875.5},
        "item:quantum-key": {"charges": 2},
    }
    assert restored["world"].world_bible.entities[0].components["power_system"].data == {
        "fuel": "deuterium"
    }
    assert restored["turn_count"] == 1
    assert restored["world_state"].turn_index == 1


def test_legacy_world_json_without_extension_field_does_not_create_duplicate_world(
    tmp_path, monkeypatch
) -> None:
    import json

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "legacy-world.db"))
    world = make_extension_world()
    world.world_bible.entities = []
    first = create_session(world, make_turn("第一次进入。"))

    with get_connection() as connection:
        row = connection.execute(
            "SELECT world_json FROM worlds WHERE id = ?",
            (first["world_id"],),
        ).fetchone()
        legacy_world = json.loads(row["world_json"])
        legacy_world["world_bible"].pop("entities", None)
        connection.execute(
            "UPDATE worlds SET world_json = ? WHERE id = ?",
            (json.dumps(legacy_world, ensure_ascii=False), first["world_id"]),
        )

    second = create_session(world, make_turn("再次进入。"))
    assert second["world_id"] == first["world_id"]
    with get_connection() as connection:
        world_count = connection.execute("SELECT COUNT(*) FROM worlds").fetchone()[0]
    assert world_count == 1
