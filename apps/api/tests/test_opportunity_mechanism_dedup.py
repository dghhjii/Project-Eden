"""E04/E07: real opening decisions, not a diagnostic novelty score."""
from copy import deepcopy

import pytest

from app.domain.actions import ActionProposal, OpportunityOpenPayload
from app.domain.entities import EntityRef
from app.repositories.sessions import get_session
from app.schemas import WorldState
from app.services.opportunity_rules import (
    CONFIG, STATE, config_for, event_id, open_legal, read_record, snapshot_digest,
)
from app.services.state_transition import StateTransitionService, migrate_world_state
from test_director_competition import setup, credit
from test_director_decline import DECLINE, REFUSE, choices, component, response
from test_director_obstruction import fake_api, opened_ids
from test_director_opportunities import both, LABEL, RULE
from test_f6_exit_matrix import seed
from test_local_npc_behavior import offline

ALIAS = "z-alias"
ALIAS_LABEL = "参加另一个活动"
OTHER = "zz-distinct"
OTHER_LABEL = "领取额外积分"


def add_definition(world, key=ALIAS, label=ALIAS_LABEL):
    source = next(e for e in world.world_bible.entities if e.ref == EntityRef(kind="opportunity", id="slot"))
    item = source.model_copy(update={"ref": EntityRef(kind="opportunity", id=key),
                                     "name": "完全不同的名称 " + key}, deep=True)
    world.world_bible.entities.insert(0, item)
    world.world_bible.mechanics["actions"]["opportunity_" + key] = deepcopy(
        world.world_bible.mechanics["actions"][RULE])
    world.world_bible.mechanics["actions"]["opportunity_" + key]["label"] = label
    return item.components[CONFIG]


def opt_in_refusal(world, version):
    item = next(e for e in world.world_bible.entities if e.ref.id == "slot" and e.ref.kind == "opportunity")
    item.components[CONFIG].schema_version = version
    world.world_bible.mechanics["actions"][DECLINE] = {
        "label": REFUSE, "success_percent": 100, "minutes": 0,
    }


def add_refusal_alias(world):
    world.world_bible.mechanics["actions"]["decline_opportunity_" + ALIAS] = {
        "label": "不参加另一个活动", "success_percent": 100, "minutes": 0,
    }


def opened(offline, monkeypatch, world, initial, expected="slot"):
    fake, calls = fake_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    # Keep this mechanism-dedup test independent of N12's balanced ranking:
    # the original slot is competitive, while a V1 alias is a routine offer.
    # Epic style deliberately ranks the competitive slot first.
    result = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open",
                  director_style="epic")
    assert opened_ids(result["world_state"]) == [expected]
    assert choices(result)["director-opportunity-" + expected] == (LABEL if expected == "slot" else ALIAS_LABEL)
    return result["world_state"], sid, fake, calls


def exact_proposal(world, state, key):
    item, spec, _ = config_for(world, key)
    occurrence = event_id(key, state.turn_index)
    return ActionProposal(
        action_id=occurrence, proposal_id=occurrence, action_kind="system.opportunity_open",
        target_refs=[item.ref], location_ref=EntityRef(kind="location", id=spec.location_id),
        payload=OpportunityOpenPayload(opportunity_id=key, base_digest=snapshot_digest(state)),
    )


@pytest.mark.parametrize("variant,duplicate", [
    ("same", True), ("delayed", True), ("irrelevant_target_flag", True),
    ("reward", False), ("goal", False), ("duration", False),
    ("npc_reward", False), ("policy", False), ("reward_attribute", False),
])
def test_actual_expiry_then_equivalent_or_distinct_opening(offline, monkeypatch, variant, duplicate):
    world, initial = setup(preference=10)
    alias = add_definition(world)
    actions = world.world_bible.mechanics["actions"]
    if variant == "delayed":
        alias.data["not_before_turn"] = 7
    elif variant == "irrelevant_target_flag":
        actions["opportunity_" + ALIAS]["distinct_target"] = False
    elif variant == "reward":
        actions["opportunity_" + ALIAS]["success_effects"][0]["value"] = 2
    elif variant == "goal":
        alias.data["goal_id"] = "g2"
    elif variant == "duration":
        alias.data["duration_minutes"] = 180
    elif variant == "npc_reward":
        alias.data["npc_reward_amount"] = 3
    elif variant == "policy":
        alias.schema_version = 1
        for key in ("capacity", "npc_reward_attribute", "npc_reward_amount"):
            alias.data.pop(key)
    elif variant == "reward_attribute":
        world.world_bible.mechanics["attributes"]["token"] = deepcopy(
            world.world_bible.mechanics["attributes"]["credit"])
        actions["opportunity_" + ALIAS]["success_effects"][0]["attribute"] = "token"
    # Independently eligible without a prior actual opening, including delayed
    # aliases. Merely configured candidates do not consume a mechanism.
    control = initial.model_copy(update={"turn_index": 7}, deep=True)
    assert open_legal(world, control, ALIAS)
    snapshot, sid, fake, calls = opened(offline, monkeypatch, world, initial)
    response(fake, monkeypatch, {"time_advance_minutes": 120})
    expired = both(offline, world, snapshot, sid, "等待", "expire")
    prior = expired["world_state"]
    assert component(prior)["schema_version"] == 5
    assert not choices(expired)
    later = WorldState.model_validate(prior).model_copy(update={"turn_index": 7}, deep=True)
    before = later.model_dump_json()
    assert open_legal(world, later, ALIAS) is (not duplicate)
    # Bypass the selector with an exact, fresh system proposal: F2/F3 must
    # independently enforce the same actual gate, not trust local ranking.
    candidate, occurrence = StateTransitionService.apply_director_opportunity(
        world, later, exact_proposal(world, later, ALIAS))
    assert later.model_dump_json() == before
    if duplicate:
        assert candidate == later and occurrence is None
    else:
        assert occurrence is not None and occurrence.id == event_id(ALIAS, 7)
    response(fake, monkeypatch, {"time_advance_minutes": 0})
    result = both(offline, world, prior, sid, "我想与在场同伴谈谈近况", "later")
    final = result["world_state"]
    assert final["turn_index"] == 7
    assert (final["day_index"], final["minute_of_day"]) == (3, 110)
    assert final["entity_attributes"] == prior["entity_attributes"]
    assert opened_ids(final) == (["slot"] if duplicate else ["slot", ALIAS])
    assert choices(result) == ({} if duplicate else {"director-opportunity-" + ALIAS: ALIAS_LABEL})
    assert len([e for e in final["events"] if e["id"] == event_id(ALIAS, 7)]) == (0 if duplicate else 1)
    assert fake.calls == [4, 4, 5, 5, 6, 6] and calls == [5, 5, 6, 6, 7, 7]
    restored, _ = migrate_world_state(world, final)
    assert restored.model_dump(mode="json") == final
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "later",
    }).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == final
    if not duplicate:
        claimed = both(offline, world, final, sid, ALIAS_LABEL, "claim-distinct")
        attribute = actions["opportunity_" + ALIAS]["success_effects"][0]["attribute"]
        amount = actions["opportunity_" + ALIAS]["success_effects"][0]["value"]
        assert claimed["world_state"]["entity_attributes"]["character:hero"][attribute] == amount
        assert not choices(claimed)


@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_claimed_legacy_or_shared_record_consumes_only_its_mechanism(offline, monkeypatch, version):
    world, initial = setup(preference=10, version=1 if version < 3 else 3)
    if version in {2, 4}:
        opt_in_refusal(world, version)
    add_definition(world)
    if version in {2, 4}:
        add_refusal_alias(world)
    snapshot, sid, fake, calls = opened(offline, monkeypatch, world, initial)
    claimed = both(offline, world, snapshot, sid, LABEL, "claim")["world_state"]
    assert component(claimed)["schema_version"] == 1 and component(claimed)["data"]["claimed_turn"] == 6
    assert credit(claimed, "hero") == 1
    response(fake, monkeypatch, {"time_advance_minutes": 60})
    result = both(offline, world, claimed, sid, "等待", "after-cooldown")
    assert opened_ids(result["world_state"]) == ["slot"]
    assert not choices(result)
    assert result["world_state"]["entity_attributes"] == claimed["entity_attributes"]
    assert not open_legal(world, WorldState.model_validate(result["world_state"]), ALIAS)
    assert fake.calls == [4, 4, 6, 6] and calls == [5, 5, 6, 6, 7, 7]


def test_unopened_earlier_id_does_not_reserve_mechanism(offline, monkeypatch):
    world, initial = setup(preference=10)
    base = next(e for e in world.world_bible.entities if e.ref.id == "slot")
    base.components[CONFIG].data["not_before_turn"] = 7
    add_definition(world).data["not_before_turn"] = 5
    snapshot, sid, fake, calls = opened(offline, monkeypatch, world, initial, expected=ALIAS)
    response(fake, monkeypatch, {"time_advance_minutes": 120})
    expired = both(offline, world, snapshot, sid, "等待", "expire")["world_state"]
    response(fake, monkeypatch, {"time_advance_minutes": 0})
    result = both(offline, world, expired, sid, "我想与在场同伴谈谈近况", "later")
    assert opened_ids(result["world_state"]) == [ALIAS]
    assert not choices(result)


def test_skip_equivalent_candidate_but_select_distinct_candidate(offline, monkeypatch):
    world, initial = setup(preference=10)
    add_definition(world)
    add_definition(world, OTHER, OTHER_LABEL)
    world.world_bible.mechanics["actions"]["opportunity_" + OTHER]["success_effects"][0]["value"] = 2
    snapshot, sid, fake, calls = opened(offline, monkeypatch, world, initial)
    response(fake, monkeypatch, {"time_advance_minutes": 120})
    expired = both(offline, world, snapshot, sid, "等待", "expire")["world_state"]
    response(fake, monkeypatch, {"time_advance_minutes": 0})
    result = both(offline, world, expired, sid, "我想与在场同伴谈谈近况", "later")
    assert opened_ids(result["world_state"]) == ["slot", OTHER]
    assert choices(result) == {"director-opportunity-" + OTHER: OTHER_LABEL}


@pytest.mark.parametrize("version", [2, 4])
def test_refusal_and_waiver_expiry_cannot_be_repackaged_as_equivalent_slot(offline, monkeypatch, version):
    world, initial = setup(preference=10, version=1 if version == 2 else 3)
    opt_in_refusal(world, version)
    add_definition(world)
    add_refusal_alias(world)
    snapshot, sid, fake, calls = opened(offline, monkeypatch, world, initial)
    refused = both(offline, world, snapshot, sid, REFUSE, "refuse")["world_state"]
    assert component(refused)["schema_version"] == version
    response(fake, monkeypatch, {"time_advance_minutes": 120})
    waited = both(offline, world, refused, sid, "等待", "wait")["world_state"]
    if version == 4:
        assert component(waited)["schema_version"] == 5
        assert component(waited)["data"]["player_declined_turn"] == 6
    response(fake, monkeypatch, {"time_advance_minutes": 0})
    result = both(offline, world, waited, sid, "我想与在场同伴谈谈近况", "later")
    assert opened_ids(result["world_state"]) == ["slot"]
    assert not choices(result)
    assert result["world_state"]["entity_attributes"] == snapshot["entity_attributes"]
    record = read_record(world, WorldState.model_validate(result["world_state"]), "slot", config_for(world, "slot")[1])
    assert record.claimed_turn is None
