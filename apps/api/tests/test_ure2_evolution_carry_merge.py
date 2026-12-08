"""URE 2.0 U10: U09 carry tables merge in parallel groups too.

Parallel merging supported U06 checkpoints but refused U09 carries. There was no
principled reason: the U09 document is a table keyed by "owner|attribute", so two
peers advancing different attributes can be united exactly as U06 records can. The
asymmetry was an artefact of implementation order, and refusing it meant two
independent evolution stages could not run side by side.

These tests pin the merge law and its conflict case.
"""
import json

import pytest

from app.schemas import WorldState
from app.services.ure_composition_states import (
    _assert_parallel_mergeable, _merge_checkpoints,
)
from app.services.ure_evolution_checkpoint import CARRY_KEY, read_carry


def _document(entries):
    return json.dumps({CARRY_KEY: entries}, sort_keys=True, separators=(",", ":"))


def _world():
    from test_source_claim_integrity import fixture
    world, _ = fixture()
    return world


def test_a_single_peer_carry_is_carried_through():
    payload = _document({"character:hero|skill": {"carry": 7, "carry_scale": 10}})
    merged = _merge_checkpoints("ure_evolution_checkpoints_json", _world(),
                                ("saved", "s"), None, [payload])
    assert json.loads(merged)[CARRY_KEY] == {
        "character:hero|skill": {"carry": 7, "carry_scale": 10}}


def test_two_peers_advancing_different_attributes_are_united():
    first = _document({"character:hero|skill": {"carry": 7, "carry_scale": 10}})
    second = _document({"character:hero|focus": {"carry": 3, "carry_scale": 10}})
    merged = _merge_checkpoints("ure_evolution_checkpoints_json", _world(),
                                ("saved", "s"), None, [first, second])
    entries = json.loads(merged)[CARRY_KEY]
    assert set(entries) == {"character:hero|skill", "character:hero|focus"}
    assert entries["character:hero|skill"]["carry"] == 7
    assert entries["character:hero|focus"]["carry"] == 3


def test_the_base_table_is_preserved_when_peers_contribute_more():
    base = _document({"character:hero|skill": {"carry": 1, "carry_scale": 10}})
    peer = _document({"character:mira|skill": {"carry": 5, "carry_scale": 10}})
    merged = _merge_checkpoints("ure_evolution_checkpoints_json", _world(),
                                ("saved", "s"), base, [peer])
    entries = json.loads(merged)[CARRY_KEY]
    assert set(entries) == {"character:hero|skill", "character:mira|skill"}


def test_two_peers_disagreeing_about_one_carry_is_refused():
    first = _document({"character:hero|skill": {"carry": 7, "carry_scale": 10}})
    second = _document({"character:hero|skill": {"carry": 2, "carry_scale": 10}})
    with pytest.raises(ValueError, match="evolution carry"):
        _merge_checkpoints("ure_evolution_checkpoints_json", _world(),
                           ("saved", "s"), None, [first, second])


def test_an_empty_merge_yields_no_document():
    assert _merge_checkpoints("ure_evolution_checkpoints_json", _world(),
                              ("saved", "s"), None, []) is None


def test_a_parallel_group_no_longer_refuses_a_u09_only_change():
    """The guard must accept the field it can now merge."""
    before = WorldState(entity_attributes={"character:hero": {"skill": 10}})
    after = before.model_copy(deep=True)
    after.ure_evolution_checkpoints_json = _document(
        {"character:hero|skill": {"carry": 4, "carry_scale": 10}})
    # Should not raise: this field now has a merge law.
    assert _assert_parallel_mergeable(before, after) is None


def test_a_u09_change_still_needs_the_reviewed_world_and_scope():
    before = WorldState(entity_attributes={"character:hero": {"skill": 10}})
    after = before.model_copy(deep=True)
    after.ure_evolution_checkpoints_json = _document(
        {"character:hero|skill": {"carry": 4, "carry_scale": 10}})
    from app.services.ure_composition import CompositionContractError
    with pytest.raises(CompositionContractError):
        _merge_checkpoints("ure_evolution_checkpoints_json", _world(), None,
                           before.ure_evolution_checkpoints_json,
                           [after.ure_evolution_checkpoints_json])
