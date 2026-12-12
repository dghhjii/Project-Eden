"""E07 bounded composition: actual saved/ephemeral choice and reload."""
from functools import partial

import pytest

from app import main as main_module
from app.domain.entities import EntityRef
from app.services import external_pair as pair, external_resource_grant as grant, opportunity_rules as op
from app.services.director_opportunities import ranked_opportunity_candidates
from app.services.mock_jev_client import MockJevClient
from app.services.state_transition import StateTransitionService, migrate_world_state
from test_external_pair import prepare as static, final_snapshot, KEY, SLOT
from test_external_resource_grant import ACTION, LABEL, balance, records, accepted_grants
from test_director_opportunities import both, configure_api, LABEL as CLAIM
from test_f6_exit_matrix import seed
from test_director_decline import response
from test_local_npc_behavior import offline


def add_slot(world, key, duration=120, *, reward=1, due=5, mode="optional"):
    original = next(e for e in world.world_bible.entities if e.ref.id == SLOT)
    new = original.model_copy(deep=True, update={"ref": EntityRef(kind="opportunity", id=key),
                                               "name": key})
    new.components[op.CONFIG].data.update(duration_minutes=duration, not_before_turn=due, mode=mode)
    world.world_bible.entities.append(new)
    action = {"label": "领取" + key, "success_percent": 100, "minutes": 0,
              "success_effects": [{"role": "actor", "attribute": "credit", "op": "add", "value": reward}]}
    world.world_bible.mechanics["actions"][op.rule_id(key)] = action


def prepare():
    world, initial = static()
    source = next(e for e in world.world_bible.entities if e.ref.id == KEY).components[grant.CONFIG]
    source.schema_version = 3
    source.data.pop("paired_opportunity_id")
    source.data["paired_opportunity_ids"] = ["slot", "second"]
    add_slot(world, "second", reward=2)
    return world, initial, source


@pytest.mark.parametrize("selection,selected", [("local", "second"), ("pair:supply:slot", "slot"),
    ("pair:supply:second", "second"), ("no_intervention", None), ("pair:supply", None),
    ("open:slot", None), ("grant:supply", None)])
def test_actual_selected_pair_only(offline, monkeypatch, selection, selected):
    world, initial, source = prepare()
    fake, calls = configure_api(monkeypatch, ACTION)
    if selection != "local":
        answer = {"answers": {"director_opportunity": {"choice": selection, "confidence": .95}},
                  "usage": {"input_tokens": 20, "output_tokens": 2}}
        port = MockJevClient([answer, answer])
        monkeypatch.setattr(main_module, "coordinate_turn",
                            partial(main_module.coordinate_turn, director_port=port))
    sid = seed(world, initial)
    first = both(offline, world, initial.model_dump(mode="json"), sid, LABEL, "compose")
    state = first["world_state"]
    assert state["turn_index"] == initial.turn_index + 1
    assert state["minute_of_day"] == initial.minute_of_day
    assert calls == [state["turn_index"]] * 2
    assert balance(state) == (2 if selected else 0)
    assert len(records(state)) == len(accepted_grants(state)) == int(selected is not None)
    actual = [e["ref"]["id"] for e in state["entity_states"] if e["ref"]["kind"] == "opportunity"]
    assert actual == ([selected] if selected else [])
    assert {c["id"] for c in first["turn"]["choices"] if c["id"].startswith("director-opportunity-")} == (
        {"director-opportunity-" + selected} if selected else set())
    if selection != "local":
        assert len(port.calls) == 2
        assert all(set(c.questions["director_opportunity"]["criteria"]) == {
            "pair:supply:slot", "pair:supply:second", "no_intervention"} for c in port.calls)
    if selected:
        response(fake, monkeypatch, ACTION)
        second = both(offline, world, state, sid, LABEL, "consume")
        assert balance(second["world_state"]) == 0
        assert records(second["world_state"]) == records(state)
        assert accepted_grants(second["world_state"]) == accepted_grants(state)
        claimed = both(offline, world, second["world_state"], sid,
                       CLAIM if selected == "slot" else "领取second", "claim-selected")
        assert claimed["world_state"]["entity_attributes"]["character:hero"]["credit"] == (
            1 if selected == "slot" else 2)


def test_bounded_candidates_dedup_compatibility_and_exact_binding():
    world, initial, source = prepare()
    add_slot(world, "duplicate", reward=1)
    add_slot(world, "late", reward=3, due=99)
    add_slot(world, "incompatible", reward=4, mode="no_intervention")
    source.data["paired_opportunity_ids"] = ["slot", "second", "slot", "duplicate",
                                            "late", "incompatible", "absent"]
    final = final_snapshot(world, initial)
    before = final.model_dump_json()
    candidates = pair.proposals_for(world, final)
    assert [p.payload.opportunity_id for p in candidates] == ["duplicate", "second"]
    assert len({p.proposal_id for p in candidates}) == 2
    assert tuple(ranked_opportunity_candidates(world, initial, final, (), frozenset())) == candidates
    assert final.model_dump_json() == before
    chosen = candidates[1]
    assert StateTransitionService.apply_director_external_pair(
        world, final, chosen.model_copy(update={"payload": chosen.payload.model_copy(
            update={"opportunity_id": "slot"})})) == (final, ())
    stale = final.model_copy(deep=True, update={"minute_of_day": final.minute_of_day + 1})
    assert StateTransitionService.apply_director_external_pair(world, stale, chosen) == (stale, ())
    accepted, events = StateTransitionService.apply_director_external_pair(world, final, chosen)
    assert len(events) == 2
    restored, _ = migrate_world_state(world, accepted.model_dump(mode="json"))
    assert restored == accepted
    assert op.claim_available(world, restored, "second")
    assert not op.claim_available(world, restored, "duplicate")
    assert not pair.proposals_for(world, restored)
    assert StateTransitionService.apply_director_external_pair(world, restored, chosen) == (restored, ())
    # Changing the actual selected config cannot turn a prior grant into a new one.
    changed = world.model_copy(deep=True)
    next(e for e in changed.world_bible.entities if e.ref.id == "second").components[
        op.CONFIG].data["duration_minutes"] += 1
    assert not grant.verified_event_ids(changed, restored)
    assert not op.claim_available(changed, restored, "second")
    # Oversized explicit authorization is rejected, not truncated into an action.
    source.data["paired_opportunity_ids"].append("other")
    assert not pair.proposals_for(world, final)
    assert not ranked_opportunity_candidates(world, initial, final, (), frozenset())
    source.data["paired_opportunity_ids"] = []
    assert not ranked_opportunity_candidates(world, initial, final, (), frozenset())


def test_composer_atomic_fault_and_unselected_record_fence(monkeypatch):
    from app.services.action_executor import ExternalPairHandler
    world, initial, _ = prepare()
    final = final_snapshot(world, initial)
    first, second = pair.proposals_for(world, final)
    accepted, events = StateTransitionService.apply_director_external_pair(world, final, second)
    alternative, _ = StateTransitionService.apply_director_external_pair(world, final, first)
    broken = accepted.model_copy(deep=True)
    broken.entity_states += [e for e in alternative.entity_states
                             if e.ref.kind == "opportunity"]
    assert not grant.verified_event_ids(world, broken)
    assert not op.claim_available(world, broken, "slot")
    assert not pair.proposals_for(world, broken)
    actual = ExternalPairHandler.handle
    def fault(self, context, request, proposal, checks):
        result = actual(self, context, request, proposal, checks)
        result.candidate_state.entity_states.pop()
        return result
    monkeypatch.setattr(ExternalPairHandler, "handle", fault)
    assert StateTransitionService.apply_director_external_pair(world, final, second) == (final, ())



def test_composer_opt_out_and_sqlite_atomic_rollback_restore(offline, monkeypatch):
    from fastapi.testclient import TestClient
    from app.database import create_database_backup, get_connection, restore_database_backup
    from app.repositories.sessions import get_session
    from test_f6_exit_matrix import ok

    world, initial, _ = prepare()
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    quiet = {"player_action": "我想与在场同伴谈谈近况", "director_preference": "no_intervention"}
    ep = ok(offline.post("/api/game/turn", json={**quiet, "world": world.model_dump(mode="json"),
                   "world_state": initial.model_dump(mode="json")}))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={**quiet, "request_id": "quiet"}))
    assert ep["world_state"] == saved["world_state"]
    assert balance(saved["world_state"]) == 0 and not records(saved["world_state"])
    before = get_session(sid)
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_composer BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'fixture rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    url = f"/api/sessions/{sid}/turns"
    payload = {"player_action": "我想与在场同伴谈谈近况", "request_id": "compose-rollback"}
    assert client.post(url, json=payload).status_code == 500
    after = get_session(sid)
    for field in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after[field] == before[field]
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_composer")
    result = ok(client.post(url, json=payload))
    state = result["world_state"]
    assert balance(state) == 2 and len(records(state)) == len(accepted_grants(state)) == 1
    assert [e["ref"]["id"] for e in state["entity_states"] if e["ref"]["kind"] == "opportunity"] == ["second"]
    committed = get_session(sid)
    assert client.post(url, json=payload).status_code == 409
    backup = create_database_backup()
    with get_connection() as db:
        db.execute("DELETE FROM game_sessions")
    assert restore_database_backup(backup) == 1
    restored = get_session(sid)
    for field in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert restored[field] == committed[field]
    assert op.claim_available(world, restored["world_state"], "second")
    assert not op.claim_available(world, restored["world_state"], SLOT)


def test_composer_selected_pair_retention_cut_and_standalone_fence():
    from app.domain.actions import ActionProposal, OpportunityOpenPayload, ResourceGrantPayload
    from app.schemas import StateDelta, WorldEventRecord

    world, initial, _ = prepare()
    final = final_snapshot(world, initial)
    candidates = pair.proposals_for(world, final)
    chosen = candidates[1]
    selected = chosen.payload.opportunity_id
    other = candidates[0].payload.opportunity_id
    for p in candidates:
        key = p.payload.opportunity_id
        opening = ActionProposal(action_id=op.event_id(key, final.turn_index),
            proposal_id=op.event_id(key, final.turn_index), action_kind="system.opportunity_open",
            target_refs=[EntityRef(kind="opportunity", id=key)], location_ref=p.location_ref,
            payload=OpportunityOpenPayload(opportunity_id=key, base_digest=p.payload.base_digest))
        assert StateTransitionService.apply_director_opportunity(world, final, opening) == (final, None)
        supply = ActionProposal(action_id=p.action_id, proposal_id=p.proposal_id,
            action_kind="system.resource_grant", target_refs=p.target_refs[1:], location_ref=p.location_ref,
            payload=ResourceGrantPayload(grant_id=KEY, base_digest=p.payload.base_digest,
                                        config_digest=p.payload.config_digest))
        assert StateTransitionService.apply_director_resource_grant(world, final, supply) == (final, None)
    accepted, events = StateTransitionService.apply_director_external_pair(world, final, chosen)
    assert len(events) == 2
    accepted.turn_index += 1
    accepted.events = list(events) + [
        WorldEventRecord(id=f"later-{i}", summary="fixture", turn_index=accepted.turn_index,
                         day_index=accepted.day_index, minute_of_day=accepted.minute_of_day)
        for i in range(198)]
    result = StateTransitionService.apply_with_outcome(
        world, accepted, StateDelta(time_advance_minutes=0, events=[
            {"id": "retention-cut", "summary": "保留边界", "location_id": "port",
             "participant_character_ids": ["hero"]}]), accepted.turn_index + 1)
    cut = result.state
    assert result.status == "accepted"
    assert len(cut.events) == 200 and cut.events[0].id == events[1].id
    assert op.claim_available(world, cut, selected)
    assert not op.claim_available(world, cut, other)
    assert not pair.proposals_for(world, cut)
    assert grant.verified_event_ids(world, cut) == {events[1].id}
    reverse = cut.model_copy(deep=True)
    reverse.events[0] = events[0]
    assert not op.claim_available(world, reverse, selected)
    assert not pair.proposals_for(world, reverse)



def test_long_composition_choice_probability_key_matches_actual_selection(offline, monkeypatch):
    from hashlib import sha256

    world, initial, source = prepare()
    grant_key = "g" * 48
    slot_key = "s" * 48
    entity = next(e for e in world.world_bible.entities if e.ref.id == KEY)
    entity.ref = EntityRef(kind="external_effect", id=grant_key)
    add_slot(world, slot_key, reward=3)
    source.data["paired_opportunity_ids"] = [SLOT, slot_key]
    occurrence = grant.event_id(grant_key, initial.turn_index + 1)
    digest = sha256(f"{occurrence}:{slot_key}".encode("utf-8")).hexdigest()
    alias = "pair:" + digest[-59:]
    assert len(alias) == 64
    fake, calls = configure_api(monkeypatch, ACTION)
    # Existing JEV parser supports probabilities without explicit confidence.
    answer = {"answers": {"director_opportunity": {"choice": alias,
              "probabilities": {alias: .95}}},
              "usage": {"input_tokens": 20, "output_tokens": 2}}
    port = MockJevClient([answer, answer])
    monkeypatch.setattr(main_module, "coordinate_turn",
                        partial(main_module.coordinate_turn, director_port=port))
    sid = seed(world, initial)
    first = both(offline, world, initial.model_dump(mode="json"), sid, LABEL, "long-pair")
    state = first["world_state"]
    assert calls == [state["turn_index"]] * 2
    assert len(port.calls) == 2
    assert all(alias in call.questions["director_opportunity"]["criteria"]
               and all(len(k) <= 64 for k in call.questions["director_opportunity"]["criteria"])
               for call in port.calls)
    assert balance(state) == 2
    assert [e["ref"]["id"] for e in state["entity_states"]
            if e["ref"]["kind"] == "opportunity"] == [slot_key]
    assert len([e for e in state["events"] if e["id"] == occurrence]) == 1
    assert len([e for e in state["events"] if e["id"] == op.event_id(slot_key, state["turn_index"])]) == 1


# Same typed mechanics, different actual configured attributes, labels and
# setting. The two fixtures deliberately reuse the same structural topology.
GENRES = [
    ("奇幻", "魔法时代", "法师学院", "mana", "renown", "魔力", "声望", "施展法术"),
    ("科幻", "星际时代", "轨道研究站", "energy", "research_credit", "能源", "科研积分", "启动扫描仪"),
]


def mixed_world(genre, free_key):
    world, initial, source = prepare()
    add_slot(world, "alias", reward=1)
    add_slot(world, "late", reward=4, due=99)
    add_slot(world, "incompatible", reward=5, mode="no_intervention")
    add_slot(world, free_key, reward=3)
    # Duplicate reference, equivalent mechanism, not-due, incompatible,
    # and missing reference; none may emerge as an independent bound leg.
    source.data["paired_opportunity_ids"] = [
        "slot", "second", "alias", "late", "incompatible", "absent", "slot",
    ]
    name, era, place, resource, reward, resource_label, reward_label, consumer = genre
    bible = world.world_bible
    world.id = "mixed-" + resource
    world.title = place
    world.setting = place
    bible.genre, bible.era, bible.central_premise = name, era, place
    bible.locations[0].name = place
    bible.factions[0].name = place + "管理组"
    bible.characters[1].role = place + "负责人"
    source.data["attribute_id"] = resource
    attributes = bible.mechanics["attributes"]
    attributes[resource] = attributes.pop("supply")
    attributes[resource]["label"] = resource_label
    attributes[reward] = attributes.pop("credit")
    attributes[reward]["label"] = reward_label
    for values in initial.entity_attributes.values():
        for before, after in (("supply", resource), ("credit", reward)):
            if before in values:
                values[after] = values.pop(before)
    actions = bible.mechanics["actions"]
    actions["use_supply"]["label"] = consumer
    actions["use_supply"]["costs"][0]["attribute"] = resource
    for entity in op.definitions(world):
        key = entity.ref.id
        entity.name = place + key
        rule = actions[op.rule_id(key)]
        rule["label"] = place + "申请" + key
        rule["success_effects"][0]["attribute"] = reward
    world.world_bible = type(bible).model_validate(bible.model_dump(mode="json"))
    return world, initial


def mixed_slots(snapshot):
    return [e["ref"]["id"] for e in snapshot["entity_states"]
            if e["ref"]["kind"] == "opportunity"]


def mixed_openings(snapshot):
    return [e for e in snapshot["events"] if e["id"].startswith("turn-")
            and "-opportunity-" in e["id"]]


@pytest.mark.parametrize("genre", GENRES, ids=["fantasy", "science-fiction"])
@pytest.mark.parametrize("selection,free_key,selected", [
    ("local", "free", "free"),
    ("local", "a-free", "a-free"),
    ("pair:supply:second", "free", "second"),
    ("open:free", "free", "free"),
    ("no_intervention", "free", None),
    ("open:slot", "free", None),
])
def test_cross_genre_mixed_pool_actual_choice_and_shared_limits(
        offline, monkeypatch, genre, selection, free_key, selected):
    import json
    from app.repositories.sessions import get_session
    from app.schemas import StateDelta, WorldState
    from app.services.world_profile import resolve_world_profile

    world, initial = mixed_world(genre, free_key)
    _, _, _, resource, reward, _, _, consumer = genre
    profile = resolve_world_profile(world.world_bible)
    assert profile.genre == genre[0] and profile.mechanics_mode == "enabled"
    assert set(profile.rule_package.attributes) == {resource, reward}

    # Exact same finite typed pool in both reskins. Not merely a genre label:
    # the bound resource and reward attributes and actual rule labels differ.
    final = final_snapshot(world, initial)
    # Balanced Director policy ranks standalone opportunities before paired
    # competition candidates; stable IDs break ties within each policy class.
    # Assert the policy order explicitly rather than imposing global lexical order.
    ranked = ranked_opportunity_candidates(
        world, initial, final, (), frozenset(), director_style="balanced")
    expected = [free_key, "alias", "second"]
    assert [p.payload.opportunity_id for p in ranked] == expected
    assert [p.action_kind for p in ranked] == [
        "system.opportunity_open" if key == free_key else "system.external_pair"
        for key in expected]
    assert len({p.proposal_id for p in ranked}) == 3
    assert len({p.payload.mechanism_digest for p in ranked
                if p.action_kind == "system.external_pair"}) == 2
    assert ranked_opportunity_candidates(
        world, initial, final, (), frozenset(), director_style="balanced") == ranked

    neutral = {"time_advance_minutes": 0}
    fake, calls = configure_api(monkeypatch, neutral)
    original = main_module.coordinate_turn
    port = None
    if selection != "local":
        reply = {"answers": {"director_opportunity": {"choice": selection, "confidence": .95}},
                 "usage": {"input_tokens": 20, "output_tokens": 2}}
        port = MockJevClient([reply, reply])
        monkeypatch.setattr(main_module, "coordinate_turn", partial(original, director_port=port))
    sid = seed(world, initial)
    first = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "mixed-first")
    state = first["world_state"]
    rev = initial.turn_index + 1
    assert (state["turn_index"], state["day_index"], state["minute_of_day"]) == (
        rev, initial.day_index, initial.minute_of_day)
    assert fake.calls == [initial.turn_index] * 2 and calls == [rev] * 2
    assert mixed_slots(state) == ([selected] if selected else [])
    openings = mixed_openings(state)
    assert len(openings) == int(selected is not None)
    composed = selected in {"alias", "second"}
    assert len(records(state)) == len(accepted_grants(state)) == int(composed)
    owner = state["entity_attributes"]["character:hero"]
    assert owner[resource] == (2 if composed else 0) and owner[reward] == 0
    if port is not None:
        assert len(port.calls) == 2
        expected_ids = ["open:" + key if key == free_key else "pair:supply:" + key
                        for key in expected]
        for call in port.calls:
            assert set(call.questions["director_opportunity"]["criteria"]) == {
                *expected_ids, "no_intervention"}
            rows = json.loads(call.state)["candidates"]
            assert [row["choice_id"] for row in rows] == expected_ids
            assert [row["local_rank"] for row in rows] == [1, 2, 3]
        # Subsequent legitimate turns use the same local candidate consumer.
        monkeypatch.setattr(main_module, "coordinate_turn", original)
    if selected is None:
        return
    opening, = openings
    assert opening["id"] == op.event_id(selected, rev)
    assert opening["known_by_character_ids"] == ["hero"]
    assert opening["summary"] in first["turn"]["narration"]
    if composed:
        supply, = accepted_grants(state)
        assert (supply["turn_index"], supply["day_index"], supply["minute_of_day"]) == (
            rev, initial.day_index, initial.minute_of_day)
        assert supply["summary"] in first["turn"]["narration"]

    # At 60 elapsed minutes an unclaimed 120-minute slot still consumes
    # capacity, independently of the 60-minute opening cooldown.
    active = WorldState.model_validate(state)
    later = StateTransitionService.apply_with_outcome(
        world, active, StateDelta(time_advance_minutes=60), rev + 1).state
    assert op.clock(later) == op.clock(active) + 60
    assert not ranked_opportunity_candidates(world, active, later, (), frozenset())

    # Real API claim followed by two genuine clock advances. At +59 neither
    # kind can open; at +60 the other kind may open, not a second grant.
    claim_label = world.world_bible.mechanics["actions"][op.rule_id(selected)]["label"]
    claimed = both(offline, world, state, sid, claim_label, "mixed-claim")["world_state"]
    assert claimed["entity_attributes"]["character:hero"][reward] == (
        3 if selected == free_key else 2 if selected == "second" else 1)
    assert mixed_slots(claimed) == [selected]
    assert claimed["minute_of_day"] == state["minute_of_day"]
    response(fake, monkeypatch, {"time_advance_minutes": 59})
    early = both(offline, world, claimed, sid, "我想与在场同伴谈谈近况", "mixed-59")["world_state"]
    assert mixed_slots(early) == [selected]
    assert accepted_grants(early) == accepted_grants(state)
    assert early["minute_of_day"] == state["minute_of_day"] + 59
    response(fake, monkeypatch, {"time_advance_minutes": 1})
    due = both(offline, world, early, sid, "我想与在场同伴谈谈近况", "mixed-60")["world_state"]
    other = free_key if composed else "alias"
    assert mixed_slots(due) == [selected, other]
    assert [e["id"] for e in mixed_openings(due)] == [
        op.event_id(selected, rev), op.event_id(other, rev + 3)]
    assert due["minute_of_day"] == state["minute_of_day"] + 60
    assert len(records(due)) == len(accepted_grants(due)) == 1
    assert due["entity_attributes"]["character:hero"][resource] == 2
    assert calls == [n for n in range(rev, rev + 4) for _ in range(2)]
    assert fake.calls == [n for n in (rev - 1, rev + 1, rev + 2) for _ in range(2)]

    # The actual ordinary debit consumer still works in either genre;
    # no duplicate grant, and the persisted accepted snapshot is authoritative.
    response(fake, monkeypatch, {"time_advance_minutes": 0, "rule_actions": [
        {"action_id": "use_supply", "summary": consumer}]})
    consumed = both(offline, world, due, sid, consumer, "mixed-debit")["world_state"]
    assert consumed["entity_attributes"]["character:hero"][resource] == 0
    assert accepted_grants(consumed) == accepted_grants(due)
    assert records(consumed) == records(due)
    assert mixed_slots(consumed) == mixed_slots(due)
    assert calls[-2:] == [rev + 4] * 2
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": consumer, "request_id": "mixed-debit"}).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == consumed



# E09 uses the actual primary parser and independently admitted director port.
@pytest.mark.parametrize("case,selection,expected,hint", [
    ("valid", "hint", "slot", "pair:supply:slot"),
    ("valid", "other", "second", "pair:supply:slot"),
    ("valid", "none", None, "pair:supply:slot"),
    ("unknown", "none", None, None),
    ("stale", "none", None, None),
    ("effect", "none", None, None),
    ("code", "none", None, None),
    ("wrong_type", "none", None, None),
    ("unlisted", "none", None, None),
    ("not_due", "none", None, None),
    ("local", "local", "second", None),
    ("opt_out", "none", None, None),
    ("budget_denied", "hint", None, None),
    ("director_disabled", "hint", "second", None),
])
def test_primary_creative_pair_actual_bounded_consumer(offline, monkeypatch, case, selection, expected, hint):
    import json
    from app.services.completion_port import ModelResult
    from test_f6_exit_matrix import NEUTRAL, ok
    from app.repositories.sessions import get_session

    world, initial, source = prepare()
    if case == "unlisted":
        source.data["paired_opportunity_ids"] = ["second"]
    if case == "not_due":
        next(e for e in world.world_bible.entities if e.ref.id == SLOT).components[op.CONFIG].data["not_before_turn"] = 6
    fake, social_calls = configure_api(monkeypatch, ACTION)
    prompts = []
    raw = {"schema_version": 1, "kind": "external_pair", "source_turn": initial.turn_index,
           "grant_id": KEY, "opportunity_id": SLOT}
    if case == "unknown":
        raw["grant_id"] = "missing"
    elif case == "stale":
        raw["source_turn"] -= 1
    elif case == "effect":
        raw["amount"] = 100
    elif case == "code":
        raw["code"] = "execute arbitrary code"
    elif case == "wrong_type":
        raw["source_turn"] = str(raw["source_turn"])

    async def complete(messages, **kwargs):
        dynamic = json.loads(messages[2]["content"].split("\n", 1)[1])
        prompts.append(dynamic)
        fake.calls.append(dynamic["turn_index"])
        return ModelResult(content=json.dumps({"turn": NEUTRAL.model_dump(mode="json"),
                            "state_delta": ACTION, "creative_pair": raw}),
                           model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})
    monkeypatch.setattr(fake, "complete", complete)

    class ChoosingMock(MockJevClient):
        async def evaluate(self, state, questions, **kwargs):
            choice = (state.get("creative_pair_suggestion", "no_intervention") if selection == "hint"
                      else "pair:supply:second" if selection == "other" else "no_intervention")
            self._replies.append({"answers": {"director_opportunity": {"choice": choice, "confidence": .95}},
                                  "usage": {"input_tokens": 20, "output_tokens": 2}})
            return await super().evaluate(state, questions, **kwargs)

    port = ChoosingMock(configured=case != "director_disabled")
    if case == "budget_denied":
        from types import SimpleNamespace
        from app.services import director_opportunities
        monkeypatch.setattr(director_opportunities, "check_runtime_budget",
                            lambda *args, **kwargs: SimpleNamespace(allowed=False))
    if selection != "local":
        monkeypatch.setattr(main_module, "coordinate_turn",
                            partial(main_module.coordinate_turn, director_port=port))
    sid = seed(world, initial)
    if case == "opt_out":
        quiet = {"player_action": LABEL, "director_preference": "no_intervention"}
        ep = ok(offline.post("/api/game/turn", json={**quiet, "world": world.model_dump(mode="json"),
                                      "world_state": initial.model_dump(mode="json")}))
        result = ok(offline.post(f"/api/sessions/{sid}/turns", json={**quiet, "request_id": "creative"}))
        assert ep["world_state"] == result["world_state"] and ep["turn"] == result["turn"]
    else:
        result = both(offline, world, initial.model_dump(mode="json"), sid, LABEL, "creative")
    state = result["world_state"]
    assert fake.calls == [initial.turn_index] * 2 and social_calls == [state["turn_index"]] * 2
    assert all("director_creative_pair_refs" in prompt for prompt in prompts)
    if case not in {"unlisted"}:
        assert all({"grant_id": KEY, "opportunity_id": SLOT} in prompt["director_creative_pair_refs"]
                   for prompt in prompts)
    else:
        assert all({"grant_id": KEY, "opportunity_id": SLOT} not in prompt["director_creative_pair_refs"]
                   for prompt in prompts)
    assert len(port.calls) == (0 if case in {"local", "opt_out", "budget_denied", "director_disabled"} else 2)
    for call in port.calls:
        context = json.loads(call.state)
        assert context.get("creative_pair_suggestion") == hint
        assert "no_intervention" in call.questions["director_opportunity"]["criteria"]
        assert set(context) <= {"turn_index", "candidates", "director_style",
                                "director_policy", "creative_pair_suggestion"}
        assert context["director_style"] == "balanced"
        policy = context["director_policy"]
        assert policy["style"] == context["director_style"]
        assert policy["cooldown_minutes"] == 60
        assert policy["strategy"] in {"observe", "foreshadow", "advance_existing_story",
                                      "raise_pressure", "alleviate", "resolve"}
        assert "creative_pair_suggestion" not in context or hint in call.questions["director_opportunity"]["criteria"]
    assert balance(state) == (2 if expected else 0)
    assert len(records(state)) == len(accepted_grants(state)) == int(expected is not None)
    assert [e["ref"]["id"] for e in state["entity_states"] if e["ref"]["kind"] == "opportunity"] == (
        [expected] if expected else [])
    assert "creative_pair" not in result["cache"] and "creative_pair" not in state
    assert state["minute_of_day"] == initial.minute_of_day
    before = get_session(sid)
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": LABEL, "request_id": "creative"}).status_code == 409
    assert get_session(sid)["world_state"] == before["world_state"]
    assert len(fake.calls) == 2


def test_creative_pair_exact_source_config_and_candidate_fences():
    from dataclasses import replace
    from app.services.creative_pair_proposals import (
        authorized_creative_pairs, bind_creative_pair, resolve_creative_pair,
    )

    world, initial, _ = prepare()
    raw = {"schema_version": 1, "kind": "external_pair", "source_turn": initial.turn_index,
           "grant_id": KEY, "opportunity_id": SLOT}
    refs = authorized_creative_pairs(world)
    bound = bind_creative_pair(raw, initial.turn_index, op.snapshot_digest(initial), refs)
    assert bound is not None
    final = final_snapshot(world, initial)
    pool = ranked_opportunity_candidates(world, initial, final, (), frozenset())
    selected = resolve_creative_pair(bound, initial, final, pool)
    assert selected is not None and selected.payload.opportunity_id == SLOT
    assert resolve_creative_pair(bound, initial, final, pool + (selected,)) is None
    assert resolve_creative_pair(bound, initial, final, tuple(p for p in pool if p != selected)) is None
    assert resolve_creative_pair(replace(bound, config_digest="0" * 64), initial, final, pool) is None
    assert resolve_creative_pair(bound, initial.model_copy(update={"minute_of_day": initial.minute_of_day + 1}),
                                 final, pool) is None
    assert resolve_creative_pair(bound, initial, final.model_copy(update={"minute_of_day": final.minute_of_day + 1}),
                                 pool) is None
    assert resolve_creative_pair(bound, final, final, pool) is None
    for invalid in ([], {**raw, "schema_version": True}, {**raw, "kind": "resource_grant"},
                    {**raw, "opportunity_id": "x" * 49}, {**raw, "effects": []}):
        assert bind_creative_pair(invalid, initial.turn_index, op.snapshot_digest(initial), refs) is None


# E09 follow-up: real transition/ledger gates. Only transport and the existing
# route selection are faked; neither budget decisions nor F2/F3 are stubbed.
def _creative_primary(monkeypatch, initial, delta, *, replay=False):
    import json
    from app.services.completion_port import ModelResult
    from test_f6_exit_matrix import NEUTRAL

    fake, social_calls = configure_api(monkeypatch, delta)
    prompts = []
    raw = {"schema_version": 1, "kind": "external_pair",
           "source_turn": initial.turn_index, "grant_id": KEY, "opportunity_id": SLOT}

    async def complete(messages, **kwargs):
        context = json.loads(messages[2]["content"].split("\n", 1)[1])
        revision = context["turn_index"]
        fake.calls.append(revision)
        prompts.append((messages, kwargs))
        payload = {"turn": NEUTRAL.model_dump(mode="json"),
                   "state_delta": delta if revision == initial.turn_index else {"time_advance_minutes": 0}}
        if revision == initial.turn_index or replay:
            payload["creative_pair"] = raw
        return ModelResult(content=json.dumps(payload), model=fake.model,
                           usage={"prompt_tokens": 20, "completion_tokens": 10,
                                  "prompt_tokens_details": {"cached_tokens": 5}})
    monkeypatch.setattr(fake, "complete", complete)
    return fake, social_calls, prompts


def _none_director(monkeypatch, count):
    reply = {"answers": {"director_opportunity": {"choice": "no_intervention", "confidence": .95}},
             "usage": {"input_tokens": 20, "output_tokens": 2}}
    port = MockJevClient([reply] * count)
    monkeypatch.setattr(main_module, "coordinate_turn",
                        partial(main_module.coordinate_turn, director_port=port))
    return port


def _priced_budget(monkeypatch, limit):
    # Synthetic prices, not a provider tariff. Zero input price isolates exact
    # output-token preflight and reported-usage arithmetic.
    for key, value in {
        "EDEN_BUDGET_ENABLED": "true",
        "EDEN_SESSION_BUDGET_USD": str(limit),
        "EDEN_STORY_RESERVE_RATIO": "0.5",
        "EDEN_PRIMARY_MAX_OUTPUT_TOKENS": "256",
        "EDEN_PRIMARY_INPUT_USD_PER_MILLION": "0",
        "EDEN_PRIMARY_CACHED_INPUT_USD_PER_MILLION": "0",
        "EDEN_PRIMARY_OUTPUT_USD_PER_MILLION": "1000",
        "EDEN_JEV_INPUT_USD_PER_MILLION": "0",
        "EDEN_JEV_CACHED_INPUT_USD_PER_MILLION": "0",
        "EDEN_JEV_OUTPUT_USD_PER_MILLION": "1500",
    }.items():
        monkeypatch.setenv(key, value)


def test_creative_pair_actual_primary_progress_withholds_only_suggested_leg(offline, monkeypatch):
    import json
    from test_story_patterns import prepare as prepare_exchange

    world, initial, _ = prepare()
    _, _, delta = prepare_exchange()
    # Only the suggested leg is associated with the goal that actually progresses.
    next(e for e in world.world_bible.entities if e.ref.id == SLOT).components[op.CONFIG].data["goal_id"] = "g1"
    assert {p.payload.opportunity_id for p in pair.proposals_for(world, final_snapshot(world, initial))} == {SLOT, "second"}
    fake, social_calls, prompts = _creative_primary(monkeypatch, initial, delta)
    port = _none_director(monkeypatch, 2)
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "creative-progress")
    state = result["world_state"]
    assert len(port.calls) == len(fake.calls) == len(social_calls) == 2
    assert next(t for t in state["tasks"] if t["id"] == "shared")["progress"] == 40
    assert any(e["id"] == "turn-5-npc-action-exchange-step" for e in state["events"])
    for call, (messages, _) in zip(port.calls, prompts):
        offered = json.loads(messages[2]["content"].split("\n", 1)[1])
        assert {"grant_id": KEY, "opportunity_id": SLOT} in offered["director_creative_pair_refs"]
        context = json.loads(call.state)
        assert "creative_pair_suggestion" not in context
        assert set(call.questions["director_opportunity"]["criteria"]) == {"no_intervention", "pair:supply:second"}
    assert not records(state) and not accepted_grants(state) and balance(state) == 0
    assert state["minute_of_day"] == initial.minute_of_day


@pytest.mark.parametrize("limit,admitted", [("0.30", False), ("0.32", True)])
@pytest.mark.parametrize("replay", [False, True])
def test_creative_pair_real_reserve_ledger_and_next_turn_no_carryover(offline, monkeypatch, limit, admitted, replay):
    import json
    from app.repositories.sessions import get_session
    from app.services.budget_manager import check_runtime_budget
    from app.domain.runtime import SessionBudgetMetadata

    world, initial, _ = prepare()
    _priced_budget(monkeypatch, limit)
    fake, social_calls, prompts = _creative_primary(monkeypatch, initial, {"time_advance_minutes": 0}, replay=replay)
    port = _none_director(monkeypatch, 4 if admitted else 2)
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "creative-budget-1")
    first = result["world_state"]
    runtime = get_session(sid)["runtime_metadata"]
    # Primary preflight costs .256; actual 10 output tokens cost .010.
    # Director preflight costs .144 plus half the limit as story reserve.
    # With .30 the remaining .29 is insufficient, but without the newly
    # booked primary charge .30 would suffice. With .32 it is sufficient.
    unspent = SessionBudgetMetadata(enabled=True, limit_usd=float(limit))
    spent = unspent.model_copy(update={"spent_usd": .01})
    assert check_runtime_budget(unspent, "jev", "", 96, reserve_story_budget=True).allowed
    assert check_runtime_budget(spent, "jev", "", 96, reserve_story_budget=True).allowed is admitted
    assert runtime.budget.enabled and runtime.budget.tracking_started_turn == initial.turn_index + 1
    assert runtime.budget.spent_usd == pytest.approx(.013 if admitted else .01)
    assert runtime.total_estimated_cost_usd == runtime.budget.spent_usd
    assert first["budget_spent_usd"] == runtime.budget.spent_usd
    assert [x.task_type for x in runtime.usage_ledger] == (["story_turn", "director_selection"] if admitted else ["story_turn"])
    primary = runtime.usage_ledger[0]
    assert (primary.input_tokens, primary.output_tokens, primary.cached_input_tokens) == (20, 10, 5)
    assert primary.cost_source == "reported_usage" and primary.estimated_cost_usd == pytest.approx(.01)
    if admitted:
        assert runtime.usage_ledger[1].estimated_cost_usd == pytest.approx(.003)
        assert all(json.loads(call.state)["creative_pair_suggestion"] == "pair:supply:slot" for call in port.calls)
    else:
        assert not port.calls
    assert len(fake.calls) == len(social_calls) == 2
    assert result["cache"]["cached_input_tokens"] == 5
    assert not records(first) and not accepted_grants(first)

    # Explicit test-only budget change permits the next invocation. The old
    # hint was either omitted or explicitly replayed with its original turn.
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "0.50")
    second = both(offline, world, first, sid, "我想与在场同伴谈谈近况", "creative-budget-2")
    loaded = get_session(sid)["runtime_metadata"]
    new_calls = port.calls[2:] if admitted else port.calls
    assert len(new_calls) == 2 and all("creative_pair_suggestion" not in json.loads(c.state) for c in new_calls)
    assert loaded.budget.tracking_started_turn == runtime.budget.tracking_started_turn
    assert loaded.budget.spent_usd == pytest.approx(runtime.budget.spent_usd + .013)
    assert loaded.usage_ledger[:len(runtime.usage_ledger)] == runtime.usage_ledger
    assert [x.task_type for x in loaded.usage_ledger[len(runtime.usage_ledger):]] == ["story_turn", "director_selection"]
    assert all(x.turn_index == first["turn_index"] + 1 for x in loaded.usage_ledger[len(runtime.usage_ledger):])
    assert loaded.total_calls == runtime.total_calls + 2
    assert len(fake.calls) == len(social_calls) == 4
    assert all(kwargs == {"max_tokens": 256} for _, kwargs in prompts)
    assert all(messages[:2] == prompts[0][0][:2] for messages, _ in prompts)
    assert prompts[0][0][2] != prompts[-1][0][2]
    assert not records(second["world_state"]) and not accepted_grants(second["world_state"])
    before = get_session(sid)
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "creative-budget-2"}).status_code == 409
    assert get_session(sid)["runtime_metadata"] == before["runtime_metadata"]
    assert len(fake.calls) == 4


@pytest.mark.parametrize("case", ["social_success", "social_timeout", "social_capacity"])
def test_creative_pair_actual_social_attempt_owns_shared_slot_and_final_eligibility(offline, monkeypatch, case):
    import json
    from app.repositories.sessions import get_session
    from app.services import jev_simulation
    from test_f6_exit_matrix import Social
    from test_local_npc_behavior import at_boundary

    world, initial, _ = prepare()
    at_boundary(world, initial)
    if case == "social_capacity":
        # The primary clock crossing itself emits scheduled-work events.
        # Calibrate fixture padding against that real accepted transition,
        # leaving two slots only AFTER primary, before social acceptance.
        from app.schemas import StateDelta
        primary_outcome = StateTransitionService.apply_with_outcome(
            world, initial, StateDelta(time_advance_minutes=15), initial.turn_index + 1,
            player_action="观察",
        )
        assert primary_outcome.status == "accepted"
        padding = 198 - len(primary_outcome.state.events)
        assert padding > 0
        original = initial.events[0]
        initial.events = [original.model_copy(deep=True, update={
            "id": f"fixture-filler-{i}", "summary": "无关的历史记录",
            "known_by_character_ids": ["hero"], "importance": 1,
        }) for i in range(padding)] + initial.events
    _priced_budget(monkeypatch, "10")
    fake, social_calls, _ = _creative_primary(monkeypatch, initial, {"time_advance_minutes": 15})

    class SocialTransport(Social):
        async def evaluate(self, payload, questions):
            if case == "social_timeout":
                self.calls.append((payload["turn_index"], payload, questions))
                raise TimeoutError("synthetic timeout")
            return await super().evaluate(payload, questions)

    social = SocialTransport()
    monkeypatch.setattr(jev_simulation, "JevClient", lambda: social)
    port = _none_director(monkeypatch, 0)
    observed = []
    actual_social = main_module.run_jev_social_simulation

    async def inspect_social(*args, **kwargs):
        # Read-only observer of the actual F3 accepted primary and social
        # snapshots, not a fabricated replacement state.
        world_arg, _, primary, _ = args[:4]
        before = (len(primary.events), tuple(p.payload.opportunity_id for p in pair.proposals_for(world_arg, primary)))
        after, warnings = await actual_social(*args, **kwargs)
        observed.append((before, len(after.events), tuple(p.payload.opportunity_id for p in pair.proposals_for(world_arg, after))))
        return after, warnings

    monkeypatch.setattr(main_module, "run_jev_social_simulation", inspect_social)
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "creative-social")
    state = result["world_state"]
    assert len(fake.calls) == len(social_calls) == len(social.calls) == len(observed) == 2
    assert not port.calls  # even a failed transport consumes the shared attempt
    assert state["last_jev_evaluation_turn"] == initial.turn_index + 1
    assert (state["day_index"], state["minute_of_day"]) == (3, 5)
    runtime = get_session(sid)["runtime_metadata"]
    assert [entry.task_type for entry in runtime.usage_ledger] == ["story_turn", "social_simulation"]
    assert runtime.total_calls == 2
    social_entry = runtime.usage_ledger[-1]
    if case == "social_timeout":
        question_count = len(social.calls[-1][2])
        assert social_entry.cost_source == "preflight_estimate" and not social_entry.usage_reported
        assert social_entry.estimated_cost_usd == pytest.approx((64 + question_count * 32) * .0015)
    else:
        assert social_entry.cost_source == "reported_usage"
        assert social_entry.estimated_cost_usd == pytest.approx(.003)
    assert runtime.budget.spent_usd == pytest.approx(.01 + social_entry.estimated_cost_usd)
    for _, payload, questions in social.calls:
        assert "creative_pair" not in json.dumps([payload, questions])
    for (before_count, before_keys), after_count, after_keys in observed:
        assert set(before_keys) == {SLOT, "second"}, observed
        if case == "social_capacity":
            assert before_count == 198 and after_count > 198 and not after_keys, observed
        else:
            assert set(after_keys) == {SLOT, "second"}
    if case == "social_capacity":
        assert not records(state) and not accepted_grants(state) and balance(state) == 0
        assert not any(c["id"].startswith("director-opportunity-") for c in result["turn"]["choices"])
    else:
        # Unchanged deterministic local ranking, never the unadmitted hint.
        assert balance(state) == 2 and len(records(state)) == 1
        assert [e["ref"]["id"] for e in state["entity_states"] if e["ref"]["kind"] == "opportunity"] == ["second"]


# E10: verify actual public response, committed turn and next prompt, not
# just the internal candidate or the existence of a creative reference.
def _visible_primary(monkeypatch, initial, *, stale=False, timeline=None):
    import json
    from app.schemas import Choice
    from app.services.completion_port import ModelResult
    from test_f6_exit_matrix import NEUTRAL

    delta = {"time_advance_minutes": 0, "events": [{
        "id": "e10-independent", "summary": "独立观察证据", "location_id": "port",
        "participant_character_ids": ["hero"], "importance": 2,
    }]}
    fake, calls = configure_api(monkeypatch, delta)
    prompts = []
    draft = NEUTRAL.model_copy(update={"choices": [
        Choice(id="director-resource-grant-supply", label="伪造补给选项", intent="opportunity"),
        Choice(id="model-forged-claim", label=CLAIM, intent="opportunity"),
        Choice(id="ordinary-e10", label="继续观察", intent="neutral"),
    ]})

    async def complete(messages, **kwargs):
        context = json.loads(messages[2]["content"].split("\n", 1)[1])
        prompts.append(context)
        revision = context["turn_index"]
        fake.calls.append(revision)
        payload = {"turn": draft.model_dump(mode="json"),
                   "state_delta": delta if revision == initial.turn_index else {"time_advance_minutes": 0}}
        if timeline is not None:
            payload["state_delta"] = {**payload["state_delta"],
                                      "time_advance_minutes": timeline.get(revision, 0)}
        if revision == initial.turn_index or (timeline is not None and revision in timeline):
            payload["creative_pair"] = {"schema_version": 1, "kind": "external_pair",
                "source_turn": revision - int(stale), "grant_id": KEY, "opportunity_id": SLOT}
        return ModelResult(content=json.dumps(payload), model=fake.model,
                           usage={"prompt_tokens": 20, "completion_tokens": 10})

    monkeypatch.setattr(fake, "complete", complete)
    return fake, calls, prompts


def _visible_port(monkeypatch, selection):
    reply = {"answers": {"director_opportunity": {"choice": selection, "confidence": .95}},
             "usage": {"input_tokens": 20, "output_tokens": 2}}
    port = MockJevClient([reply, reply])
    monkeypatch.setattr(main_module, "coordinate_turn",
                        partial(main_module.coordinate_turn, director_port=port))
    return port


def _assert_visible_pair(initial, result, selected):
    from app.schemas import WorldState
    from app.services.actor_evidence import actor_known_events

    state = result["world_state"]
    rev = initial.turn_index + 1
    turn = result["turn"]
    event_ids = {op.event_id(key, rev) for key in (SLOT, "second")} | {grant.event_id(KEY, rev)}
    occurrences = [e for e in state["events"] if e["id"] in event_ids]
    expected_ids = {op.event_id(selected, rev), grant.event_id(KEY, rev)} if selected else set()
    assert {e["id"] for e in occurrences} == expected_ids
    assert len(occurrences) == len(expected_ids)
    assert balance(state) == (2 if selected else 0)
    assert len(records(state)) == int(selected is not None)
    assert any(e["summary"] == "独立观察证据" and e["turn_index"] == rev for e in state["events"])
    assert turn["chapter"] == "核验" and "观察当前情况。" in turn["narration"]
    choices = {c["id"]: c["label"] for c in turn["choices"]}
    assert choices["ordinary-e10"] == "继续观察"
    assert "model-forged-claim" not in choices
    assert "伪造补给选项" not in choices.values()
    assert {k for k in choices if k.startswith("director-")} == (
        {"director-opportunity-" + selected, "director-resource-grant-" + KEY} if selected else set())
    assert (LABEL in choices.values()) is bool(selected)
    assert (CLAIM in choices.values()) is (selected == SLOT)
    assert ("领取second" in choices.values()) is (selected == "second")
    for e in occurrences:
        assert e["known_by_character_ids"] == ["hero"]
        assert e["participant_character_ids"] == []
        assert turn["narration"].count(e["summary"]) == 1
    assert ("补给“临时补给”：补给增加2。" in turn["narration"]) is bool(selected)
    assert ("现在可以选择：" + CLAIM + "。" in turn["narration"]) is (selected == SLOT)
    assert ("现在可以选择：领取second。" in turn["narration"]) is (selected == "second")
    snapshot = WorldState.model_validate(state)
    assert expected_ids <= {e.id for e in actor_known_events(snapshot, "hero")}
    assert not (event_ids & {e.id for e in actor_known_events(snapshot, "mira")})
    assert "creative_pair" not in result["cache"] and "creative_pair" not in state
    return expected_ids


@pytest.mark.parametrize("case,selection,selected", [
    ("accepted", "pair:supply:slot", SLOT),
    ("other", "pair:supply:second", "second"),
    ("none", "no_intervention", None),
    ("stale", "no_intervention", None),
    ("not_due", "pair:supply:slot", None),
    ("capacity", "pair:supply:slot", None),
    ("atomic_f2_rejection", "pair:supply:slot", None),
])
def test_creative_pair_visible_evidence_actual_api_and_next_prompt(
        offline, monkeypatch, case, selection, selected):
    from app.services.action_executor import ExternalPairHandler
    from test_f6_exit_matrix import ok

    world, initial, _ = prepare()
    if case == "not_due":
        next(e for e in world.world_bible.entities if e.ref.id == SLOT).components[
            op.CONFIG].data["not_before_turn"] = initial.turn_index + 2
    if case == "capacity":
        original = initial.events[0]
        initial.events = [original.model_copy(deep=True, update={
            "id": f"e10-filler-{i}", "summary": "无关历史", "importance": 1,
            "known_by_character_ids": ["hero"],
        }) for i in range(199 - len(initial.events))] + initial.events
    if case == "atomic_f2_rejection":
        actual = ExternalPairHandler.handle

        def partial_result(self, context, request, proposal, checks):
            result = actual(self, context, request, proposal, checks)
            result.candidate_state.entity_states.pop()
            return result

        monkeypatch.setattr(ExternalPairHandler, "handle", partial_result)

    fake, calls, prompts = _visible_primary(monkeypatch, initial, stale=case == "stale")
    port = _visible_port(monkeypatch, selection)
    sid = seed(world, initial)
    first = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "e10-visible")
    expected_ids = _assert_visible_pair(initial, first, selected)
    assert len(port.calls) == (0 if case == "capacity" else 2)
    assert fake.calls == [initial.turn_index] * 2
    assert calls == [initial.turn_index + 1] * 2
    url = f"/api/sessions/{sid}"
    loaded = ok(offline.get(url))
    assert loaded["current_turn"] == first["turn"]
    assert loaded["world_state"] == first["world_state"]
    assert loaded["turn_count"] == initial.turn_index + 1
    # Actual next saved invocation consumes retained evidence. Opt-out avoids
    # creating a new intervention that would obscure this read-side check.
    ok(offline.post(url + "/turns", json={"player_action": "我想与在场同伴谈谈近况", "request_id": "e10-read",
                                       "director_preference": "no_intervention"}))
    assert len(prompts) == 3
    context = prompts[-1]
    assert context["turn_index"] == initial.turn_index + 1
    all_pair_ids = {op.event_id(key, context["turn_index"]) for key in (SLOT, "second")} | {
        grant.event_id(KEY, context["turn_index"])}
    projected = {e["id"]: e for e in context["recent_events"]}
    assert set(projected) & all_pair_ids == expected_ids
    for key in expected_ids:
        assert projected[key]["known_by_character_ids"] == ["hero"]
    assert "creative_pair_suggestion" not in context
    assert any(e["summary"] == "独立观察证据" for e in projected.values())


def test_creative_pair_visible_saved_rollback_retry_and_restore(offline, monkeypatch):
    from fastapi.testclient import TestClient
    from app.database import create_database_backup, get_connection, restore_database_backup
    from test_f6_exit_matrix import ok

    world, initial, _ = prepare()
    fake, calls, _ = _visible_primary(monkeypatch, initial)
    port = _visible_port(monkeypatch, "pair:supply:slot")
    sid = seed(world, initial)
    url = f"/api/sessions/{sid}"
    before = ok(offline.get(url))
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_e10_visible BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'synthetic E10 rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    payload = {"player_action": "我想与在场同伴谈谈近况", "request_id": "e10-rollback"}
    failed = client.post(url + "/turns", json=payload)
    assert failed.status_code == 500
    assert "director-resource-grant-supply" not in failed.text
    assert ok(client.get(url)) == before
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_e10_visible")
    committed = ok(client.post(url + "/turns", json=payload))
    _assert_visible_pair(initial, committed, SLOT)
    loaded = ok(client.get(url))
    assert loaded["current_turn"] == committed["turn"]
    assert loaded["world_state"] == committed["world_state"]
    assert client.post(url + "/turns", json=payload).status_code == 409
    assert len(fake.calls) == len(calls) == len(port.calls) == 2
    backup = create_database_backup()
    with get_connection() as db:
        db.execute("DELETE FROM game_sessions")
    assert restore_database_backup(backup) == 1
    restored = ok(client.get(url))
    assert restored["current_turn"] == loaded["current_turn"]
    assert restored["world_state"] == loaded["world_state"]
    assert restored["history"] == loaded["history"]
    assert restored["turn_count"] == loaded["turn_count"]


# Actual game-clock boundaries, not a fabricated expired/cooldown state or a
# mocked eligibility predicate. Historical accepted events remain historical.
def _visible_clock_turn(offline, world, snapshot, sid, action, request_id):
    from test_f6_exit_matrix import ok
    result = both(offline, world, snapshot, sid, action, request_id)
    loaded = ok(offline.get(f"/api/sessions/{sid}"))
    assert loaded["current_turn"] == result["turn"]
    assert loaded["world_state"] == result["world_state"]
    assert loaded["turn_count"] == result["world_state"]["turn_index"]
    return result


def _assert_no_new_pair_notice(result):
    turn = result["turn"]
    assert "补给“临时补给”：补给增加2。" not in turn["narration"]
    assert "现在可以选择：" + CLAIM + "。" not in turn["narration"]
    assert "现在可以选择：领取second。" not in turn["narration"]
    assert not any(c["id"].startswith("director-resource-grant-") for c in turn["choices"])
    assert not any(c["label"] == "伪造补给选项" for c in turn["choices"])


def test_creative_pair_visible_cooldown_real_59_60_boundary(offline, monkeypatch):
    import json
    from app.schemas import WorldState

    world, initial, _ = prepare()
    # An independently authorized, short-lived slot expires before the
    # 60-minute cooldown. Its distinct reward prevents mechanism dedup.
    add_slot(world, "free", duration=30, reward=3)
    rev = initial.turn_index
    fake, calls, prompts = _visible_primary(monkeypatch, initial, timeline={
        rev: 0, rev + 1: 59, rev + 2: 1,
    })
    replies = [{"answers": {"director_opportunity": {"choice": choice, "confidence": .95}},
                "usage": {"input_tokens": 20, "output_tokens": 2}}
               for choice in ["open:free"] * 2 + ["pair:supply:slot"] * 2]
    port = MockJevClient(replies)
    monkeypatch.setattr(main_module, "coordinate_turn",
                        partial(main_module.coordinate_turn, director_port=port))
    sid = seed(world, initial)
    first = _visible_clock_turn(offline, world, initial.model_dump(mode="json"),
                                sid, "我想与在场同伴谈谈近况", "e10-cooldown-open")
    opened = first["world_state"]
    old_event, = mixed_openings(opened)
    assert old_event["id"] == op.event_id("free", rev + 1)
    assert old_event["summary"] in first["turn"]["narration"]
    assert mixed_slots(opened) == ["free"] and balance(opened) == 0
    assert {c["id"] for c in first["turn"]["choices"] if c["id"].startswith("director-")} == {
        "director-opportunity-free"}
    _assert_no_new_pair_notice(first)
    assert len(port.calls) == 2
    assert all(json.loads(c.state)["creative_pair_suggestion"] == "pair:supply:slot"
               for c in port.calls)

    early = _visible_clock_turn(offline, world, opened, sid, "我想与在场同伴谈谈近况", "e10-cooldown-59")
    state = early["world_state"]
    current = WorldState.model_validate(state)
    _, spec, _ = op.config_for(world, "free")
    record = op.read_record(world, current, "free", spec)
    assert op.clock(current) - record.opened_minute == 59
    assert not op.is_active(record, current)  # capacity is no longer occupied
    assert not op.claim_available(world, current, "free")
    assert not pair.proposals_for(world, current)
    assert len(port.calls) == 2  # no actual eligible candidate at +59
    assert mixed_openings(state) == [old_event] and mixed_slots(state) == ["free"]
    assert not records(state) and not accepted_grants(state) and balance(state) == 0
    assert not any(c["id"].startswith("director-") for c in early["turn"]["choices"])
    assert not any(c["label"] in {CLAIM, "领取free", "领取second"} for c in early["turn"]["choices"])
    assert old_event["summary"] not in early["turn"]["narration"]
    _assert_no_new_pair_notice(early)

    due = _visible_clock_turn(offline, world, state, sid, "我想与在场同伴谈谈近况", "e10-cooldown-60")
    after = due["world_state"]
    assert op.clock(WorldState.model_validate(after)) - record.opened_minute == 60
    assert mixed_slots(after) == ["free", SLOT]
    opening, = [e for e in mixed_openings(after) if e["id"] != old_event["id"]]
    supply, = accepted_grants(after)
    assert opening["id"] == op.event_id(SLOT, rev + 3)
    assert supply["id"] == grant.event_id(KEY, rev + 3)
    assert len(records(after)) == 1 and balance(after) == 2
    assert all(due["turn"]["narration"].count(e["summary"]) == 1 for e in (opening, supply))
    assert old_event["summary"] not in due["turn"]["narration"]
    assert {c["id"] for c in due["turn"]["choices"] if c["id"].startswith("director-")} == {
        "director-opportunity-slot", "director-resource-grant-supply"}
    assert len(port.calls) == 4
    assert all(json.loads(c.state)["creative_pair_suggestion"] == "pair:supply:slot"
               for c in port.calls[-2:])
    for context in prompts[-2:]:
        assert old_event["id"] in {e["id"] for e in context["recent_events"]}
        assert op.rule_id("free") not in {a["action_id"] for a in context["available_rule_actions"]}
    assert fake.calls == [n for n in range(rev, rev + 3) for _ in range(2)]
    assert calls == [n for n in range(rev + 1, rev + 4) for _ in range(2)]


def test_creative_pair_visible_expiry_real_deadline_and_rejected_claim(offline, monkeypatch):
    from app.schemas import WorldState

    world, initial, _ = prepare()
    next(e for e in world.world_bible.entities if e.ref.id == SLOT).components[
        op.CONFIG].data["duration_minutes"] = 20
    rev = initial.turn_index
    fake, calls, prompts = _visible_primary(monkeypatch, initial, timeline={
        rev: 0, rev + 1: 19, rev + 2: 1, rev + 3: 0,
    })
    port = _visible_port(monkeypatch, "pair:supply:slot")
    sid = seed(world, initial)
    first = _visible_clock_turn(offline, world, initial.model_dump(mode="json"),
                                sid, "我想与在场同伴谈谈近况", "e10-expiry-open")
    accepted_ids = _assert_visible_pair(initial, first, SLOT)
    opened = first["world_state"]
    before_deadline = _visible_clock_turn(offline, world, opened, sid, "我想与在场同伴谈谈近况", "e10-expiry-19")
    active = before_deadline["world_state"]
    _, spec, _ = op.config_for(world, SLOT)
    current = WorldState.model_validate(active)
    record = op.read_record(world, current, SLOT, spec)
    assert op.clock(current) == record.deadline_minute - 1
    assert op.claim_available(world, current, SLOT)
    assert {c["id"] for c in before_deadline["turn"]["choices"] if c["id"].startswith("director-")} == {
        "director-opportunity-slot"}
    _assert_no_new_pair_notice(before_deadline)

    expired = _visible_clock_turn(offline, world, active, sid, "我想与在场同伴谈谈近况", "e10-expiry-20")
    state = expired["world_state"]
    current = WorldState.model_validate(state)
    assert op.clock(current) == record.deadline_minute
    assert not op.claim_available(world, current, SLOT)
    assert not pair.proposals_for(world, current)
    assert not any(c["id"].startswith("director-") or c["label"] == CLAIM
                   for c in expired["turn"]["choices"])
    _assert_no_new_pair_notice(expired)
    # V1 private openings expire by clock, with no V3/V4 expiry receipt.
    # Neither a new opening nor a new expiry event may be fabricated.
    assert not any(e["id"] == op.expiry_event_id(SLOT, rev + 3) for e in state["events"])
    assert mixed_openings(state) == mixed_openings(opened)
    assert records(state) == records(opened) and accepted_grants(state) == accepted_grants(opened)
    assert balance(state) == 2  # the earlier grant really happened

    read = _visible_clock_turn(offline, world, state, sid, "我想与在场同伴谈谈近况", "e10-expiry-read")
    for context in prompts[-2:]:
        assert context["turn_index"] == rev + 3
        assert accepted_ids <= {e["id"] for e in context["recent_events"]}
        assert op.rule_id(SLOT) not in {a["action_id"] for a in context["available_rule_actions"]}
    _assert_no_new_pair_notice(read)
    assert not any(c["id"].startswith("director-") or c["label"] == CLAIM for c in read["turn"]["choices"])
    rejected = _visible_clock_turn(offline, world, read["world_state"], sid, CLAIM, "e10-expiry-claim")
    final = rejected["world_state"]
    assert "不能确认执行成功" in rejected["turn"]["narration"]
    assert not any(c["id"].startswith("director-") or c["label"] == CLAIM for c in rejected["turn"]["choices"])
    _assert_no_new_pair_notice(rejected)
    assert final["entity_attributes"]["character:hero"]["credit"] == 0
    assert not any(e["id"] == f"turn-{rev + 5}-rule-{op.rule_id(SLOT)}" for e in final["events"])
    assert mixed_openings(final) == mixed_openings(opened)
    assert records(final) == records(opened) and accepted_grants(final) == accepted_grants(opened)
    assert balance(final) == 2 and len(port.calls) == 2
    assert fake.calls == [n for n in range(rev, rev + 4) for _ in range(2)]
    assert calls == [n for n in range(rev + 1, rev + 6) for _ in range(2)]
