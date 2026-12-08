"""U10 regression: exact chunk accounting and isolated repeated peers.

All inputs are synthetic, no providers and no saved player data.
"""
import pytest

from app.services.ure_composition import CompositionContractError
from app.services.ure_composition_states import ResumeState, compose_states
from app.services.ure_evolution_checkpoint import read_interval
from test_ure_composition_states import graph, node, state, evo_request
from test_ure2_composition_interval import _graph, _node, _request, _state


def _resume(chunk, *, elapsed):
    counts = {}
    for key in chunk.cursor:
        node_id, index = key.rsplit("#", 1)
        counts[node_id] = int(index) + 1
    return ResumeState(
        completed=frozenset(chunk.cursor),
        continuation=tuple(sorted(counts.items())),
        decisions=chunk.branch_decisions,
        skipped=chunk.skipped,
        executed_minutes=elapsed,
        completed_instances=len(chunk.cursor),
    )


def test_paused_repeat_commits_exact_time_cursor_and_effect():
    recipe = _graph([_node("train", minutes=1, repeat=3)], ceiling=3)
    initial = _state()
    requests = {"train": _request()}
    first = compose_states(recipe, initial, requests, interval_start_minute=100,
                           budget_minutes=2)
    assert first.status == "paused"
    assert first.result.elapsed_minutes == 2
    assert first.cursor == ("train#0", "train#1")
    assert len(first.receipts) == 2
    assert first.candidate_state.entity_attributes["character:hero"]["craft"] == 51
    assert read_interval(first.candidate_state, "character:hero", "craft") == (101, 102)
    second = compose_states(
        recipe, first.candidate_state, requests, interval_start_minute=102,
        budget_minutes=2, resume=_resume(first, elapsed=2))
    assert second.status == "completed"
    assert second.result.elapsed_minutes == 1
    assert second.cursor == ("train#0", "train#1", "train#2")
    assert [r.instance for r in second.receipts] == [2]
    assert read_interval(second.candidate_state, "character:hero", "craft") == (102, 103)
    whole = compose_states(recipe, initial, requests, interval_start_minute=100)
    assert second.candidate_state.entity_attributes == whole.candidate_state.entity_attributes
    assert second.candidate_state.ure_evolution_checkpoints_json == whole.candidate_state.ure_evolution_checkpoints_json


def test_cumulative_ceiling_is_not_reset_by_resume():
    recipe = _graph([_node("train", minutes=2, repeat=3)], ceiling=5)
    requests = {"train": _request(minutes=2)}
    first = compose_states(recipe, _state(), requests, interval_start_minute=100,
                           budget_minutes=3)
    assert first.cursor == ("train#0",)
    # The second chunk can tentatively settle one instance but the remaining
    # instance cannot ever fit the reviewed total. Reject the whole new chunk.
    before = first.candidate_state.model_dump(mode="json")
    with pytest.raises(CompositionContractError, match="reviewed ceiling"):
        compose_states(recipe, first.candidate_state, requests,
                       interval_start_minute=102, budget_minutes=2,
                       resume=_resume(first, elapsed=2))
    assert first.candidate_state.model_dump(mode="json") == before


def test_parallel_repetitions_see_their_own_previous_state():
    recipe = graph([
        node("a", "evolution", minutes=5, writes=("stamina",), repeat=3),
        node("b", "evolution", minutes=2, writes=("skill",), repeat=2),
    ])
    result = compose_states(recipe, state(stamina=10, skill=20), {
        "a": evo_request(10, minutes=5, rate=1),
        "b": evo_request(20, attribute="skill", minutes=2, rate=1),
    })
    assert result.candidate_state.entity_attributes["character:hero"] == {
        "stamina": 25, "skill": 24}
    assert result.result.elapsed_minutes == 15
    assert len(result.receipts) == 5


def test_completed_prior_groups_are_not_billed_again():
    recipe = graph([
        node("a", "evolution", minutes=5, writes=("stamina",)),
        node("b", "evolution", minutes=5, writes=("skill",)),
    ], [("a", "b")], max_total=10)
    requests = {"a": evo_request(10, rate=1),
                "b": evo_request(20, attribute="skill", rate=1)}
    first = compose_states(recipe, state(stamina=10, skill=20), requests,
                           budget_minutes=5)
    assert first.cursor == ("a#0",)
    second = compose_states(recipe, first.candidate_state, requests,
                            budget_minutes=5, resume=_resume(first, elapsed=5))
    assert second.result.elapsed_minutes == 5
    assert second.cursor == ("a#0", "b#0")
    assert second.candidate_state.entity_attributes["character:hero"] == {
        "stamina": 15, "skill": 25}


def test_paused_singleton_still_rejects_undeclared_effects():
    recipe = graph([node("a", "evolution", writes=("other",), repeat=2)])
    with pytest.raises(ValueError, match="undeclared keys"):
        compose_states(recipe, state(stamina=10),
                       {"a": evo_request(10, rate=1)}, budget_minutes=5)
