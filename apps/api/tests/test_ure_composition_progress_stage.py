"""URE 2.0 U10 composition with the real U06 progress solver.

ADR-URE2-015 requires U06 to be usable as a composition node. U06 owns a durable
checkpoint document, which a parallel merge cannot combine, so a shared-group
progress stage must be refused rather than silently dropped.

The fixture is the real reviewed U06 runtime: one settlement writes the reviewed
output attribute, debits the reviewed input, and advances the reviewed interval.
"""
import pytest

from app.services.ure_composition import (
    COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
)
from app.services.ure_composition_states import compose_states
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_math import Quantity
from app.services.ure_progress_checkpoint import decode_checkpoints
from app.services.ure_progress_runtime import FIXED_RATE

from test_ure_progress_runtime import context


SCOPE = ("saved", "synthetic-composition")
# The real settlement writes both the progress output and its reviewed input.
DECLARED = ("project_progress", "material")


def node(node_id, operation, minutes=6, writes=DECLARED, repeat=1):
    return RecipeNode(node_id, operation, minutes, StageWrites(tuple(writes)), repeat)


def graph(nodes, edges=()):
    return RecipeGraph(COMPOSITION_VERSION, "progress-recipe", tuple(nodes),
                       tuple(edges), 720)


def progress_inputs():
    world, state, request, proposal, _ = context(policy=FIXED_RATE)
    return world, state, (request, proposal, SCOPE)


def evolution_on(attribute, current=10, upper=100, rate=5, minutes=5):
    return (EvolutionRequest(
        f"{attribute}:character:lyra", Quantity(current, 1, "point"),
        Quantity(0, 1, "point"), Quantity(upper, 1, "point"),
        Quantity(rate, 1, "point"), "increase", minutes, 0, 1, 1),
        "character:lyra", attribute)


def test_progress_stage_settles_and_writes_the_checkpoint():
    world, state, request = progress_inputs()
    g = graph([node("work", "progress")])
    composed = compose_states(g, state, {"work": request}, world=world)
    assert composed.stopped is False
    final = composed.candidate_state
    assert final.entity_attributes["character:lyra"]["project_progress"] == 8
    assert final.entity_attributes["character:lyra"]["material"] == 84
    # A real U06 settlement carries a durable checkpoint document.
    records = decode_checkpoints(
        final.ure_progress_checkpoints_json, world_id=world.id, scope=SCOPE)
    assert len(records) == 1
    assert records[0].progress_witness == 8


def test_progress_stage_reports_its_elapsed_interval():
    world, state, request = progress_inputs()
    g = graph([node("work", "progress")])
    composed = compose_states(g, state, {"work": request}, world=world)
    assert composed.lineage[0][1] == "progress:2:8"


def test_progress_stage_is_refused_inside_a_parallel_group():
    """A checkpoint document cannot be merged from two peers."""
    world, state, request = progress_inputs()
    g = graph([node("work", "progress"),
               node("grow", "evolution", 5, ("energy",))])
    # Neither node depends on the other, so they form one parallel group.
    with pytest.raises(ValueError, match="checkpoint field"):
        compose_states(g, state, {
            "work": request,
            "grow": evolution_on("energy"),
        }, world=world)


def test_a_sequential_world_stage_after_progress_is_allowed():
    """A sequential stage may follow a checkpoint change; only peers may not."""
    world, state, request = progress_inputs()
    g = graph([node("work", "progress"),
               node("grow", "evolution", 5, ("energy",))],
              [("work", "grow")])
    composed = compose_states(g, state, {
        "work": request,
        "grow": evolution_on("energy"),
    }, world=world)
    assert composed.stopped is False
    assert [item[0] for item in composed.lineage] == ["work", "grow"]
    # The progress checkpoint survived the later sequential stage.
    assert composed.candidate_state.ure_progress_checkpoints_json


def test_progress_stage_does_not_mutate_the_authoritative_state():
    world, state, request = progress_inputs()
    snapshot = state.model_dump(mode="json")
    g = graph([node("work", "progress")])
    compose_states(g, state, {"work": request}, world=world)
    assert state.model_dump(mode="json") == snapshot


def test_progress_stage_refuses_a_nonzero_legacy_save():
    """U06 declines a legacy Work-v1 save; a declared node cannot become a no-op.

    This is a lawful business refusal, not a malformed recipe, so the atomic
    policy rolls the whole recipe back and reports why.
    """
    world, state, request = progress_inputs()
    state.entity_attributes["character:lyra"]["project_progress"] = 5
    g = graph([node("work", "progress")])
    composed = compose_states(g, state, {"work": request}, world=world)
    assert composed.stopped is True
    assert "legacy Work-v1" in composed.stop_reason
    # Nothing was written: the legacy value is untouched.
    assert composed.candidate_state.entity_attributes["character:lyra"]["project_progress"] == 5
    assert composed.lineage == ()


def test_progress_stage_advances_the_durable_checkpoint():
    """A productive node must move the stored checkpoint, not just the attribute."""
    world, state, request = progress_inputs()
    before = decode_checkpoints(
        state.ure_progress_checkpoints_json, world_id=world.id, scope=SCOPE)
    g = graph([node("work", "progress")])
    composed = compose_states(g, state, {"work": request}, world=world)
    after = decode_checkpoints(
        composed.candidate_state.ure_progress_checkpoints_json,
        world_id=world.id, scope=SCOPE)
    assert before == ()
    assert len(after) == 1
    assert after[0].progress_witness == 8
    assert after[0].last_attempt_id == request[0].action_id


def test_progress_stage_is_independently_recomputed(monkeypatch):
    """A solver that disagrees with itself must not reach the composition.

    The adapter recomputes the settlement from the same inputs; a disagreement in
    the write set or the interval is a hard failure, not a partial result.
    """
    from app.services import ure_composition_adapters as adapters
    from app.services.ure_progress_saved_consumer import (
        prepare_saved_progress_candidate,
    )

    world, state, request = progress_inputs()
    calls = {"n": 0}
    original = prepare_saved_progress_candidate

    def drifting(world, state, request, proposal, *, scope):
        result = original(world, state, request, proposal, scope=scope)
        calls["n"] += 1
        if calls["n"] == 2 and result is not None:
            # Second call (the recomputation) reports a different interval.
            return type(result)(result.state, result.status,
                                result.elapsed_minutes + 1, result.writes)
        return result

    monkeypatch.setattr(
        "app.services.ure_progress_saved_consumer.prepare_saved_progress_candidate",
        drifting)
    with pytest.raises(ValueError, match="independent verification"):
        adapters.settle_progress_stage(world, state, request)
    assert calls["n"] == 2
