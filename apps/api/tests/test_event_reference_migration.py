"""F3-B additive event storage and legacy migration boundaries."""
import json

import pytest

from app.domain.entities import EntityRef
from app.schemas import (
    CharacterProfile, EVENT_REFERENCE_FIELDS, StateDelta, StoryTurn, WorldBible,
    WorldDefinition, WorldEventRecord, WorldLocation, WorldState,
)
from app.services.state_engine import apply_state_delta, migrate_world_state
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
from app.database import CURRENT_SCHEMA_VERSION


def make_world():
    return WorldDefinition(
        id="event-migration", title="Event migration", tagline="Test",
        premise="A story", setting="Any genre", protagonist_name="Hero",
        protagonist_role="Player", opening_narration="Start", opening_line="Hello",
        world_bible=WorldBible(
            characters=[CharacterProfile(id="hero", name="Hero")],
            locations=[WorldLocation(id="harbor", name="Harbor", description="A port")],
        ),
    )


def legacy_event():
    return {
        "id": "old-event", "turn_index": 3, "summary": "An observation",
        "location_id": "harbor", "participant_character_ids": ["hero", "hero", "bad id"],
        "known_by_character_ids": ["hero", "witness"], "caused_by_event_ids": ["opening-scene"],
        "world_time": "第 1 天 08:00", "importance": 3,
    }


@pytest.mark.parametrize("version", [1, 11, 12])
def test_legacy_event_projection_is_lossless_and_idempotent(version):
    world = make_world()
    raw = {
        "schema_version": version, "turn_index": 3, "events": [legacy_event()],
        "flags": {"clue": "preserved"}, "budget_spent_usd": 0.2,
    }
    # Unknown keys of an old schema must not acquire authority.
    raw["events"][0]["actor_ref"] = {"kind": "character", "id": "impostor"}
    raw["events"][0]["known_by_refs"] = [{"kind": "character", "id": "outsider"}]
    raw["events"][0]["target_refs"] = "ignored old unknown field"
    original = json.dumps(raw)
    migrated, changed = migrate_world_state(world, raw)
    assert changed and migrated.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert json.dumps(raw) == original
    record = migrated.events[0]
    assert record.participant_character_ids == ["hero", "hero", "bad id"]
    assert record.known_by_character_ids == ["hero", "witness"]
    assert record.caused_by_event_ids == ["opening-scene"]
    assert record.participant_refs == [EntityRef(kind="character", id="hero")]
    assert record.known_by_refs == [
        EntityRef(kind="character", id="hero"),
        EntityRef(kind="character", id="witness"),
    ]
    assert record.location_ref == EntityRef(kind="location", id="harbor")
    assert record.actor_ref is None and record.target_refs == []
    assert record.source_action_id is None
    assert migrated.flags == raw["flags"] and migrated.budget_spent_usd == 0.2
    roundtrip, changed_again = migrate_world_state(world, migrated.model_dump(mode="json"))
    assert not changed_again
    assert roundtrip.model_dump(mode="json") == migrated.model_dump(mode="json")


def test_v13_typed_metadata_roundtrip_does_not_expand_legacy_knowledge():
    record = WorldEventRecord(
        **legacy_event(),
        actor_ref=EntityRef(kind="device", id="scanner"),
        target_refs=[EntityRef(kind="item", id="sample")],
        participant_refs=[EntityRef(kind="device", id="scanner")],
        known_by_refs=[
            EntityRef(kind="character", id="outsider"),
            EntityRef(kind="device", id="scanner"),
        ],
        source_action_id="scan-action",
    )
    state = WorldState(turn_index=3, events=[record])
    migrated, changed = migrate_world_state(make_world(), state.model_dump(mode="json"))
    assert not changed
    assert migrated.events[0] == record
    assert migrated.events[0].actor_ref.kind == "device"
    assert "outsider" not in migrated.events[0].known_by_character_ids
    assert all(ref.id != "outsider" for ref in migrated.events[0].known_by_refs)
    assert EntityRef(kind="device", id="scanner") in migrated.events[0].participant_refs


def test_v13_migration_refreshes_stale_character_projection_without_mutating_input():
    state = WorldState(turn_index=3, events=[WorldEventRecord(**legacy_event())])
    state.events[0].known_by_character_ids = ["hero"]
    before = state.model_dump(mode="json")
    migrated, changed = migrate_world_state(make_world(), state)
    assert changed
    assert migrated.events[0].known_by_refs == [EntityRef(kind="character", id="hero")]
    assert state.model_dump(mode="json") == before


def test_v13_new_event_projection_preserves_old_causal_evidence_and_rejects_future():
    world = make_world()
    raw = {
        "schema_version": 12, "turn_index": 3, "current_location_id": "harbor",
        "events": [
            {**legacy_event(), "id": "past", "caused_by_event_ids": []},
            {**legacy_event(), "id": "future", "turn_index": 4, "caused_by_event_ids": []},
        ],
    }
    initial, _ = migrate_world_state(world, raw)
    delta = StateDelta(time_advance_minutes=0, events=[
        {"id": "new", "summary": "A clue", "location_id": "harbor",
         "participant_character_ids": ["hero"], "known_by_character_ids": ["hero"],
         "caused_by_event_ids": ["past", "future"],
         "known_by_refs": [{"kind": "character", "id": "outsider"}]},
        {"id": "follow", "summary": "Follow-up", "participant_character_ids": ["hero"],
         "known_by_character_ids": ["hero"], "caused_by_event_ids": ["new"]},
    ])
    result, warnings = apply_state_delta(world, initial, delta, 4)
    assert result.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    events = {event.id: event for event in result.events}
    assert events["turn-4-new"].caused_by_event_ids == ["past"]
    assert events["turn-4-follow"].caused_by_event_ids == ["turn-4-new"]
    assert events["turn-4-new"].known_by_refs == [EntityRef(kind="character", id="hero")]
    assert any("未来" in warning for warning in warnings)


def test_v12_save_migration_survives_sqlite_backup_restore(tmp_path, monkeypatch):
    from app.database import get_connection, create_database_backup, restore_database_backup
    from app.repositories.sessions import create_session, get_session

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "v12-events.db"))
    created = create_session(make_world(), StoryTurn(
        chapter="Start", narration="Opening", speaker_name="Hero",
        speaker_role="Player", dialogue="Hello",
    ))
    session_id = created["session_id"]
    raw = {"schema_version": 12, "turn_index": 3, "events": [legacy_event()]}
    with get_connection() as connection:
        connection.execute(
            "UPDATE game_sessions SET world_state_json = ?, runtime_metadata_json = NULL WHERE id = ?",
            (json.dumps(raw), session_id),
        )
    backup = create_database_backup()
    loaded = get_session(session_id)
    assert loaded["world_state"].schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert loaded["world_state"].events[0].participant_refs == [EntityRef(kind="character", id="hero")]
    with get_connection() as connection:
        stored = json.loads(connection.execute(
            "SELECT world_state_json FROM game_sessions WHERE id = ?", (session_id,),
        ).fetchone()["world_state_json"])
        assert stored["schema_version"] == CURRENT_WORLD_STATE_SCHEMA_VERSION
        assert stored["events"][0]["participant_refs"] == [{"kind": "character", "id": "hero"}]
        assert connection.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
    assert restore_database_backup(backup) == 1
    restored = get_session(session_id)
    assert restored["world_state"].model_dump(mode="json") == loaded["world_state"].model_dump(mode="json")

def test_v13_stale_wire_projection_marks_snapshot_for_repair():
    world = make_world()
    record = WorldEventRecord(**legacy_event())
    raw = WorldState(turn_index=3, events=[record]).model_dump(mode="json")
    raw["events"][0]["known_by_refs"] = [{"kind": "character", "id": "outsider"}]
    before = json.dumps(raw)
    repaired, changed = migrate_world_state(world, raw)
    assert changed
    assert json.dumps(raw) == before
    assert repaired.events[0].known_by_refs == [
        EntityRef(kind="character", id="hero"),
        EntityRef(kind="character", id="witness"),
    ]
    replay, changed_again = migrate_world_state(world, repaired.model_dump(mode="json"))
    assert not changed_again
    assert replay == repaired


def test_future_world_state_version_cannot_be_downgraded():
    with pytest.raises(ValueError, match="newer Eden version"):
        migrate_world_state(make_world(), {"schema_version": CURRENT_WORLD_STATE_SCHEMA_VERSION + 1, "events": []})


def test_v13_same_named_story_threads_extension_is_ignored_for_dict_and_model():
    world = make_world()
    raw = {
        "schema_version": 13,
        "turn_index": 3,
        "events": [],
        # This key was not part of the v13 contract. Even malformed legacy
        # extension data must not become authoritative v14 thread history.
        "story_threads": [{"legacy_extension": "not a v14 thread"}],
    }
    # Typed API input is parsed before the coordinator migrates it.
    parsed = WorldState.model_validate(raw)
    assert parsed.schema_version == 13 and parsed.story_threads == []
    assert raw["story_threads"] == [{"legacy_extension": "not a v14 thread"}]
    migrated, changed = migrate_world_state(world, raw)
    assert changed
    assert migrated.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert migrated.story_threads == []

    legacy_model = WorldState.model_validate({
        "schema_version": 13,
        "turn_index": 3,
        "story_threads": [{
            "id": "legacy-thread",
            "goal_keys": [{"character_id": "hero", "goal_id": "g1"}],
            "state": "developing",
            "created_turn": 0,
            "updated_turn": 0,
        }],
    })
    migrated_model, model_changed = migrate_world_state(world, legacy_model)
    assert model_changed
    assert migrated_model.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert migrated_model.story_threads == []
