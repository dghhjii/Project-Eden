"""N15-09: five mechanically distinct worlds through N03/N05 and N08-N13.

Each genre performs its own N02 grant and URE2 multi-input/multi-output
production before the real N03/N04/N05 -> N08/N11/N12/N13 HTTP recipe path.
A second five-case matrix exercises N08 wait, N09 durable process identity and
N10 exact due-time continuation in those genre-specific mechanics.
All providers are deterministic fakes; every session uses disposable SQLite.
"""
import json
from copy import deepcopy
from functools import partial

import pytest

from app import main as main_module
from app.repositories.sessions import get_session
from app.schemas import WorldState
from app.services import external_resource_grant as grant
from app.services import npl_constraints_scheduling as n05
from app.services import npl_dynamic_recipe as n13
from app.services import npl_environment_task as n04
from app.services import npl_social_information as n03
from app.services.completion_port import ModelResult
from app.services.director_policy import DIRECTOR_COOLDOWN_MINUTES
from app.services.mock_jev_client import MockJevClient
from app.services.opportunity_rules import clock as game_clock
from app.services.state_transition import migrate_world_state
from app.services.turn_coordinator import coordinate_turn as coordinate_turn_impl
from app.services.story_director import direct_story_turn as direct_story_turn_impl
from app.services.social_transition import run_jev_social_simulation as social_simulation_impl
from test_director_opportunities import both, configure_api
from test_f6_exit_matrix import NEUTRAL
from test_local_npc_behavior import offline  # noqa: F401
from test_npl2_n08_composition import _review_and_seed
from test_npl2_n10_scheduler import (
    _both_turn,
    _configure_turn_clock,
    _seeded_delay_case,
)
from test_npl2_n14_director_recipe_http import RecipePort, _case
from test_npl2_n15_cross_genre import CASES, _genre_world
from test_ure2_u12_multi_production import options, post
from test_ure_production_saved_turn import _wire as wire_ure_turn


GENRE_CONSUMER_CASES = (
    ("ancient", "hero", 18, 31, 11),
    ("wuxia", "worker", 24, 37, 13),
    ("cultivation", "hero", 32, 43, 17),
    ("modern", "worker", 40, 53, 19),
    ("scifi", "hero", 48, 61, 23),
)


def _absolute(state):
    return (state.day_index - 1) * 1440 + state.minute_of_day


def _true_genre_recipe_world(case):
    """Overlay distinct production mechanics on a real N03/N04/N05 evidence world."""
    genre, target, location_minutes, schedule_minutes, delay_minutes = case
    world, state, _ = _case()
    production_world, production = _genre_world(
        next(row for row in CASES if row[0] == genre)
    )
    world.title = f"Integrated {genre} world"

    mechanics = deepcopy(world.world_bible.mechanics)
    production_mechanics = production_world.world_bible.mechanics
    for section in ("attributes", "actions"):
        mechanics.setdefault(section, {}).update(
            deepcopy(production_mechanics.get(section, {}))
        )
    mechanics["version"] = max(
        mechanics.get("version", 1), production_mechanics.get("version", 1)
    )
    world.world_bible.mechanics = mechanics

    # Add the reviewed N02 grant and the N04 consumer of the real production
    # event. Keep the independently reviewed N03/N04/N05 contracts from _case.
    for kind, identifier in (
        ("external_effect", "ore"),
        (n04.KIND, "production-followup"),
    ):
        source = next(
            row for row in production_world.world_bible.entities
            if row.ref.kind == kind and row.ref.id == identifier
        )
        world.world_bible.entities = [
            row for row in world.world_bible.entities
            if (row.ref.kind, row.ref.id) != (kind, identifier)
        ]
        world.world_bible.entities.append(source.model_copy(deep=True))

    actor = state.entity_attributes["character:hero"]
    actor.update({
        production["raw"]: 0,
        production["catalyst"]: 10,
        production["product"]: 0,
        production["byproduct"]: 0,
    })
    grant_entity = next(
        row for row in world.world_bible.entities
        if row.ref.kind == "external_effect" and row.ref.id == "ore"
    )
    grant_entity.components[grant.CONFIG].data.update(
        attribute_id=production["raw"],
        amount=production["raw_amount"],
        consumer_rule_id=production["use_rule"],
    )

    production_event = (
        f"turn-{state.turn_index + 2}-rule-{production['production_rule']}"
    )
    task_entity = next(
        row for row in world.world_bible.entities
        if row.ref.kind == n04.KIND and row.ref.id == "production-followup"
    )
    task_entity.components[n04.CONFIG].data.update(
        source_event_id=production_event,
        task_title=f"Inspect {production['product']}",
    )

    # The N03/N04/N05 owners consume one fresh accepted actor event after the
    # grant and production turns. This binds all owners to the same exact event.
    meeting_event = (
        f"turn-{state.turn_index + 4}-npc-interaction-n15-09-meeting"
    )
    social = next(
        row for row in world.world_bible.entities
        if row.ref.kind == n03.KIND and row.ref.id == "n14-social"
    )
    social.components[n03.CONFIG].data.update(
        source_event_id=meeting_event,
        target_id=target,
    )
    environment = next(
        row for row in world.world_bible.entities
        if row.ref.kind == n04.KIND and row.ref.id == "n14-gate"
    )
    environment.components[n04.CONFIG].data.update(
        source_event_id=meeting_event,
        duration_minutes=location_minutes,
    )
    schedule = next(
        row for row in world.world_bible.entities
        if row.ref.kind == n05.KIND and row.ref.id == "n14-schedule"
    )
    schedule.components[n05.CONFIG].data.update(
        source_event_id=meeting_event,
        duration_minutes=schedule_minutes,
        delay_minutes=delay_minutes,
    )

    return world, state, production, meeting_event


@pytest.mark.parametrize(
    "case", GENRE_CONSUMER_CASES, ids=[row[0] for row in GENRE_CONSUMER_CASES],
)
def test_true_genre_production_flows_into_n03_n05_n08_n11_n13_http(
    offline, monkeypatch, case,
):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    genre, target, location_minutes, schedule_minutes, delay_minutes = case
    world, initial, production, meeting_event = _true_genre_recipe_world(case)
    previous = next((
        row for row in initial.npc_relationships
        if row.source_character_id == "mira" and row.target_character_id == target
    ), None)
    expected_familiarity = min(
        100, (previous.familiarity if previous else 0) + 1
    )

    # F5 review and immutable session creation; then restore the prepared
    # two-turn evidence snapshot through the same F3 append contract as N15-01.
    session_id, reviewed_world, seeded = _review_and_seed(
        offline, monkeypatch, world, initial,
    )
    assert seeded.turn_index == initial.turn_index
    assert {row.id for row in seeded.events} >= {row.id for row in initial.events}

    hero = seeded.entity_attributes["character:hero"]
    assert hero[production["raw"]] == 0
    assert hero[production["catalyst"]] == 10
    assert hero[production["product"]] == hero[production["byproduct"]] == 0
    assert production["raw"] in reviewed_world.world_bible.mechanics["attributes"]
    assert production["product"] in reviewed_world.world_bible.mechanics["attributes"]

    # Turn A: N02 grants only the reviewed amount required by this genre's
    # distinct production action. The fake JEV is deterministic and local.
    grant_payload = {
        "time_advance_minutes": 0,
        "rule_actions": [{
            "action_id": production["use_rule"],
            "summary": f"Use {production['raw']}",
        }],
    }
    configure_api(monkeypatch, grant_payload)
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
        partial(main_module.coordinate_turn, director_port=fake_jev),
    )
    granted_response = both(
        offline, reviewed_world, seeded.model_dump(mode="json"), session_id,
        f"Request {genre} supply", f"n15-09-{genre}-grant",
    )
    granted = WorldState.model_validate(granted_response["world_state"])
    assert granted.turn_index == seeded.turn_index + 1
    granted_hero = granted.entity_attributes["character:hero"]
    assert granted_hero[production["raw"]] == production["raw_amount"]
    grant_record = grant.read_record(reviewed_world, granted, "ore")
    assert grant_record is not None
    assert (grant_record.before, grant_record.after) == (
        0, production["raw_amount"],
    )
    assert len(fake_jev.calls) == 2

    # Turn B: the actual URE2 solver consumes both genre-specific inputs and
    # emits the genre-specific primary output and by-product in both API modes.
    selections = {}
    for saved_scope in (True, False):
        selections[saved_scope] = next(
            row["selection"]
            for row in options(
                offline, session_id, reviewed_world, granted, saved_scope,
            )
            if row["selection"]["action_id"] == production["production_rule"]
        )
    wire_ure_turn(monkeypatch)
    ephemeral = post(
        offline, session_id, reviewed_world, granted, False,
        {"structured_action": selections[False]},
        f"n15-09-{genre}-production-ephemeral",
    )
    saved = post(
        offline, session_id, reviewed_world, granted, True,
        {"structured_action": selections[True]},
        f"n15-09-{genre}-production-saved",
    )
    assert ephemeral.status_code == 200, ephemeral.text
    assert saved.status_code == 200, saved.text
    assert ephemeral.json()["world_state"] == saved.json()["world_state"]
    produced = WorldState.model_validate(saved.json()["world_state"])
    produced_hero = produced.entity_attributes["character:hero"]
    assert produced_hero[production["raw"]] == 0
    assert produced_hero[production["catalyst"]] == (
        granted_hero[production["catalyst"]] - production["catalyst_amount"]
    )
    assert produced_hero[production["product"]] == production["product_amount"]
    assert produced_hero[production["byproduct"]] == production["byproduct_amount"]
    production_event_id = (
        f"turn-{produced.turn_index}-rule-{production['production_rule']}"
    )
    assert production_event_id in {row.id for row in produced.events}
    task = next(
        row for row in produced.tasks
        if row.id == n04.receipt_id("production-followup")
    )
    assert task.status == "open"
    assert task.related_event_ids == [production_event_id, task.id]

    # Restore the normal primary/social adapters after the focused URE wire-up.
    # configure_api below then supplies deterministic primary output for the
    # cooldown and director-recipe turns.
    monkeypatch.setattr(main_module, "direct_story_turn", direct_story_turn_impl)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social_simulation_impl)

    # N02's grant may have consumed a director intervention slot. Advance
    # accepted game time beyond the configured cooldown before testing N11-N13.
    cooldown_minutes = DIRECTOR_COOLDOWN_MINUTES + 1
    monkeypatch.setattr(main_module, "coordinate_turn", coordinate_turn_impl)
    monkeypatch.setattr(
        main_module, "JevClient", lambda: MockJevClient(configured=False),
    )
    cooldown_primary, _ = configure_api(
        monkeypatch, {"time_advance_minutes": cooldown_minutes},
    )

    async def advance_cooldown(messages, **kwargs):
        return ModelResult(
            content=json.dumps({
                "turn": NEUTRAL.model_dump(mode="json"),
                "state_delta": {"time_advance_minutes": cooldown_minutes},
            }),
            model=cooldown_primary.model,
            usage={"prompt_tokens": 10, "completion_tokens": 2},
        )

    monkeypatch.setattr(cooldown_primary, "complete", advance_cooldown)
    cooldown_response = both(
        offline, reviewed_world, produced.model_dump(mode="json"), session_id,
        "Wait for director cooldown", f"n15-09-{genre}-cooldown-clear",
    )
    ready = WorldState.model_validate(cooldown_response["world_state"])
    assert _absolute(ready) >= (
        produced.director_cooldown_until_minute
        if produced.director_cooldown_until_minute is not None else _absolute(produced)
    )

    # N11-N13 now receive the recipe port through the normal HTTP constructor.
    # Turn C: an accepted actor meeting is consumed by N03/N04/N05, while
    # N11-N13 obtain a Fake-JEV recipe and N08 executes the admitted graph.
    recipe_port = RecipePort()
    monkeypatch.setattr(main_module, "JevClient", lambda: recipe_port)
    monkeypatch.setattr(n13, "RECIPE_CACHE", n13.NplRecipeCache())
    monkeypatch.setattr(n13, "RECIPE_TELEMETRY", n13.RecipeTelemetry())
    meeting_payload = {
        "time_advance_minutes": 0,
        "npc_interactions": [{
            "id": "n15-09-meeting",
            "actor_character_id": "mira",
            "target_character_id": target,
            "interaction_type": "conversation",
            "location_id": "port",
            "summary": f"{genre} setting: independently chosen meeting",
        }],
    }
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social_simulation_impl)
    primary, _ = configure_api(monkeypatch, meeting_payload)

    async def complete(messages, **kwargs):
        revision = json.loads(
            messages[2]["content"].split("\n", 1)[1]
        )["turn_index"]
        primary.calls.append(revision)
        delta = (
            meeting_payload if revision == ready.turn_index
            else {"time_advance_minutes": 1}
        )
        return ModelResult(
            content=json.dumps({
                "turn": NEUTRAL.model_dump(mode="json"),
                "state_delta": delta,
            }),
            model=primary.model,
            usage={"prompt_tokens": 20, "completion_tokens": 10},
        )

    monkeypatch.setattr(primary, "complete", complete)
    integrated_response = both(
        offline, reviewed_world, ready.model_dump(mode="json"), session_id,
        f"Continue {genre} story", f"n15-09-{genre}-consumer",
    )
    integrated = WorldState.model_validate(integrated_response["world_state"])
    assert primary.calls == [ready.turn_index, ready.turn_index]
    assert meeting_event in {row.id for row in integrated.events}

    social_receipt = n03._receipt("npl_social_info:n14-social", meeting_event)
    environment_receipt = n04.receipt_id("n14-gate")
    schedule_receipt = n05.occurrence("n14-schedule")
    integrated_event_ids = {row.id for row in integrated.events}
    assert {
        social_receipt, environment_receipt, schedule_receipt,
    } <= integrated_event_ids

    relationship = next(
        row for row in integrated.npc_relationships
        if row.source_character_id == "mira" and row.target_character_id == target
    )
    assert relationship.familiarity == expected_familiarity
    assert relationship.last_event_id == meeting_event
    assert not n04.location_available(reviewed_world, integrated, "port")

    scheduled = n05.row_for(reviewed_world, integrated, "n14-schedule")
    assert scheduled is not None and scheduled.status == "pending"
    assert scheduled.due == _absolute(ready) + delay_minutes
    assert n05.config_for(reviewed_world, "n14-schedule")[1].duration_minutes == schedule_minutes
    assert n04.config_for(reviewed_world, "n14-gate")[1].duration_minutes == location_minutes

    # N11 evidence-backed direction, N12 cooldown and N13 cache/usage are
    # asserted on the same five mechanically distinct production worlds.
    assert len(recipe_port.calls) == 2
    assert all(
        "foreshadow:discovery:revelation" in row["intent"]
        for row in recipe_port.calls
    )
    assert integrated.director_last_intervention_turn == integrated.turn_index
    assert integrated.director_cooldown_until_minute == (
        _absolute(integrated) + DIRECTOR_COOLDOWN_MINUTES
    )
    assert len(n13.RECIPE_CACHE) == 1
    assert sum(
        row.task_type == "recipe_planning" for row in integrated.model_usage
    ) == 1
    assert get_session(session_id)["world_state"] == integrated

    # A subsequent real turn remains under cooldown and cannot ask Fake JEV again.
    next_response = both(
        offline, reviewed_world, integrated.model_dump(mode="json"), session_id,
        "Continue observing", f"n15-09-{genre}-cooldown",
    )
    later = WorldState.model_validate(next_response["world_state"])
    assert len(recipe_port.calls) == 2
    assert later.director_cooldown_until_minute == integrated.director_cooldown_until_minute
    assert n05.row_for(reviewed_world, later, "n14-schedule").status == "pending"
    assert not n04.location_available(reviewed_world, later, "port")
    assert get_session(session_id)["world_state"] == later


@pytest.mark.parametrize(
    "case", GENRE_CONSUMER_CASES, ids=[row[0] for row in GENRE_CONSUMER_CASES],
)
def test_true_genre_worlds_preserve_n09_n10_wait_and_due_resume(
    offline, monkeypatch, case,
):
    genre = case[0]
    world, initial, compiled, thread_id = _seeded_delay_case()
    world.title = f"Integrated {genre} temporal world"
    production_world, production = _genre_world(
        next(row for row in CASES if row[0] == genre)
    )

    # Retain the real N08/N09/N10 program and N05 work action, while adding
    # genre-specific resource units, recipes, output/by-product and time costs.
    mechanics = deepcopy(world.world_bible.mechanics)
    for section in ("attributes", "actions"):
        mechanics.setdefault(section, {}).update(
            deepcopy(production_world.world_bible.mechanics.get(section, {}))
        )
    world.world_bible.mechanics = mechanics
    hero = initial.entity_attributes["character:hero"]
    hero.update({
        production["raw"]: 0,
        production["catalyst"]: 10,
        production["product"]: 0,
        production["byproduct"]: 0,
    })
    assert production["raw"] in world.world_bible.mechanics["attributes"]
    assert production["production_rule"] in world.world_bible.mechanics["actions"]

    from app.services import npl_dsl_compiler as compiler
    compiled = next(
        row for row in compiler.compile_world_programs(world)
        if row.program_id == "mixed"
    )
    session_id, reviewed_world, seeded = _review_and_seed(
        offline, monkeypatch, world, initial,
    )
    _configure_turn_clock(monkeypatch, seeded.turn_index + 1)

    first = _both_turn(
        offline, reviewed_world, seeded.model_dump(mode="json"), session_id,
        f"Start {genre} continuation", f"n15-09-{genre}-wait-start",
    )
    waiting = WorldState.model_validate(first["world_state"])
    process, = waiting.npl_program_instances
    assert process.thread_id == thread_id
    assert process.wait_boundary is not None
    due = process.wait_boundary.due_minute
    assert due == game_clock(waiting) + 5
    assert process.completed_stage_keys == []
    assert process.remaining_effect_budget == compiled.max_effects
    restored, _ = migrate_world_state(reviewed_world, waiting.model_dump(mode="json"))
    assert restored.npl_program_instances[0].wait_boundary == process.wait_boundary
    assert get_session(session_id)["world_state"] == waiting

    second = _both_turn(
        offline, reviewed_world, waiting.model_dump(mode="json"), session_id,
        "Advance four game minutes", f"n15-09-{genre}-wait-not-due",
    )
    not_due = WorldState.model_validate(second["world_state"])
    pending, = not_due.npl_program_instances
    assert game_clock(not_due) == due - 1
    assert pending.wait_boundary == process.wait_boundary
    assert pending.completed_stage_keys == []

    third = _both_turn(
        offline, reviewed_world, not_due.model_dump(mode="json"), session_id,
        "Reach exact due minute", f"n15-09-{genre}-wait-due",
    )
    resumed = WorldState.model_validate(third["world_state"])
    resumed_process, = resumed.npl_program_instances
    assert game_clock(resumed) == due
    assert resumed_process.wait_boundary is None
    assert resumed_process.status == "active"
    assert resumed_process.completed_stage_keys == [
        "n10-delay:mixed:temporal"
    ]
    assert resumed_process.remaining_effect_budget == compiled.max_effects - 1
    assert not n05.rule_available(reviewed_world, resumed, "work", "port")
    fire_id = n05.occurrence("meeting", "fire")
    assert fire_id in {row.id for row in resumed.events}
    fire = next(row for row in resumed.events if row.id == fire_id)
    assert n05.occurrence("meeting") in fire.caused_by_event_ids
    assert get_session(session_id)["world_state"] == resumed
