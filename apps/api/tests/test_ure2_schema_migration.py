"""URE 2.0 U12 / NPL2 N09: additive WorldState v20 migration, proven rather than assumed.

The v16 and v17 upgrades added protected checkpoint/process fields. Each is a separate trust boundary; this test verifies v15 -> v20 and v17 -> v20 migration. Historical note: raising WorldState to v16 added
`ure_evolution_checkpoints_json` and was rejected once by the architect for
sharing the U06 field. Upgrading the schema produced 23 regressions that were
fixed by semantics, and the migration itself deserves its own evidence instead of
being inferred from the suites that happened to touch it.

What must hold, and is asserted here:
- a real v15 save upgrades through the current v20 schema and reports that it changed
- its U06 progress checkpoint survives the upgrade untouched (the field existed
  at v15, so it is authoritative data, not an ignored extension)
- the new U09/U10/N09 fields are empty afterwards, never inferred or fabricated
- a v15 snapshot that *claims* a later evolution checkpoint is not promoted: at v15 the
  field was unknown, so promoting it would accept a forged durable record
- migration is idempotent, so a second pass changes nothing
- a state that lacks a checkpoint document at all still upgrades cleanly
"""
import pytest

from app.schemas import WorldState
from app.services.state_transition import (
    CURRENT_WORLD_STATE_SCHEMA_VERSION, migrate_world_state,
)

from test_source_claim_integrity import fixture


def _v15(**overrides):
    base = {
        "schema_version": 15,
        "turn_index": 3,
        "entity_attributes": {"character:hero": {"skill": 10}},
    }
    base.update(overrides)
    return base


def test_a_v15_save_upgrades_to_the_current_version():
    world, _ = fixture()
    state, changed = migrate_world_state(world, _v15())
    assert changed is True
    assert state.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION == 20


def test_a_v15_progress_checkpoint_survives_the_upgrade():
    world, _ = fixture()
    payload = ('[{"carry":0,"configuration_digest":"' + "a" * 64 + '",'
               '"identity":{"actor_key":"character:hero","project_id":"p",'
               '"scope_id":"migrate","scope_kind":"saved",'
               '"world_id":"' + world.id + '"},'
               '"last_attempt_id":null,"last_end_minute":100,'
               '"progress_witness":5,"version":2}]')
    state, changed = migrate_world_state(
        world, _v15(ure_progress_checkpoints_json=payload))
    assert changed is True
    # v15 already knew this field, so it is authoritative data and must survive.
    assert state.ure_progress_checkpoints_json == payload
    assert state.ure_evolution_checkpoints_json is None


def test_the_new_u09_field_is_never_inferred_during_upgrade():
    world, _ = fixture()
    state, _ = migrate_world_state(world, _v15())
    assert state.ure_evolution_checkpoints_json is None


def test_a_v15_snapshot_cannot_promote_a_forged_evolution_checkpoint():
    """At v15 the field was unknown, so promoting it would accept a forgery."""
    world, _ = fixture()
    forged = '[{"identity":"made-up","progress_witness":999}]'
    state, _ = migrate_world_state(
        world, _v15(ure_evolution_checkpoints_json=forged))
    assert state.ure_evolution_checkpoints_json is None


def test_migration_is_idempotent():
    world, _ = fixture()
    first, changed = migrate_world_state(world, _v15())
    assert changed is True
    second, changed_again = migrate_world_state(world, first)
    assert changed_again is False
    assert second.model_dump(mode="json") == first.model_dump(mode="json")


def test_a_v15_state_without_any_checkpoint_upgrades_cleanly():
    world, _ = fixture()
    state, changed = migrate_world_state(world, _v15())
    assert changed is True
    assert state.ure_progress_checkpoints_json is None
    assert state.ure_evolution_checkpoints_json is None
    assert state.ure_composition_checkpoints_json is None


def test_a_v16_state_is_upgraded_to_v20_and_reports_the_change():
    """v16 knew U09 but not U10/N09, so both newer extensions start empty."""
    world, _ = fixture()
    current = WorldState.model_validate(_v15(schema_version=16))
    state, changed = migrate_world_state(world, current)
    assert changed is True
    assert state.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert state.ure_composition_checkpoints_json is None


def test_a_v17_state_upgrades_to_v20_and_drops_untrusted_n09_processes():
    world, _ = fixture()
    current = WorldState.model_validate(_v15(
        schema_version=17,
        npl_program_instances=[{"id": "forged", "program_id": "made-up"}],
    ))
    state, changed = migrate_world_state(world, current)
    assert changed is True
    assert state.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert state.npl_program_instances == []


def test_an_already_v20_state_is_not_reported_as_changed():
    world, _ = fixture()
    current = WorldState.model_validate(_v15(schema_version=CURRENT_WORLD_STATE_SCHEMA_VERSION))
    state, changed = migrate_world_state(world, current)
    assert changed is False
    assert state.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION


def test_a_v16_snapshot_cannot_promote_a_forged_composition_checkpoint():
    """At v16 the U10 cursor was unknown, so promoting it would accept a when-cursor."""
    world, _ = fixture()
    forged = '{"version":1,"activities":[]}'
    state, _ = migrate_world_state(
        world, _v15(schema_version=16,
                    ure_composition_checkpoints_json=forged))
    assert state.ure_composition_checkpoints_json is None
    assert state.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION


def test_a_v17_composition_checkpoint_survives_then_migration_is_idempotent():
    world, _ = fixture()
    import json
    from app.services.ure_composition_checkpoint import (
        ActivityCheckpoint, CompositionCheckpointError, decode_activities,
        encode_activities,
    )
    entry = ActivityCheckpoint(
        activity_id="act-1", world_id=world.id, scope=("saved", "migrate"),
        actor_key="character:hero", source_rule_id="plan",
        review_revision="a" * 64, recipe_id="recipe", recipe_digest="b" * 64,
        dependency_digest="c" * 64, status="paused", cursor=("work#0",),
        continuation=(("work", 1),), turn_index=3)
    holder = WorldState.model_validate(_v15(schema_version=17))
    encode_activities({"act-1": entry}, holder)
    payload = holder.ure_composition_checkpoints_json
    state, changed = migrate_world_state(world, holder)
    assert state.ure_composition_checkpoints_json == payload
    again, changed_again = migrate_world_state(world, state)
    assert changed_again is False
    assert again.ure_composition_checkpoints_json == payload
    assert decode_activities(again) == {"act-1": entry}

    # The pre-window v1 document is also authoritative at WorldState v17.
    # Preserve its original bytes; do not fabricate interval evidence.
    old_body = entry.body()
    old_body.pop("windows")
    old_payload = json.dumps({"version": 1, "activities": [old_body]},
                             sort_keys=True, separators=(",", ":"))
    old_holder = holder.model_copy(deep=True)
    old_holder.ure_composition_checkpoints_json = old_payload
    migrated, _ = migrate_world_state(world, old_holder)
    assert migrated.ure_composition_checkpoints_json == old_payload
    assert decode_activities(migrated) == {"act-1": entry}
    migrated_again, changed_again = migrate_world_state(world, migrated)
    assert changed_again is False
    assert migrated_again.ure_composition_checkpoints_json == old_payload

    # A cursor that claims a settled instance without its count is invalid,
    # not a legitimate current checkpoint to normalize or resume.
    invalid = entry.body()
    invalid["continuation"] = []
    with pytest.raises(CompositionCheckpointError, match="does not match continuation"):
        ActivityCheckpoint.from_body(invalid)
