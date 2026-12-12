"""NPL2 N15-14: persisted v18/v19 saves cross the v20 migration boundary.

Exercise a real reviewed Saved Turn that creates an F7-linked NPL process, then
downgrade only the serialized schema marker to the historical version and reload
through the session repository. v18 must not promote an unknown N11 relation
extension; v19 must preserve its accepted relation. Neither version may promote
the v20 Director cooldown extension. The migration must be persisted and
idempotent. Synthetic world, fake model port and disposable SQLite only.
"""
import json

import pytest

from app.compat.legacy_runtime import project_runtime_metadata_to_legacy_state
from app.database import get_connection
from app.repositories.sessions import get_session
from app.schemas import NplEventRelationRecord, WorldEventRecord, WorldState
from app.services.state_transition import migrate_world_state
from app.services.turn_state_commitment import build_state_commitment

from test_director_opportunities import configure_api
from test_f6_exit_matrix import ok
from test_local_npc_behavior import offline
from test_npl2_n08_composition import _review_and_seed
from test_npl2_n09_lifecycle import _actor_payload, _seeded_waiting_case


def _accepted_relation(state: WorldState, thread_id: str):
    thread = next(row for row in state.story_threads if row.id == thread_id)
    goal = thread.goal_keys[0]
    source_id = "n15-14-migration-cause"
    target_id = "n15-14-migration-effect"
    source = WorldEventRecord(
        id=source_id,
        turn_index=state.turn_index,
        summary="旧存档中的已接受原因事件",
        participant_character_ids=[goal.character_id],
        known_by_character_ids=[goal.character_id],
        event_type="story_event",
        world_time=state.world_time,
        day_index=state.day_index,
        minute_of_day=1,
    )
    target = WorldEventRecord(
        id=target_id,
        turn_index=state.turn_index,
        summary="旧存档中的已接受目标事件",
        participant_character_ids=[goal.character_id],
        known_by_character_ids=[goal.character_id],
        event_type="story_event",
        world_time=state.world_time,
        day_index=state.day_index,
        minute_of_day=2,
        caused_by_event_ids=[source_id],
    )
    relation = NplEventRelationRecord(
        id="n15-14-accepted-relation",
        thread_id=thread_id,
        goal=goal,
        kind="reinforce",
        source_event_id=source_id,
        target_event_id=target_id,
        progress_before=20,
        progress_after=21,
        status_before="active",
        status_after="active",
        created_turn=state.turn_index,
    )
    state.events.extend((source, target))
    state.npl_event_relations.append(relation)
    # Validate the synthetic accepted evidence before writing the historical wire form.
    validated = WorldState.model_validate(state.model_dump(mode="json"))
    return validated, relation


@pytest.mark.parametrize(
    ("source_version", "relation_is_authoritative"),
    ((18, False), (19, True)),
)
def test_legacy_saved_npl_snapshot_migrates_on_load_and_is_idempotent(
    offline, monkeypatch, source_version, relation_is_authoritative,
):
    world, initial, _, _, thread_id, _ = _seeded_waiting_case()
    session_id, world, initial = _review_and_seed(
        offline, monkeypatch, world, initial,
    )
    configure_api(monkeypatch, _actor_payload())
    ok(offline.post(
        f"/api/sessions/{session_id}/turns",
        json={"player_action": "我想与在场同伴谈谈近况", "request_id": f"n15-14-v{source_version}-saved-turn"},
    ))
    baseline = get_session(session_id)
    assert baseline is not None
    assert baseline["turn_count"] >= 1
    state = baseline["world_state"]
    process_before = tuple(
        row.model_dump(mode="json") for row in state.npl_program_instances
    )
    assert any(row.thread_id == thread_id for row in state.npl_program_instances)

    state, relation = _accepted_relation(state, thread_id)
    relations_before = list(state.npl_event_relations)
    historical = state.model_dump(mode="json")
    historical["schema_version"] = source_version
    # These keys did not exist at v20's predecessor boundary and are untrusted.
    historical["director_last_intervention_minute"] = 987654
    historical["director_last_intervention_turn"] = 876543
    historical["director_cooldown_until_minute"] = 765432

    # The live repository verifies the final accepted-state commitment after
    # migration. Reconstruct the exact canonical v20 projection first, then
    # reseal this synthetic historical fixture; never bypass the integrity guard.
    canonical, changed = migrate_world_state(world, historical)
    assert changed
    canonical = project_runtime_metadata_to_legacy_state(
        canonical, baseline["runtime_metadata"],
    )
    commitment = build_state_commitment(
        world.id, session_id, baseline["turn_count"], canonical,
    )

    # Update the legacy wire snapshot and its corresponding final commitment
    # atomically. Earlier turn commitments and all other audit evidence remain intact.
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        state_update = connection.execute(
            "UPDATE game_sessions SET world_state_json = ? WHERE id = ?",
            (json.dumps(historical, ensure_ascii=False, separators=(",", ":")), session_id),
        )
        commitment_update = connection.execute(
            "UPDATE session_turns SET accepted_state_commitment = ? "
            "WHERE session_id = ? AND turn_index = ?",
            (commitment, session_id, baseline["turn_count"]),
        )
        assert state_update.rowcount == 1
        assert commitment_update.rowcount == 1

    loaded = get_session(session_id)
    assert loaded is not None
    migrated = loaded["world_state"]
    assert migrated.schema_version == 20
    assert tuple(row.model_dump(mode="json") for row in migrated.npl_program_instances) == process_before
    assert migrated.story_threads == state.story_threads
    assert migrated.director_last_intervention_minute == 0
    assert migrated.director_last_intervention_turn == 0
    assert migrated.director_cooldown_until_minute == 0

    if relation_is_authoritative:
        assert migrated.npl_event_relations == relations_before
        assert relation in migrated.npl_event_relations
    else:
        # v18 predates N11: same-named JSON is an ignored extension, not evidence.
        assert migrated.npl_event_relations == []

    with get_connection() as connection:
        persisted_row = connection.execute(
            "SELECT world_state_json FROM game_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
    persisted = json.loads(persisted_row["world_state_json"])
    assert persisted["schema_version"] == 20
    assert persisted["director_last_intervention_minute"] == 0
    assert persisted["director_last_intervention_turn"] == 0
    assert persisted["director_cooldown_until_minute"] == 0
    assert persisted["npl_program_instances"] == [
        row.model_dump(mode="json") for row in migrated.npl_program_instances
    ]
    assert persisted["npl_event_relations"] == [
        row.model_dump(mode="json") for row in migrated.npl_event_relations
    ]

    reloaded = get_session(session_id)
    assert reloaded is not None
    assert reloaded["world_state"].model_dump(mode="json") == migrated.model_dump(mode="json")
