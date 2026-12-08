"""N15-01/N15-08: five mechanically distinct NPL2 -> URE2 gameplay bridges and long-run equivalence.

Each case traverses F5 manual review, N02's accepted resource grant, the real
URE2 multi-input/multi-output production consumer, N04's exact-event task
consumer, F7 thread projection and F3 persistence. Saved and Ephemeral APIs
must agree. All providers are deterministic fakes and the database is temporary.
"""
import pytest

from app import main as main_module
from app.repositories.sessions import get_session
from app.schemas import StateDelta, WorldDefinition, WorldState
from app.services import external_resource_grant as grant
from app.services import npl_environment_task as n04
from app.services import world_review
from app.services.actor_evidence import actor_known_events
from app.services.mock_jev_client import MockJevClient
from app.services.story_graph import build_story_graph
from app.services.story_threads import summarize_goal_threads
from app.services.state_transition import StateTransitionService
from test_director_opportunities import both, configure_api
from test_local_npc_behavior import offline  # noqa: F401
from test_npl2_n14_ure_bridge import _world_with_npl_ure_bridge
from test_ure2_u12_multi_production import options, post
from test_ure_production_saved_turn import _wire as wire_ure_turn
from test_world_review_lifecycle import (
    compile_draft, confirm, edit, install_mock, ok, receipt,
)


# Distinct mechanics, not merely genre labels: units, input ratios, outputs,
# by-products and accepted game-time costs differ across all five scenarios.
CASES = [
    ("ancient", "grain", "water", "brick", "straw", "sack", "litre", 2, 1, 1, 1, 4),
    ("wuxia", "rare_herb", "inner_breath", "healing_pill", "herb_residue",
     "bundle", "breath", 3, 2, 2, 1, 6),
    ("cultivation", "spirit_herb", "spirit_stone", "foundation_pill", "spirit_ash",
     "sprig", "stone", 2, 1, 1, 1, 3),
    ("modern", "components", "electricity", "device", "scrap",
     "piece", "kwh", 4, 3, 1, 2, 5),
    ("scifi", "power_cell", "coolant", "habitat_module", "spent_coolant",
     "cell", "litre", 3, 2, 1, 2, 7),
]


def _absolute(state: WorldState) -> int:
    return (state.day_index - 1) * 1440 + state.minute_of_day


def _advance_partition(world, state, minutes, count):
    current = state
    for _ in range(count):
        outcome = StateTransitionService.apply_with_outcome(
            world, current, StateDelta(time_advance_minutes=minutes),
            current.turn_index + 1,
        )
        assert outcome.status == "accepted", outcome
        assert not outcome.warnings, outcome.warnings
        current = outcome.state
    return current


def _partition_state_projection(state, initial, minutes_per_turn):
    """Compare semantic state while proving partition-specific commit ordinals."""
    initial_event_ids = {event.id for event in initial.events}
    events_by_id = {event.id: event for event in state.events}
    assert len(events_by_id) == len(state.events), "duplicate event identity"

    start_absolute = _absolute(initial)
    current_absolute = _absolute(state)
    partition_event_ids = set()
    event_rows = []
    for event in state.events:
        row = event.model_dump(mode="json")
        if event.id not in initial_event_ids and event.event_type == "npc_schedule":
            event_absolute = (event.day_index - 1) * 1440 + event.minute_of_day
            elapsed = event_absolute - start_absolute
            assert 0 < elapsed <= current_absolute - start_absolute
            expected_turn = initial.turn_index + (
                elapsed + minutes_per_turn - 1
            ) // minutes_per_turn
            assert event.turn_index == expected_turn, (
                event.id, event.turn_index, expected_turn
            )
            # Schedule event IDs and all event semantics are stable; only the
            # accepting transaction ordinal depends on the time partition.
            row.pop("turn_index")
            partition_event_ids.add(event.id)
        event_rows.append(row)

    memory_rows = []
    memory_keys = set()
    for memory in state.npc_memories:
        row = memory.model_dump(mode="json")
        if memory.source_event_id in partition_event_ids:
            source = events_by_id[memory.source_event_id]
            assert source.event_type == "npc_schedule"
            assert memory.turn_index == source.turn_index
            assert memory.character_id in source.known_by_character_ids
            # Schedule memories encode the accepting turn in their generated
            # ID. Replace only that partition-local identity with the stable
            # (source event, witness) identity; retain source_event_id/content.
            assert memory.id.startswith(
                f"memory-{source.turn_index}-{memory.character_id}-"
            ), (memory.id, source.id, source.turn_index)
            row["id"] = f"schedule-memory:{memory.source_event_id}:{memory.character_id}"
            row.pop("turn_index")
            key = (memory.source_event_id, memory.character_id)
            assert key not in memory_keys, key
            memory_keys.add(key)
        memory_rows.append(row)

    expected_memory_keys = {
        (event.id, character_id)
        for event in state.events
        if event.id in partition_event_ids
        for character_id in event.known_by_character_ids
    }
    assert memory_keys == expected_memory_keys

    projected = state.model_dump(mode="json")
    # Top-level turn_index is the partition's commit count, not world time.
    projected.pop("turn_index")
    # Event IDs, timestamps, event order by semantic time, causal references,
    # visibility and every non-ordinal event field remain part of the contract.
    projected["events"] = sorted(
        event_rows,
        key=lambda row: (row["day_index"], row["minute_of_day"], row["id"]),
    )
    # Memory order/IDs are storage details; source event + witness is identity.
    # All memory content, source refs, importance and other fields still compare.
    projected["npc_memories"] = sorted(
        memory_rows,
        key=lambda row: (
            row["source_event_id"], row["character_id"], row["content"], row["id"]
        ),
    )
    return projected


def _assert_five_genre_long_run_partition_equivalence(world, initial):
    """Compare every semantic field at equal 7/30/365-day checkpoints."""
    coarse = initial.model_copy(deep=True)
    fine = initial.model_copy(deep=True)
    start = _absolute(initial)
    for day in range(1, 366):
        coarse = _advance_partition(world, coarse, 720, 2)
        fine = _advance_partition(world, fine, 360, 4)
        if day in {7, 30, 365}:
            expected_clock = start + day * 1440
            assert _absolute(coarse) == expected_clock
            assert _absolute(fine) == expected_clock
            assert _partition_state_projection(coarse, initial, 720) == (
                _partition_state_projection(fine, initial, 360)
            )


def _genre_world(case):
    (genre, raw, catalyst, product, byproduct, raw_unit, catalyst_unit,
     raw_amount, catalyst_amount, product_amount, byproduct_amount, minutes) = case
    world = _world_with_npl_ure_bridge()
    world.title = f"Synthetic N15 {genre}"
    use_rule = f"use_{genre}"
    production_rule = f"produce_{genre}"

    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {
            raw: {"label": raw, "kind": "integer", "default": 0,
                  "minimum": 0, "maximum": 1000, "unit": raw_unit},
            catalyst: {"label": catalyst, "kind": "integer", "default": 10,
                       "minimum": 0, "maximum": 1000, "unit": catalyst_unit},
            product: {"label": product, "kind": "integer", "default": 0,
                      "minimum": 0, "maximum": 1000, "unit": product},
            byproduct: {"label": byproduct, "kind": "integer", "default": 0,
                        "minimum": 0, "maximum": 1000, "unit": byproduct},
        },
        "actions": {
            use_rule: {
                "label": f"Use {raw}",
                "success_percent": 100,
                "minutes": 10,
                "costs": [{
                    "role": "actor", "attribute": raw, "op": "add",
                    "value": -raw_amount,
                }],
            },
            production_rule: {
                "label": f"Produce {product}",
                "minutes": minutes,
                "reviewed_production": {
                    "version": 2,
                    "conversion_ref": f"n15-{genre}-conversion",
                    "minutes_per_batch": minutes,
                    "requested_batches": 1,
                    "outcomes": [{
                        "grade": "standard",
                        "weight": 10000,
                        "inputs": [
                            {"attribute": raw, "unit": raw_unit, "amount": raw_amount},
                            {"attribute": catalyst, "unit": catalyst_unit,
                             "amount": catalyst_amount},
                        ],
                        "outputs": [
                            {"attribute": product, "unit": product,
                             "amount": product_amount, "kind": "primary"},
                            {"attribute": byproduct, "unit": byproduct,
                             "amount": byproduct_amount, "kind": "byproduct"},
                        ],
                    }],
                },
            },
        },
    }

    grant_entity = next(
        entity for entity in world.world_bible.entities
        if entity.ref.kind == "external_effect" and entity.ref.id == "ore"
    )
    grant_entity.components[grant.CONFIG].data.update(
        attribute_id=raw,
        amount=raw_amount,
        consumer_rule_id=use_rule,
    )
    task_entity = next(
        entity for entity in world.world_bible.entities
        if entity.ref.kind == n04.KIND and entity.ref.id == "production-followup"
    )
    task_entity.components[n04.CONFIG].data.update(
        source_event_id=f"turn-2-rule-{production_rule}",
        task_title=f"Inspect {product}",
    )
    return WorldDefinition.model_validate(world.model_dump(mode="json")), {
        "genre": genre,
        "raw": raw,
        "catalyst": catalyst,
        "product": product,
        "byproduct": byproduct,
        "raw_amount": raw_amount,
        "catalyst_amount": catalyst_amount,
        "product_amount": product_amount,
        "byproduct_amount": byproduct_amount,
        "minutes": minutes,
        "use_rule": use_rule,
        "production_rule": production_rule,
    }


@pytest.mark.parametrize("case", CASES, ids=[case[0] for case in CASES])
def test_five_genres_bridge_and_remain_equivalent_over_long_run(
    offline, monkeypatch, case,
):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    world, spec = _genre_world(case)

    # F5: only the manually edited and confirmed world can create the session.
    compiler = install_mock(monkeypatch, world.model_dump(mode="json"))
    monkeypatch.setattr(
        main_module, "review_workspace", world_review.ReviewWorkspace(),
    )
    pending = ok(compile_draft(offline, source=""))
    reviewed = ok(edit(offline, pending, world.model_dump(mode="json")))
    created = ok(confirm(offline, reviewed))
    session_id = created["session_id"]
    assert receipt(offline, session_id)["status"] == "user_confirmed"
    assert len(compiler.calls) == 1

    session = get_session(session_id)
    reviewed_world = WorldDefinition.model_validate(session["world"])
    before = WorldState.model_validate(session["world_state"])
    assert before.turn_index == 0
    actor = before.entity_attributes["character:hero"]
    assert actor[spec["raw"]] == 0
    assert actor[spec["catalyst"]] == 10
    assert actor[spec["product"]] == actor[spec["byproduct"]] == 0

    # The real F8 option consumer withholds production while its raw input is 0.
    for saved_scope in (True, False):
        assert not any(
            row["selection"]["action_id"] == spec["production_rule"]
            for row in options(offline, session_id, reviewed_world, before, saved_scope)
        )

    # Turn 1: the attempted ordinary action is blocked; N02 grants only the
    # reviewed amount for this exact consumer. Both API scopes must agree.
    story_payload = {
        "time_advance_minutes": 0,
        "rule_actions": [{
            "action_id": spec["use_rule"],
            "summary": f"Use {spec['raw']}",
        }],
    }
    configure_api(monkeypatch, story_payload)
    grant_reply = {
        "answers": {
            "director_opportunity": {
                "choice": "grant:ore",
                "confidence": 0.95,
            },
        },
        "usage": {"input_tokens": 20, "output_tokens": 2},
    }
    fake_jev = MockJevClient([grant_reply, grant_reply])
    monkeypatch.setattr(
        main_module, "coordinate_turn",
        __import__("functools").partial(
            main_module.coordinate_turn, director_port=fake_jev,
        ),
    )
    granted_response = both(
        offline, reviewed_world, before.model_dump(mode="json"),
        session_id, f"Request {spec['genre']} supply", f"n15-{spec['genre']}-grant",
    )
    granted = WorldState.model_validate(granted_response["world_state"])
    assert granted.turn_index == 1
    assert _absolute(granted) == _absolute(before)
    assert granted.entity_attributes["character:hero"][spec["raw"]] == spec["raw_amount"]
    grant_record = grant.read_record(reviewed_world, granted, "ore")
    assert grant_record is not None
    assert (grant_record.before, grant_record.after) == (0, spec["raw_amount"])
    grant_occurrence = grant.event_id("ore", granted.turn_index)
    grant_event = next(event for event in granted.events if event.id == grant_occurrence)
    assert grant_event.actor_ref.kind == "system"
    assert grant_event.known_by_character_ids == ["hero"]
    assert grant_occurrence not in {
        event.id for event in actor_known_events(granted, "mira")
    }
    assert len(fake_jev.calls) == 2

    # N02's accepted grant makes the actual URE2 action eligible in both scopes.
    selections = {}
    for saved_scope in (True, False):
        selections[saved_scope] = next(
            row["selection"]
            for row in options(offline, session_id, reviewed_world, granted, saved_scope)
            if row["selection"]["action_id"] == spec["production_rule"]
        )
    wire_ure_turn(monkeypatch)

    # Turn 2: the actual URE2 solver debits both inputs and credits the primary
    # output plus by-product. N04 consumes only the exact F2 accepted event.
    ephemeral = post(
        offline, session_id, reviewed_world, granted, False,
        {"structured_action": selections[False]}, f"n15-{spec['genre']}-ephemeral",
    )
    assert ephemeral.status_code == 200, ephemeral.text
    saved = post(
        offline, session_id, reviewed_world, granted, True,
        {"structured_action": selections[True]}, f"n15-{spec['genre']}-saved",
    )
    assert saved.status_code == 200, saved.text
    assert ephemeral.json()["world_state"] == saved.json()["world_state"]

    after = WorldState.model_validate(saved.json()["world_state"])
    old = granted.entity_attributes["character:hero"]
    new = after.entity_attributes["character:hero"]
    assert new == {
        **old,
        spec["raw"]: 0,
        spec["catalyst"]: old[spec["catalyst"]] - spec["catalyst_amount"],
        spec["product"]: spec["product_amount"],
        spec["byproduct"]: spec["byproduct_amount"],
    }
    assert after.turn_index == 2
    assert _absolute(after) - _absolute(granted) == spec["minutes"]
    assert len(fake_jev.calls) == 2  # URE2 settlement is local; no model call.

    production_event_id = f"turn-2-rule-{spec['production_rule']}"
    production_event = next(event for event in after.events if event.id == production_event_id)
    assert production_event.event_type == "rule_action"
    assert production_event.actor_ref.kind == "character"
    assert production_event.actor_ref.id == "hero"

    task_id = n04.receipt_id("production-followup")
    task = next(row for row in after.tasks if row.id == task_id)
    assert task.status == "open"
    assert task.owner_character_ids == ["hero"]
    assert (task.goal_character_id, task.goal_id, task.location_id) == (
        "hero", "workshop", "port",
    )
    assert task.related_event_ids == [production_event.id, task_id]
    task_event = next(event for event in after.events if event.id == task_id)
    assert task_event.caused_by_event_ids == [production_event.id]

    graph = build_story_graph(reviewed_world, after)
    graph_nodes = {node.key for node in graph.nodes}
    assert ("event", production_event.id) in graph_nodes
    assert ("event", task_id) in graph_nodes
    assert ("task", task_id) in graph_nodes
    thread = next(
        row for row in summarize_goal_threads(graph)
        if row.goal_key == ("hero", "workshop")
    )
    assert task_id in thread.task_ids

    # F3 persists the exact integrated result and rejects the same request ID.
    reloaded = ok(offline.get(f"/api/sessions/{session_id}"))
    assert reloaded["turn_count"] == 2
    assert reloaded["world_state"] == saved.json()["world_state"]
    assert receipt(offline, session_id)["status"] == "user_confirmed"
    duplicate = offline.post(
        f"/api/sessions/{session_id}/turns",
        json={
            "structured_action": selections[True],
            "request_id": f"n15-{spec['genre']}-saved",
        },
    )
    assert duplicate.status_code == 409
    assert get_session(session_id)["world_state"] == after
    # The same five distinct post-production worlds must remain identical
    # under equivalent 360-minute and 720-minute partitions through one year.
    # The exact state is compared at 7, 30 and 365 days; only turn_index differs.
    _assert_five_genre_long_run_partition_equivalence(reviewed_world, after)
