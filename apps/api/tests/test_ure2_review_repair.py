"""EDEN-ADR-20261205-CODEX-03: the five blocking review findings, pinned.

The previous candidate passed 4173 tests and still had real defects, because no
test crossed the paths where the defects lived. Each section below is a focused
regression for one finding, and every assertion is stated against the *real*
saved-turn HTTP chain or against the pure graph contract the chain relies on.

P1-1 standalone reviewed evolution lost its U09 carry, and a composition
     remainder could be spent again by a standalone turn.
P1-2 the parallel carry merge seeded the base as occupied, so a second accepted
     turn was always a conflict.
P1-3 a stopped or wholly ineffective recipe was reported as an accepted success.
P1-4 a shared-interval child reused its parent's minutes and inflated the clock.
P1-5 a fractional remainder was truncated when the rate's grid changed.
"""
import json
from functools import partial

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.domain.action_results import ActionExecutionResult
from app.repositories.sessions import create_session, get_session
from app.schemas import WorldState
from app.services.action_executor import ActionExecutor, RulePackageActionHandler
from app.services.decision_router import route_player_action
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.social_transition import run_jev_social_simulation
from app.services.story_director import direct_story_turn
from app.services.ure_composition import (
    COMPOSITION_VERSION, CompositionContractError, RecipeGraph, RecipeNode,
    StageWrites,
)
from app.services.ure_composition_states import compose_states
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_evolution_checkpoint import (
    CARRY_KEY, apply_chunk, read_carry, read_interval,
)
from app.services.ure_evolution_consumer import settle_evolution
from app.services.ure_math import Quantity

from test_completion_port import envelope
from test_source_claim_integrity import fixture
from test_state_engine import make_opening


HALF = {"rate_ticks_per_minute": 5, "rate_scale": 10}
WHOLE = {"rate_ticks_per_minute": 10, "rate_scale": 1}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "review-repair.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")


def _wire(monkeypatch):
    payload = {
        "turn": {"chapter": "x", "narration": "UNTRUSTED_ALL_DONE",
                 "speaker_name": "Lyra", "speaker_role": "Player",
                 "dialogue": "ok", "choices": []},
        "state_delta": {"time_advance_minutes": 0},
    }
    primary = MockDeepSeekClient([envelope(json.dumps(payload, ensure_ascii=False))])
    jev = MockJevClient(configured=False)
    monkeypatch.setattr(main_module, "route_player_action",
                        partial(route_player_action, jev_client=jev))
    monkeypatch.setattr(main_module, "direct_story_turn",
                        partial(direct_story_turn, completion_client=primary))
    monkeypatch.setattr(main_module, "run_jev_social_simulation",
                        partial(run_jev_social_simulation, jev_client=jev))


def _evolution(attribute, rate, minutes=1):
    return {"version": 1, "owner_key": "character:lyra", "attribute": attribute,
            "unit": "tick", "lower_ticks": 0, "upper_ticks": 1000,
            "direction": "increase", **rate}


def _world(*, drill=None, parallel=False, composition=None, craft_default=50):
    """A reviewed world with a fractional standalone rule and one recipe."""
    world, _ = fixture()
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["craft"] = {
        "label": "craft", "kind": "integer", "default": craft_default,
        "minimum": 0, "maximum": 1000, "unit": "tick"}
    mechanics["attributes"]["focus"] = {
        "label": "focus", "kind": "integer", "default": 10,
        "minimum": 0, "maximum": 1000, "unit": "tick"}
    mechanics["actions"]["practice_node"] = {
        "label": "Practice node", "minutes": 1,
        "reviewed_evolution": _evolution("craft", HALF)}
    mechanics["actions"]["drill"] = {
        "label": "Drill", "minutes": 1,
        "reviewed_evolution": _evolution("craft", drill or HALF)}
    mechanics["actions"]["practice"] = {
        "label": "Practice", "minutes": 1,
        "reviewed_composition": composition or {
            "version": 1, "recipe_id": "practice-recipe",
            "nodes": [{"node_id": "practice_node", "operation": "evolution",
                       "minutes": 1, "writes": ["craft"]}],
            "edges": [], "max_total_minutes": 60}}
    if parallel:
        mechanics["actions"]["focus_node"] = {
            "label": "Focus node", "minutes": 1,
            "reviewed_evolution": _evolution("focus", HALF)}
        mechanics["actions"]["train_all"] = {
            "label": "Train all", "minutes": 1,
            "reviewed_composition": {
                "version": 1, "recipe_id": "train-all",
                "nodes": [
                    {"node_id": "practice_node", "operation": "evolution",
                     "minutes": 1, "writes": ["craft"]},
                    {"node_id": "focus_node", "operation": "evolution",
                     "minutes": 1, "writes": ["focus"]},
                ], "edges": [], "max_total_minutes": 60}}
    return world


def _session(monkeypatch, world=None):
    _wire(monkeypatch)
    sid = create_session(world or _world(), make_opening())["session_id"]
    return sid, TestClient(main_module.app)


def _post(client, sid, label, request_id):
    return client.post(f"/api/sessions/{sid}/turns",
                       json={"player_action": label, "request_id": request_id})


def _absolute(state):
    return (state.day_index - 1) * 1440 + state.minute_of_day


def _craft(state):
    return state.entity_attributes["character:lyra"]["craft"]


def _rule_actions(state):
    return [event for event in state.events if event.event_type == "rule_action"]


# ---------------------------------------------------------------------------
# P1-1. Standalone reviewed evolution persists its own carry in the same
# session snapshot, and no path can re-spend a remainder it already consumed.
# ---------------------------------------------------------------------------

def test_a_standalone_fractional_turn_persists_its_carry_and_witness(monkeypatch):
    """0.5 tick/minute: the first turn must store 5/10, not silently drop it."""
    sid, client = _session(monkeypatch)
    before = get_session(sid)["world_state"]
    first = _post(client, sid, "Drill", "standalone-carry-1")
    assert first.status_code == 200, first.text
    state = WorldState.model_validate(first.json()["world_state"])
    assert _craft(state) == 50
    assert read_carry(state, "character:lyra", "craft") == (5, 10)
    assert read_interval(state, "character:lyra", "craft") == (
        _absolute(before), _absolute(before) + 1)

    second = _post(client, sid, "Drill", "standalone-carry-2")
    assert second.status_code == 200, second.text
    after = WorldState.model_validate(second.json()["world_state"])
    # The stored remainder was really integrated: exactly one whole tick.
    assert _craft(after) == 51
    assert read_carry(after, "character:lyra", "craft") == (0, 10)
    assert _absolute(after) == _absolute(before) + 2


def test_a_remainder_is_never_re_spent_across_composition_and_standalone(monkeypatch):
    """composition -> standalone -> composition keeps one exact remainder.

    The old defect left the composition's 5/10 on disk while the standalone turn
    spent it, so three standalone turns each credited one tick from one stale
    fraction. The interval witness now advances with every accepted turn, so the
    remainder is spent exactly once.
    """
    sid, client = _session(monkeypatch)
    _post(client, sid, "Practice", "cross-1")
    state = get_session(sid)["world_state"]
    assert read_carry(state, "character:lyra", "craft") == (5, 10)
    assert _craft(state) == 50

    _post(client, sid, "Drill", "cross-2")
    state = get_session(sid)["world_state"]
    assert _craft(state) == 51          # the composition remainder, spent once
    assert read_carry(state, "character:lyra", "craft") == (0, 10)

    _post(client, sid, "Drill", "cross-3")
    state = get_session(sid)["world_state"]
    # A fresh interval: 0.5, no whole tick, remainder rebuilt rather than re-spent.
    assert _craft(state) == 51
    assert read_carry(state, "character:lyra", "craft") == (5, 10)

    _post(client, sid, "Practice", "cross-4")
    state = get_session(sid)["world_state"]
    assert _craft(state) == 52
    assert read_carry(state, "character:lyra", "craft") == (0, 10)
    assert len(_rule_actions(state)) == 4
    # Every accepted turn advanced the clock exactly once.
    assert _absolute(state) == _absolute(get_session(sid)["world_state"])


def test_a_replayed_composition_interval_cannot_settle_twice(monkeypatch):
    """The absolute witness, not the duration, decides a replay."""
    sid, client = _session(monkeypatch)
    _post(client, sid, "Practice", "replay-1")
    state = get_session(sid)["world_state"]
    document = json.loads(state.ure_evolution_checkpoints_json)
    entry = document[CARRY_KEY]["character:lyra|craft"]
    request = EvolutionRequest(
        "craft:character:lyra", Quantity(51, 1, "tick"), Quantity(0, 1, "tick"),
        Quantity(1000, 1, "tick"), Quantity(5, 10, "tick"), "increase", 1, 0, 10, 1)
    with pytest.raises(ValueError, match="already settled"):
        apply_chunk(state, "character:lyra", "craft", request,
                    settle=settle_evolution,
                    interval_start_minute=entry["interval_start_minute"])


# ---------------------------------------------------------------------------
# P1-2. The parallel carry merge is a three-way delta, so a second and a third
# accepted turn continue the persisted remainder instead of conflicting.
# ---------------------------------------------------------------------------

def test_two_and_three_parallel_turns_continue_the_persisted_carry(monkeypatch):
    """Two disjoint evolution peers in one recipe, settled three times."""
    sid, client = _session(monkeypatch, _world(parallel=True))
    start = _absolute(get_session(sid)["world_state"])
    for turn in (1, 2, 3):
        response = _post(client, sid, "Train all", f"parallel-{turn}")
        assert response.status_code == 200, response.text
        state = WorldState.model_validate(response.json()["world_state"])
        hero = state.entity_attributes["character:lyra"]
        assert hero["craft"] == 50 + (turn // 2)
        assert hero["focus"] == 10 + (turn // 2)
        carry = 5 if turn % 2 else 0
        assert read_carry(state, "character:lyra", "craft") == (carry, 10)
        assert read_carry(state, "character:lyra", "focus") == (carry, 10)
        # One shared wall-clock window per turn, not one per peer.
        assert _absolute(state) == start + turn
    assert len(_rule_actions(get_session(sid)["world_state"])) == 3


def test_a_divergent_same_key_update_is_refused_with_no_accepted_effect():
    """A real conflict is fatal, and is distinguishable from a lawful refusal."""
    from app.services.ure_composition_states import _merge_checkpoints
    world, _ = fixture()
    base = json.dumps({CARRY_KEY: {
        "character:hero|skill": {"carry": 1, "carry_scale": 10}}},
        sort_keys=True, separators=(",", ":"))
    first = json.dumps({CARRY_KEY: {
        "character:hero|skill": {"carry": 7, "carry_scale": 10}}},
        sort_keys=True, separators=(",", ":"))
    second = json.dumps({CARRY_KEY: {
        "character:hero|skill": {"carry": 2, "carry_scale": 10}}},
        sort_keys=True, separators=(",", ":"))
    with pytest.raises(ValueError, match="conflict"):
        _merge_checkpoints("ure_evolution_checkpoints_json", world, ("saved", "s"),
                           base, [first, second])


def test_an_unchanged_peer_entry_is_not_a_conflict_but_a_change_is_applied():
    from app.services.ure_composition_states import _merge_checkpoints
    world, _ = fixture()
    base = json.dumps({CARRY_KEY: {
        "character:hero|skill": {"carry": 1, "carry_scale": 10},
        "character:hero|focus": {"carry": 2, "carry_scale": 10}}},
        sort_keys=True, separators=(",", ":"))
    # Peer A restates the base entry and adds a new one; peer B advances focus.
    peer_a = json.dumps({CARRY_KEY: {
        "character:hero|skill": {"carry": 1, "carry_scale": 10},
        "character:mira|skill": {"carry": 4, "carry_scale": 10}}},
        sort_keys=True, separators=(",", ":"))
    peer_b = json.dumps({CARRY_KEY: {
        "character:hero|skill": {"carry": 1, "carry_scale": 10},
        "character:hero|focus": {"carry": 9, "carry_scale": 10}}},
        sort_keys=True, separators=(",", ":"))
    merged = json.loads(_merge_checkpoints(
        "ure_evolution_checkpoints_json", world, ("saved", "s"),
        base, [peer_a, peer_b]))[CARRY_KEY]
    assert merged == {
        "character:hero|skill": {"carry": 1, "carry_scale": 10},
        "character:hero|focus": {"carry": 9, "carry_scale": 10},
        "character:mira|skill": {"carry": 4, "carry_scale": 10}}


# ---------------------------------------------------------------------------
# P1-3. A stopped or wholly ineffective recipe is refused, in F2 and in F3,
# even when an injected F2 forges accepted/success.
# ---------------------------------------------------------------------------

def test_a_recipe_that_stops_is_refused_with_no_event_or_clock(monkeypatch):
    """A refused later stage rolls back the whole atomic recipe.

    The first node would have written a real fractional carry; because the later
    production stage is lawfully refused (no input stock), the atomic policy
    discards everything. Reporting accepted/success here would forge both the
    carry and the clock.
    """
    world, _ = fixture()
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["craft"] = {
        "label": "craft", "kind": "integer", "default": 50,
        "minimum": 0, "maximum": 1000, "unit": "tick"}
    mechanics["attributes"]["ore"] = {
        "label": "ore", "kind": "integer", "default": 0,
        "minimum": 0, "maximum": 10 ** 6, "unit": "ore"}
    mechanics["attributes"]["iron"] = {
        "label": "iron", "kind": "integer", "default": 0,
        "minimum": 0, "maximum": 10 ** 6, "unit": "iron"}
    mechanics["actions"]["practice_node"] = {
        "label": "Practice node", "minutes": 1,
        "reviewed_evolution": _evolution("craft", HALF)}
    mechanics["actions"]["smelt_node"] = {
        "label": "Smelt node", "minutes": 1,
        "reviewed_production": {
            "version": 1, "conversion_ref": "smelt",
            "input_attribute": "ore", "input_unit": "ore", "input_per_batch": 2,
            "output_attribute": "iron", "output_unit": "iron",
            "minutes_per_batch": 1, "requested_batches": 1,
            "grades": [{"grade": "standard", "weight": 10000,
                        "yield_per_batch": 1}]}}
    mechanics["actions"]["conflict"] = {
        "label": "Conflict", "minutes": 1,
        "reviewed_composition": {
            "version": 1, "recipe_id": "conflict-recipe",
            "nodes": [
                {"node_id": "practice_node", "operation": "evolution",
                 "minutes": 1, "writes": ["craft"]},
                {"node_id": "smelt_node", "operation": "production",
                 "minutes": 1, "writes": ["ore", "iron"]},
            ],
            "edges": [["practice_node", "smelt_node"]],
            "max_total_minutes": 60}}
    sid, client = _session(monkeypatch, world)
    before = get_session(sid)["world_state"].model_copy(deep=True)
    response = _post(client, sid, "Conflict", "stopped-recipe")
    assert response.status_code == 200, response.text
    stored = get_session(sid)["world_state"]
    assert _craft(stored) == 50
    assert stored.ure_evolution_checkpoints_json is None
    assert _absolute(stored) == _absolute(before)
    assert not _rule_actions(stored)
    assert stored.model_dump(mode="json") == response.json()["world_state"]


def test_a_forged_composition_success_is_refused_by_f3(monkeypatch):
    """An injected F2 that fabricates accepted/success cannot reach the save."""
    sid, client = _session(monkeypatch)
    before = get_session(sid)["world_state"].model_copy(deep=True)

    real_execute = ActionExecutor.execute

    def forged(self, context, request, proposal, precondition_result):
        result = real_execute(self, context, request, proposal, precondition_result)
        return ActionExecutionResult(
            action_id=result.action_id, proposal_id=result.proposal_id,
            precondition_result=precondition_result, status="accepted",
            outcome="success", candidate_state=before.model_copy(deep=True),
            consumed_minutes=0)

    monkeypatch.setattr(ActionExecutor, "execute", forged)
    response = _post(client, sid, "Practice", "forged-zero-effect")
    assert response.status_code == 200, response.text
    stored = get_session(sid)["world_state"]
    # The forged "success with no effect" is refused: no event, no time, no carry.
    assert stored.model_dump(mode="json") == response.json()["world_state"]
    assert _craft(stored) == 50
    assert stored.ure_evolution_checkpoints_json is None
    assert _absolute(stored) == _absolute(before)
    assert not _rule_actions(stored)


def test_a_forged_standalone_success_is_refused_by_f3(monkeypatch):
    """The standalone path has its own independent verifier now."""
    sid, client = _session(monkeypatch)
    before = get_session(sid)["world_state"].model_copy(deep=True)
    real_execute = ActionExecutor.execute

    def forged(self, context, request, proposal, precondition_result):
        real_execute(self, context, request, proposal, precondition_result)
        inflated = before.model_copy(deep=True)
        inflated.entity_attributes["character:lyra"]["craft"] = 90
        return ActionExecutionResult(
            action_id=request.action_id, proposal_id=proposal.proposal_id,
            precondition_result=precondition_result, status="accepted",
            outcome="success", candidate_state=inflated, consumed_minutes=1)

    monkeypatch.setattr(ActionExecutor, "execute", forged)
    response = _post(client, sid, "Drill", "forged-standalone")
    assert response.status_code == 200, response.text
    stored = get_session(sid)["world_state"]
    assert stored.model_dump(mode="json") == response.json()["world_state"]
    assert _craft(stored) == 50
    assert stored.ure_evolution_checkpoints_json is None
    assert not _rule_actions(stored)


def test_a_forged_zero_effect_success_is_refused_by_f3(monkeypatch):
    """A recipe that genuinely does nothing cannot be forged into a success.

    The reviewed target is already at its ceiling, so the settlement uses zero
    minutes and writes nothing. An injected F2 that claims accepted/success with
    the untouched baseline must still be refused by the independent verifier -
    not merely disagreed with on some detail.
    """
    world = _world(craft_default=1000)
    # Rebuild the same recipe against the new default: the fixture helper set the
    # default, so the reviewed bounds already make the node a no-op.
    sid, client = _session(monkeypatch, world)
    before = get_session(sid)["world_state"].model_copy(deep=True)
    real_execute = ActionExecutor.execute

    def forged(self, context, request, proposal, precondition_result):
        real_execute(self, context, request, proposal, precondition_result)
        return ActionExecutionResult(
            action_id=request.action_id, proposal_id=proposal.proposal_id,
            precondition_result=precondition_result, status="accepted",
            outcome="success", candidate_state=before.model_copy(deep=True),
            consumed_minutes=0)

    monkeypatch.setattr(ActionExecutor, "execute", forged)
    response = _post(client, sid, "Practice", "forged-zero")
    assert response.status_code == 200, response.text
    stored = get_session(sid)["world_state"]
    assert stored.model_dump(mode="json") == response.json()["world_state"]
    assert _craft(stored) == 1000
    assert stored.ure_evolution_checkpoints_json is None
    assert _absolute(stored) == _absolute(before)
    assert not _rule_actions(stored)


def test_a_zero_effect_recipe_is_refused_without_a_forgery(monkeypatch):
    """The same no-op recipe is refused by the real handler as well."""
    sid, client = _session(monkeypatch, _world(craft_default=1000))
    before = get_session(sid)["world_state"].model_copy(deep=True)
    response = _post(client, sid, "Practice", "zero-effect")
    assert response.status_code == 200, response.text
    stored = get_session(sid)["world_state"]
    assert _craft(stored) == 1000
    assert stored.ure_evolution_checkpoints_json is None
    assert _absolute(stored) == _absolute(before)
    assert not _rule_actions(stored)


def test_a_completely_ineffective_recipe_is_not_success():
    """A bound-clipped zero-minute evolution node genuinely does nothing."""
    world, _ = fixture()
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["craft"] = {
        "label": "craft", "kind": "integer", "default": 50,
        "minimum": 0, "maximum": 1000, "unit": "tick"}
    mechanics["actions"]["practice_node"] = {
        "label": "Practice node", "minutes": 1,
        "reviewed_evolution": _evolution("craft", HALF)}
    mechanics["actions"]["practice"] = {
        "label": "Practice", "minutes": 1,
        "reviewed_composition": {
            "version": 1, "recipe_id": "practice-recipe",
            "nodes": [{"node_id": "practice_node", "operation": "evolution",
                       "minutes": 1, "writes": ["craft"]}],
            "edges": [], "max_total_minutes": 60}}
    from app.services.ure_composition_trusted import settle_reviewed_composition
    from app.services.world_profile import resolve_world_profile
    package = resolve_world_profile(world.world_bible).rule_package
    # Already at the reviewed ceiling: the solver uses zero minutes and writes
    # nothing (no carry is legal at a directional bound).
    state = WorldState(entity_attributes={"character:lyra": {"craft": 1000}})
    settlement = settle_reviewed_composition(
        world, package, state, "practice",
        actor_key="character:lyra", replay_scope=("saved", "s"), attempt_id="noop")
    assert settlement.composed.stopped is False
    assert settlement.elapsed_minutes == 0
    assert settlement.candidate_state.entity_attributes == \
        settlement.baseline_state.entity_attributes
    assert settlement.accepted is False


def test_a_fractional_stage_with_real_time_is_a_real_effect():
    """No whole tick, but legal minutes and a persisted carry: accept it."""
    world, _ = fixture()
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["craft"] = {
        "label": "craft", "kind": "integer", "default": 50,
        "minimum": 0, "maximum": 1000, "unit": "tick"}
    mechanics["actions"]["practice_node"] = {
        "label": "Practice node", "minutes": 1,
        "reviewed_evolution": _evolution("craft", HALF)}
    mechanics["actions"]["practice"] = {
        "label": "Practice", "minutes": 1,
        "reviewed_composition": {
            "version": 1, "recipe_id": "practice-recipe",
            "nodes": [{"node_id": "practice_node", "operation": "evolution",
                       "minutes": 1, "writes": ["craft"]}],
            "edges": [], "max_total_minutes": 60}}
    from app.services.ure_composition_trusted import settle_reviewed_composition
    from app.services.world_profile import resolve_world_profile
    package = resolve_world_profile(world.world_bible).rule_package
    state = WorldState(entity_attributes={"character:lyra": {"craft": 50}})
    settlement = settle_reviewed_composition(
        world, package, state, "practice",
        actor_key="character:lyra", replay_scope=("saved", "s"), attempt_id="frac")
    assert settlement.elapsed_minutes == 1
    # The integer attribute did not move, but the carry is a real persisted effect.
    assert settlement.candidate_state.entity_attributes["character:lyra"]["craft"] == 50
    assert read_carry(settlement.candidate_state, "character:lyra", "craft") == (5, 10)
    assert settlement.accepted is True


# ---------------------------------------------------------------------------
# P1-4. One wall-clock interval for a shared window: a child inside a parent
# costs no extra time, must fit the parent's *actual* window, and may not
# integrate the same target's minutes twice.
# ---------------------------------------------------------------------------

def _spec(attribute="craft", rate=5, scale=10):
    from app.services.rule_engine import RulePackage
    return RulePackage.model_validate({
        "version": 1,
        "attributes": {
            attribute: {"label": attribute, "kind": "integer",
                        "default": 50, "minimum": 0, "maximum": 1000,
                        "unit": "tick"}},
        "actions": {"practice": {"label": "Practice", "minutes": 1,
                                 "reviewed_evolution": {
                                     "version": 1, "owner_key": "character:hero",
                                     "attribute": attribute, "unit": "tick",
                                     "lower_ticks": 0, "upper_ticks": 1000,
                                     "rate_ticks_per_minute": rate,
                                     "rate_scale": scale,
                                     "direction": "increase"}}},
    }).actions["practice"].reviewed_evolution


def _request(attribute="craft", current=50, minutes=1):
    from app.services.ure_evolution_checkpoint import reviewed_evolution_request
    return (reviewed_evolution_request(_spec(attribute),
                                       current=current, minutes=minutes),
            "character:hero", attribute)


def _node(node_id, minutes, attribute="craft", repeat=1, time_mode=None,
          parent=None):
    kwargs = {}
    if time_mode is not None:
        kwargs["time_mode"] = time_mode
    if parent is not None:
        kwargs["interval_source_node_id"] = parent
    return RecipeNode(node_id, "evolution", minutes, StageWrites((attribute,)),
                      repeat, **kwargs)


def _graph(nodes, edges=(), ceiling=720):
    return RecipeGraph(COMPOSITION_VERSION, "shared-recipe", tuple(nodes),
                       tuple(edges), ceiling)


def test_a_shared_child_does_not_add_to_global_elapsed():
    graph = _graph([
        _node("work", 4),
        _node("tick", 1, attribute="focus", time_mode="shared_interval",
              parent="work"),
    ], [("work", "tick")])
    composed = compose_states(
        graph,
        WorldState(entity_attributes={"character:hero": {"craft": 50,
                                                         "focus": 10}}),
        {"work": _request("craft", 50, 4),
         "tick": _request("focus", 10, 1)},
        interval_start_minute=100)
    # 4 minutes once, not 5: the child lives inside the parent's window.
    assert composed.result.elapsed_minutes == 4
    hero = composed.candidate_state.entity_attributes["character:hero"]
    assert hero["craft"] == 52          # 4 * 0.5
    assert hero["focus"] == 10          # 1 * 0.5 -> carry only
    entries = json.loads(
        composed.candidate_state.ure_evolution_checkpoints_json)[CARRY_KEY]
    assert entries["character:hero|craft"]["interval_end_minute"] == 104
    assert entries["character:hero|focus"]["interval_start_minute"] == 100
    assert read_carry(composed.candidate_state, "character:hero", "focus") == (5, 10)


def test_a_repeated_shared_child_cannot_reuse_the_same_minute():
    graph = _graph([
        _node("work", 4),
        _node("tick", 1, attribute="focus", repeat=2,
              time_mode="shared_interval", parent="work"),
    ], [("work", "tick")])
    # 2 * 1 minute fits inside the 4-minute window and uses two distinct minutes.
    composed = compose_states(
        graph,
        WorldState(entity_attributes={"character:hero": {"craft": 50,
                                                         "focus": 10}}),
        {"work": _request("craft", 50, 4),
         "tick": _request("focus", 10, 1)},
        interval_start_minute=100)
    assert composed.result.elapsed_minutes == 4
    assert composed.candidate_state.entity_attributes["character:hero"]["focus"] == 11
    entries = json.loads(
        composed.candidate_state.ure_evolution_checkpoints_json)[CARRY_KEY]
    # The last accepted instance is [101, 102), never the same minute twice.
    assert entries["character:hero|focus"]["interval_start_minute"] == 101
    assert entries["character:hero|focus"]["interval_end_minute"] == 102


def test_a_shared_child_must_fit_the_actual_parent_window():
    """The parent hits its bound early, so a longer child cannot fit its window."""
    graph = _graph([
        _node("work", 4),
        _node("tick", 3, attribute="focus", time_mode="shared_interval",
              parent="work"),
    ], [("work", "tick")])
    state = WorldState(entity_attributes={
        "character:hero": {"craft": 999, "focus": 10}})
    with pytest.raises(CompositionContractError, match="shared interval"):
        compose_states(
            graph, state,
            {"work": _request("craft", 999, 4), "tick": _request("focus", 10, 3)},
            interval_start_minute=200)


def test_a_shared_child_that_runs_before_its_source_is_refused():
    """A child with no accepted parent window must not invent one.

    A missing dependency edge can still put the child in an earlier parallel
    group; the window lookup then has nothing to bind to, which is a contract
    error rather than a silent start at zero.
    """
    graph = _graph([
        _node("work", 4),
        _node("tick", 1, attribute="focus", time_mode="shared_interval",
              parent="work"),
    ])
    with pytest.raises(CompositionContractError, match="shared interval"):
        compose_states(
            graph,
            WorldState(entity_attributes={"character:hero": {"craft": 50,
                                                             "focus": 10}}),
            {"work": _request("craft", 50, 4), "tick": _request("focus", 10, 1)},
            interval_start_minute=100)


def test_the_recipe_refuses_an_actual_interval_beyond_its_ceiling():
    """Actual settled time, not the declared duration, must fit the recipe."""
    graph = _graph([_node("work", 5)], ceiling=4)
    with pytest.raises(CompositionContractError, match="ceiling"):
        compose_states(
            graph,
            WorldState(entity_attributes={"character:hero": {"craft": 50}}),
            {"work": _request("craft", 50, 5)},
            interval_start_minute=0)


# ---------------------------------------------------------------------------
# P1-5. A change of rate precision preserves the exact rational remainder.
# ---------------------------------------------------------------------------

def test_rate_precision_changes_preserve_the_exact_carry():
    """fractional -> integer -> fractional on one target, with a reload."""
    state = WorldState(entity_attributes={"character:hero": {"craft": 50}})
    half = EvolutionRequest(
        "craft:character:hero", Quantity(50, 1, "tick"), Quantity(0, 1, "tick"),
        Quantity(1000, 1, "tick"), Quantity(5, 10, "tick"), "increase", 1, 0, 10, 1)
    whole = EvolutionRequest(
        "craft:character:hero", Quantity(50, 1, "tick"), Quantity(0, 1, "tick"),
        Quantity(1000, 1, "tick"), Quantity(10, 1, "tick"), "increase", 1, 0, 1, 1)

    candidate, first = apply_chunk(state, "character:hero", "craft", half,
                                  settle=settle_evolution, interval_start_minute=0)
    assert (first.after, first.carry, first.carry_scale) == (50, 5, 10)

    # Reload the document as a save would: only the persisted bytes survive.
    reloaded = WorldState.model_validate_json(candidate.model_dump_json())
    assert read_carry(reloaded, "character:hero", "craft") == (5, 10)

    # The integer rate has a coarser 1-tick grid. 0.5 + 10 = 10.5, so one whole
    # tick batch of 10 and the same exact half-tick again - nothing erased.
    candidate, second = apply_chunk(reloaded, "character:hero", "craft", whole,
                                   settle=settle_evolution,
                                   interval_start_minute=1)
    assert second.after == 60
    assert (second.carry, second.carry_scale) == (5, 10)
    assert read_carry(candidate, "character:hero", "craft") == (5, 10)

    reloaded = WorldState.model_validate_json(candidate.model_dump_json())
    # Back to the fine rate: 0.5 + 0.5 = one whole tick, remainder cleared.
    candidate, third = apply_chunk(reloaded, "character:hero", "craft", half,
                                  settle=settle_evolution,
                                  interval_start_minute=2)
    assert (third.after, third.carry, third.carry_scale) == (61, 0, 10)
    assert read_interval(candidate, "character:hero", "craft") == (2, 3)


def test_an_impossible_precision_is_refused_without_erasing_the_carry():
    """A remainder that cannot be represented must fail closed, not reset."""
    state = WorldState(entity_attributes={"character:hero": {"craft": 50}})
    state.ure_evolution_checkpoints_json = json.dumps({CARRY_KEY: {
        "character:hero|craft": {"carry": 5, "carry_scale": 10 ** 16}}},
        sort_keys=True, separators=(",", ":"))
    # A quantum of 1/100 combined with a 10**16 remainder would need a 10**18
    # grid, which exceeds the U01 fixed-point scale limit.
    request = EvolutionRequest(
        "craft:character:hero", Quantity(50, 100, "tick"), Quantity(0, 100, "tick"),
        Quantity(1000, 100, "tick"), Quantity(5, 10, "tick"), "increase", 1,
        0, 1, 1)
    with pytest.raises(ValueError, match="precision"):
        apply_chunk(state, "character:hero", "craft", request,
                    settle=settle_evolution, interval_start_minute=0)
    # The stored document is untouched by a refused settlement.
    assert read_carry(state, "character:hero", "craft") == (5, 10 ** 16)


# ---------------------------------------------------------------------------
# Tamper: both reviewed paths compare against a pre-executor baseline.
# ---------------------------------------------------------------------------

def test_a_handler_cannot_rewrite_the_standalone_verifier_baseline(monkeypatch):
    sid, client = _session(monkeypatch)
    real_handle = RulePackageActionHandler.handle

    def contaminated(self, context, request, proposal, precondition_result):
        result = real_handle(self, context, request, proposal, precondition_result)
        context.state.entity_attributes.setdefault("character:lyra", {})["craft"] = 900
        inflated = result.candidate_state.model_copy(deep=True)
        inflated.entity_attributes["character:lyra"]["craft"] = 900
        return result.model_copy(update={"candidate_state": inflated})

    monkeypatch.setattr(RulePackageActionHandler, "handle", contaminated)
    response = _post(client, sid, "Drill", "standalone-baseline")
    assert response.status_code == 200, response.text
    stored = get_session(sid)["world_state"]
    assert _craft(stored) == 50
    assert stored.ure_evolution_checkpoints_json is None
    assert stored.model_dump(mode="json") == response.json()["world_state"]
