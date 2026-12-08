"""NPL3-03 first advanced vertical slice: real movement and private trial receipts."""
import pytest
from app.schemas import StateDelta, WorldLocation, WorldState
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.npl3_mechanism import configs, cursor_for
from app.repositories.sessions import create_session, get_session
from test_npl3_effects import world_case, bundle, configure, use, credit, mods, modifier
from test_npl3_mechanism import configuration, OPENING, SCOPE, balance
from test_local_npc_behavior import offline


def action(kind, target):
    return {"kind": kind, "target_id": target}


def receipt(state):
    return next(event for event in reversed(state.events) if event.id.startswith("npl3-")
                and event.turn_index == state.turn_index)


def movement_case():
    world, _ = world_case()
    world.world_bible.locations.append(WorldLocation(id="garden", name="花园", description="测试地点"))
    state = create_initial_world_state(world)
    # Explore by the existing accepted F3 location path, not a fabricated asset.
    for location in ("garden", "port"):
        accepted = StateTransitionService.apply_with_outcome(world, state,
            StateDelta(time_advance_minutes=0, current_location_id=location),
            state.turn_index + 1, player_action="移动")
        assert accepted.status == "accepted"
        state = accepted.state
        assert state.current_location_id == location
    return world, state


def test_teleport_real_location_and_atomic_rejection():
    world, state = movement_case()
    state = configure(world, state, "go", bundle(effects=[action("teleport", "garden")]))
    before = state.model_copy(deep=True)
    after, view = use(world, state, "go")
    assert view and after.current_location_id == "garden"
    assert after.minute_of_day == before.minute_of_day and after.day_index == before.day_index
    assert after.entity_attributes == before.entity_attributes
    assert before.current_location_id == "port"
    assert receipt(after).known_by_character_ids == ["hero"]
    assert "传送至花园" in receipt(after).summary
    assert migrate_world_state(world, after.model_dump(mode="json"))[0] == after
    unchanged, view = use(world, after, "go")
    assert unchanged == after and view is None
    bad = configure(world, after, "atomic", bundle(
        effects=[action("teleport", "port"), credit("skill", 1000)]))
    unchanged, view = use(world, bad, "atomic")
    assert unchanged == bad and view is None and unchanged.current_location_id == "garden"


def test_unexplored_or_unknown_destination_does_not_grant_entry():
    world, _ = movement_case()
    state = create_initial_world_state(world)
    state = configure(world, state, "go", bundle(effects=[action("teleport", "garden")]))
    unchanged, view = use(world, state, "go")
    assert view is None and unchanged == state
    invalid, view = StateTransitionService.apply_npl3_command(world, state,
        configuration("bad", bundle(effects=[action("teleport", "missing")])), scope=SCOPE)
    assert view is None and invalid == state
    invalid, view = StateTransitionService.apply_npl3_command(world, state,
        configuration("extra", bundle(effects=[{"kind":"teleport","target_id":"garden",
                                                "amount":{"op":"const","value":1}}])), scope=SCOPE)
    assert view is None and invalid == state


@pytest.mark.parametrize("saved", [False, True])
def test_actual_http_forecast_uses_effective_solver_without_settling(offline, saved):
    world, state = world_case()
    # A real modifier changes the actual ordinary action to +3 skill.
    if saved:
        sid = create_session(world, OPENING)["session_id"]
        state = get_session(sid)["world_state"]
        endpoint = f"/api/sessions/{sid}/turns"
    else:
        endpoint = "/api/game/turn"

    def call(state, text):
        body = {"player_action": text, "director_preference": "no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"), world_state=state.model_dump(mode="json"))
        response = offline.post(endpoint, json=body)
        assert response.status_code == 200, response.text
        return WorldState.model_validate(response.json()["world_state"])

    state = call(state, configuration("boost", mods(modifier("success_effects.0.value", "add", 2))))
    state = call(state, configuration("future", bundle(effects=[action("forecast_rule", "train")])))
    prior = state.model_copy(deep=True)
    after = call(state, "机制 live-future 使用")
    assert after.entity_attributes == prior.entity_attributes
    assert after.inventory == prior.inventory and after.minute_of_day == prior.minute_of_day
    assert "技能+3" in receipt(after).summary and "100%" in receipt(after).summary
    assert receipt(after).known_by_character_ids == ["hero"]
    if saved:
        assert get_session(sid)["world_state"] == after


def test_inspect_only_real_visible_information():
    world, state = world_case()
    actor = next(actor for actor in world.world_bible.characters if actor.id == "hero")
    actor.appearance = "可见衣着"
    actor.secret = "不得泄漏的私密事实"
    state = configure(world, state, "inspect", bundle(effects=[action("inspect_actor", "hero")]))
    after, view = use(world, state, "inspect")
    assert view and "可见衣着" in receipt(after).summary
    assert "不得泄漏" not in receipt(after).summary
    known = next(event for event in after.events if "hero" in event.known_by_character_ids)
    state = configure(world, after, "known", bundle(effects=[action("inspect_event", known.id)]))
    after, view = use(world, state, "known")
    assert view and "已知事实" in receipt(after).summary
    state = configure(world, after, "missing", bundle(effects=[action("inspect_event", "absent")]))
    unchanged, view = use(world, state, "missing")
    assert unchanged == state and view is None
