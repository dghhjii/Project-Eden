"""N14-02: NPL2 resource grant -> URE2 production -> NPL2 task -> F7/F3.

The scenario is built through F5 review and then exercised through the actual
Saved and Ephemeral turn/action-option HTTP consumers. All inputs are synthetic;
only Fake completion/JEV ports and the fixture's temporary SQLite are used.
"""
from functools import partial

from app import main as main_module
from app.domain.entities import (
    ComponentInstance, EntityDefinition, EntityProvenance, EntityRef,
)
from app.repositories.sessions import get_session
from app.schemas import NPCGoalDefinition, WorldDefinition, WorldState
from app.services import external_resource_grant as grant
from app.services import npl_environment_task as n04
from app.services import world_review
from app.services.actor_evidence import actor_known_events
from app.services.mock_jev_client import MockJevClient
from app.services.story_graph import build_story_graph
from app.services.story_threads import summarize_goal_threads
from test_director_opportunities import both, configure_api
from test_local_npc_behavior import fixture, offline
from test_ure2_u12_multi_production import options, post
from test_ure_production_saved_turn import _wire as wire_ure_turn
from test_world_review_lifecycle import (
    compile_draft, confirm, edit, install_mock, ok, receipt,
)


def _absolute(state):
    return (state.day_index - 1) * 1440 + state.minute_of_day


def _world_with_npl_ure_bridge():
    world, _ = fixture()
    hero = next(character for character in world.world_bible.characters
                if character.id == "hero")
    hero.goals.append(NPCGoalDefinition(
        id="workshop", title="Workshop follow-up",
        description="Inspect the actual output of the reviewed production run",
        priority=3,
    ))
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {
            "ore": {"label": "矿石", "kind": "integer", "default": 0,
                    "minimum": 0, "maximum": 100, "unit": "ore"},
            "flux": {"label": "能源", "kind": "integer", "default": 10,
                     "minimum": 0, "maximum": 100, "unit": "flux"},
            "iron": {"label": "铁", "kind": "integer", "default": 0,
                     "minimum": 0, "maximum": 100, "unit": "iron"},
            "slag": {"label": "炉渣", "kind": "integer", "default": 0,
                     "minimum": 0, "maximum": 100, "unit": "slag"},
        },
        "actions": {
            # N02 binds its one-shot grant to this real ordinary consumer.
            "use_ore": {
                "label": "使用矿石", "success_percent": 100, "minutes": 10,
                "costs": [{
                    "role": "actor", "attribute": "ore", "op": "add", "value": -2,
                }],
            },
            # URE2 U07 owns the actual multi-input/multi-output settlement.
            "smelt": {
                "label": "冶炼矿石", "minutes": 4,
                "reviewed_production": {
                    "version": 2, "conversion_ref": "n14-smelt",
                    "minutes_per_batch": 4, "requested_batches": 1,
                    "outcomes": [{
                        "grade": "standard", "weight": 10000,
                        "inputs": [
                            {"attribute": "ore", "unit": "ore", "amount": 2},
                            {"attribute": "flux", "unit": "flux", "amount": 1},
                        ],
                        "outputs": [
                            {"attribute": "iron", "unit": "iron", "amount": 1,
                             "kind": "primary"},
                            {"attribute": "slag", "unit": "slag", "amount": 1,
                             "kind": "byproduct"},
                        ],
                    }],
                },
            },
        },
    }

    reviewed_note = "Manually reviewed synthetic N14 integration authority"
    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind="external_effect", id="ore"),
        name="One-shot ore grant",
        provenance=EntityProvenance(
            source_kind="creative_addition", note=reviewed_note,
        ),
        components={grant.CONFIG: ComponentInstance(
            type_id=grant.CONFIG,
            data={
                "mode": "optional",
                "location_id": "port",
                "beneficiary_character_id": "hero",
                "attribute_id": "ore",
                "amount": 2,
                "consumer_rule_id": "use_ore",
                "not_before_turn": 1,
            },
        )},
    ))
    # This N04 definition is bound to the exact F2 event emitted by URE2's
    # accepted "smelt" action on turn 2. It cannot fire from a preview.
    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind=n04.KIND, id="production-followup"),
        name="Production follow-up",
        provenance=EntityProvenance(
            source_kind="creative_addition", note=reviewed_note,
        ),
        components={n04.CONFIG: ComponentInstance(
            type_id=n04.CONFIG,
            data={
                "operation": "task_introduce",
                "actor_id": "hero",
                "source_event_id": "turn-2-rule-smelt",
                "location_id": "port",
                "goal_id": "workshop",
                "task_title": "核查冶炼产物",
            },
        )},
    ))
    return WorldDefinition.model_validate(world.model_dump(mode="json"))


def test_n14_npl2_grant_funds_ure2_production_and_creates_f7_task(
    offline, monkeypatch,
):
    world = _world_with_npl_ure_bridge()

    # F5: the model proposes a synthetic world; the complete mechanics,
    # N02/N04 authority and psychology are accepted only through manual review.
    compiler = install_mock(monkeypatch, world.model_dump(mode="json"))
    monkeypatch.setattr(
        main_module, "review_workspace", world_review.ReviewWorkspace(),
    )
    pending = ok(compile_draft(offline, source=""))
    mira = next(
        row for row in pending["world"]["world_bible"]["characters"]
        if row["id"] == "mira"
    )
    assert mira["psychology"] is None
    reviewed = ok(edit(offline, pending, world.model_dump(mode="json")))
    created = ok(confirm(offline, reviewed))
    session_id = created["session_id"]
    assert receipt(offline, session_id)["status"] == "user_confirmed"
    assert len(compiler.calls) == 1

    session = get_session(session_id)
    reviewed_world = WorldDefinition.model_validate(session["world"])
    before = WorldState.model_validate(session["world_state"])
    assert before.turn_index == 0
    assert before.entity_attributes["character:hero"] == {
        "ore": 0, "flux": 10, "iron": 0, "slag": 0,
    }

    # The actual F8 option pool must withhold URE production until N02's
    # accepted resource grant creates enough reviewed input stock.
    client = offline
    assert not any(
        row["selection"]["action_id"] == "smelt"
        for row in options(client, session_id, reviewed_world, before, True)
    )
    assert not any(
        row["selection"]["action_id"] == "smelt"
        for row in options(client, session_id, reviewed_world, before, False)
    )

    # Turn 1: an attempted ordinary use is blocked by zero ore. The Fake JEV
    # selects the existing N02 grant; no live provider or real account is used.
    story_payload = {
        "time_advance_minutes": 0,
        "rule_actions": [{"action_id": "use_ore", "summary": "使用矿石"}],
    }
    fake_story, _ = configure_api(monkeypatch, story_payload)
    grant_reply = {
        "answers": {
            "director_opportunity": {"choice": "grant:ore", "confidence": 0.95},
        },
        "usage": {"input_tokens": 20, "output_tokens": 2},
    }
    fake_jev = MockJevClient([grant_reply, grant_reply])
    monkeypatch.setattr(
        main_module, "coordinate_turn",
        partial(main_module.coordinate_turn, director_port=fake_jev),
    )
    opened = both(
        client, reviewed_world, before.model_dump(mode="json"),
        session_id, "使用矿石", "n14-ore-grant",
    )
    granted = WorldState.model_validate(opened["world_state"])
    assert granted.turn_index == 1
    assert _absolute(granted) == _absolute(before)
    assert granted.entity_attributes["character:hero"]["ore"] == 2
    assert granted.entity_attributes["character:hero"]["flux"] == 10
    grant_record = grant.read_record(reviewed_world, granted, "ore")
    assert grant_record is not None and (grant_record.before, grant_record.after) == (0, 2)
    grant_occurrence = grant.event_id("ore", granted.turn_index)
    grant_event = next(event for event in granted.events if event.id == grant_occurrence)
    assert grant_event.actor_ref.kind == "system"
    assert grant_event.known_by_character_ids == ["hero"]
    assert grant_occurrence not in {
        event.id for event in actor_known_events(granted, "mira")
    }
    assert len(fake_jev.calls) == 2
    assert len(fake_story.calls) == 2

    # The real F8 option consumer now exposes the exact URE2 production rule
    # in both scopes, bound to their respective accepted snapshot identities.
    saved_smelt = next(
        row for row in options(client, session_id, reviewed_world, granted, True)
        if row["selection"]["action_id"] == "smelt"
    )
    ephemeral_smelt = next(
        row for row in options(client, session_id, reviewed_world, granted, False)
        if row["selection"]["action_id"] == "smelt"
    )
    assert saved_smelt["minutes_are_limit"] is True
    assert ephemeral_smelt["minutes_are_limit"] is True

    # The ordinary turn adapters are still Fake/Mock; structured selection
    # must not accidentally fall through to a real StoryDirector/JEV client.
    wire_ure_turn(monkeypatch)

    # Turn 2: the same reviewed multi-resource production is executed by the
    # actual Saved and Ephemeral HTTP consumers. N04 can only see the F2 event
    # after URE2 has actually settled it.
    ephemeral = post(
        client, session_id, reviewed_world, granted, False,
        {"structured_action": ephemeral_smelt["selection"]},
        "n14-ephemeral-smelt",
    )
    assert ephemeral.status_code == 200, ephemeral.text
    saved = post(
        client, session_id, reviewed_world, granted, True,
        {"structured_action": saved_smelt["selection"]},
        "n14-saved-smelt",
    )
    assert saved.status_code == 200, saved.text
    assert ephemeral.json()["world_state"] == saved.json()["world_state"]
    after = WorldState.model_validate(saved.json()["world_state"])

    old = granted.entity_attributes["character:hero"]
    new = after.entity_attributes["character:hero"]
    assert new == {
        **old, "ore": 0, "flux": 9, "iron": 1, "slag": 1,
    }
    assert after.turn_index == 2
    assert _absolute(after) - _absolute(granted) == 4
    assert len(fake_jev.calls) == 2  # production did not invoke a model

    production_event = next(
        event for event in after.events if event.id == "turn-2-rule-smelt"
    )
    assert production_event.event_type == "rule_action"
    assert production_event.actor_ref.kind == "character"
    assert production_event.actor_ref.id == "hero"

    # N04 consumes that exact accepted event and creates a goal-owned task.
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

    # F7 projects both the actual production event and its N04 follow-up task
    # under the same owner-qualified goal thread.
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

    # F3: the exact combined URE2 + N04 result is durable, replay-safe and
    # still attached to the original F5 user-confirmed review receipt.
    reloaded = ok(client.get(f"/api/sessions/{session_id}"))
    assert reloaded["turn_count"] == 2
    assert reloaded["world_state"] == saved.json()["world_state"]
    assert receipt(client, session_id)["status"] == "user_confirmed"
    duplicate = client.post(
        f"/api/sessions/{session_id}/turns",
        json={
            "structured_action": saved_smelt["selection"],
            "request_id": "n14-saved-smelt",
        },
    )
    assert duplicate.status_code == 409
    assert get_session(session_id)["world_state"] == after
