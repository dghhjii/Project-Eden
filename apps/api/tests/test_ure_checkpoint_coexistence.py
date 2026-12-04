"""URE 2.0 U09/U06 checkpoint coexistence.

ADR-URE2-015 acceptance: in one save, a U06 progress checkpoint and a U09
evolution checkpoint must both exist, survive a save/reload cycle, and continue
their own settlement without touching each other.
"""
import json

from app.schemas import WorldState
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
from app.services.ure_evolution_checkpoint import (
    CARRY_KEY, read_carry, store_carry,
)

PROGRESS_KEY = "ure:progress:test"


def progress_document(records):
    """A U06-style array, because the U06 codec requires a JSON root array."""
    return json.dumps(records, sort_keys=True, separators=(",", ":"))


def test_both_checkpoints_coexist_in_one_save():
    state = WorldState(entity_attributes={
        "character:hero": {"stamina": 5, "skill": 50}})
    # U06 writes its own field with an array root.
    state.ure_progress_checkpoints_json = progress_document(
        [{"identity": "project-1", "carry": 0, "witness": 1}])
    # U09 writes its own field with an object root.
    store_carry(state, "character:hero", "stamina", 5, 10, last_minute=1)

    assert state.ure_progress_checkpoints_json is not None
    assert state.ure_evolution_checkpoints_json is not None
    # Neither field may absorb the other's shape.
    assert json.loads(state.ure_progress_checkpoints_json).__class__ is list
    assert json.loads(state.ure_evolution_checkpoints_json).__class__ is dict


def test_both_survive_a_save_and_reload_unchanged():
    state = WorldState(entity_attributes={
        "character:hero": {"stamina": 5, "skill": 50}})
    state.ure_progress_checkpoints_json = progress_document([{"identity": "p1"}])
    store_carry(state, "character:hero", "stamina", 5, 10, last_minute=1)

    reloaded = WorldState.model_validate_json(state.model_dump_json())
    assert reloaded.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert reloaded.ure_progress_checkpoints_json == state.ure_progress_checkpoints_json
    assert read_carry(reloaded, "character:hero", "stamina") == (5, 10)


def test_clearing_the_carry_leaves_the_progress_checkpoint_intact():
    state = WorldState(entity_attributes={"character:hero": {"stamina": 5}})
    state.ure_progress_checkpoints_json = progress_document([{"identity": "p1"}])
    store_carry(state, "character:hero", "stamina", 5, 10)
    from app.services.ure_evolution_checkpoint import clear_carry
    clear_carry(state, "character:hero", "stamina")

    assert state.ure_evolution_checkpoints_json is None
    assert state.ure_progress_checkpoints_json == progress_document([{"identity": "p1"}])


def test_clearing_progress_leaves_the_carry_intact():
    state = WorldState(entity_attributes={"character:hero": {"stamina": 5}})
    store_carry(state, "character:hero", "stamina", 3, 10, last_minute=2)
    kept = state.ure_evolution_checkpoints_json
    state.ure_progress_checkpoints_json = None

    assert state.ure_evolution_checkpoints_json == kept
    assert read_carry(state, "character:hero", "stamina") == (3, 10)


def test_a_v15_snapshot_does_not_promote_an_unknown_u09_field():
    """A pre-v16 save that happens to carry the key must not gain authority."""
    raw = WorldState(entity_attributes={"character:hero": {"stamina": 5}}).model_dump(
        mode="json")
    raw["schema_version"] = 15
    raw["ure_evolution_checkpoints_json"] = json.dumps(
        {CARRY_KEY: {"character:hero|stamina": {"carry": 9, "carry_scale": 10}}})
    from app.services.state_transition import migrate_world_state

    class World:
        id = "w"
        world_bible = None

    state = WorldState.model_validate(raw)
    # The schema gate drops the unknown extension on parse.
    assert state.ure_evolution_checkpoints_json is None
