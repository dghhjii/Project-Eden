"""F3-C: world flag facts require exact accepted source and atomic effects."""
import pytest

from app.schemas import (
    CharacterProfile, GameTurnRequest, InventoryItem, NPCScheduleEntry,
    StateDelta, StoryTurn, WorldDefinition, WorldEventRecord, WorldLocation, WorldState,
)
from app.services.state_engine import (
    apply_state_delta, build_fallback_state_delta, create_initial_world_state,
)
from app.services.state_transition import StateTransitionService

def world_fixture():
    return WorldDefinition(
        id="inventory-evidence", title="库存证据", tagline="测试", premise="交易",
        setting="港口", protagonist_name="主角", protagonist_role="玩家",
        opening_narration="开始", opening_line="你好",
        world_bible={
            "locations": [WorldLocation(id="harbor", name="港口", description="港口"),
                          WorldLocation(id="archive", name="档案馆", description="档案馆")],
            "characters": [
                CharacterProfile(id="hero", name="主角"),
                CharacterProfile(id="mira", name="米拉", daily_schedule=[
                    NPCScheduleEntry(id="day", start_minute=0, end_minute=1440,
                                     location_id="harbor", activity="在场")]),
                CharacterProfile(id="remote", name="远方人物", daily_schedule=[
                    NPCScheduleEntry(id="day", start_minute=0, end_minute=1440,
                                     location_id="archive", activity="在场")]),
            ],
        },
    )


def opening():
    return StoryTurn(chapter="开场", narration="开始", speaker_name="主角",
                     speaker_role="玩家", dialogue="你好")



def link(key="door.open", operation="set", value="yes"):
    return {"key": key, "operation": operation, **({"value": value} if operation == "set" else {})}


def event(alias="open", effects=(), *, location="harbor", participants=("hero", "mira"),
          causes=("opening-scene",), items=()):
    return {"id": alias, "summary": "玩家和米拉处理港口的门。",
            "location_id": location, "participant_character_ids": list(participants),
            "caused_by_event_ids": list(causes), "flag_effects": list(effects),
            "inventory_effects": list(items)}


def update(key="door.open", value="yes", source="open", *, legacy=False):
    return {"key": key, "value": value, **({} if legacy else {"source_event_id": source})}


def initial_state(world):
    initial = create_initial_world_state(world, opening())
    initial.flags = {"door.locked": "yes", "untouched": "old"}
    initial.inventory = [InventoryItem(item_id="coin", name="硬币", quantity=2)]
    return initial


def run(world, initial, payload, turn=1):
    return StateTransitionService.apply_with_outcome(
        world, initial, StateDelta.model_validate({"time_advance_minutes": 0, **payload}), turn)


@pytest.mark.parametrize("legacy", [True, False])
def test_world_flag_atomic_set_remove_and_causal_evidence(legacy):
    world = world_fixture()
    initial = initial_state(world)
    before = initial.model_dump_json()
    outcome = run(world, initial, {
        "events": [event(effects=[link(), link("door.locked", "remove")])],
        "flags_set": [update(legacy=legacy)],
        "flags_remove": ["door.locked" if legacy else {"key": "door.locked", "source_event_id": "open"}],
    })
    assert outcome.status == "accepted" and not outcome.warnings
    assert initial.model_dump_json() == before
    assert outcome.state.flags == {"door.open": "yes", "untouched": "old"}
    accepted = next(e for e in outcome.state.events if e.id == "turn-1-open")
    assert accepted.caused_by_event_ids == ["opening-scene"]
    assert accepted.participant_character_ids == ["hero", "mira"]
    assert [(f.key, f.before_value, f.after_value) for f in accepted.flag_effects] == [
        ("door.open", None, "yes"), ("door.locked", "yes", None)]
    assert {r.kind for r in outcome.receipts if r.event_id == accepted.id} == {
        "story_event", "flag_set", "flag_remove"}
    assert WorldState.model_validate_json(outcome.state.model_dump_json()) == outcome.state


@pytest.mark.parametrize("case", [
    "no_event", "unrelated", "wrong_source", "historical", "future", "wrong_key",
    "wrong_value", "wrong_operation", "invalid_key", "rejected_location", "wrong_location",
    "locationless", "witness", "remote", "duplicate_alias", "normalized_alias",
    "cross_kind_alias", "canonical_collision", "duplicate_effect", "missing_removal",
    "missing_declared", "mixed_rule", "bad_cause", "historical_collision",
    "over_capacity", "set_remove_same_key", "extra_wrong_source",
])
def test_world_flag_rejects_untrusted_or_partial_group(case):
    world = world_fixture()
    initial = initial_state(world)
    payload = {
        "events": [event(effects=[link(), link("door.locked", "remove")])],
        "flags_set": [update()], "flags_remove": ["door.locked"],
    }
    if case == "no_event":
        payload["events"] = []
    elif case == "unrelated":
        payload["events"] = [event()]
    elif case in {"wrong_source", "historical", "future"}:
        source = {"wrong_source": "ghost", "historical": "opening-scene", "future": "future"}[case]
        payload["flags_set"] = [update(source=source)]
        if case == "future":
            initial.events.append(WorldEventRecord(
                id="future", turn_index=1, summary="未来", participant_character_ids=["hero"],
                known_by_character_ids=["hero"], location_id="harbor"))
    elif case == "wrong_key":
        payload["flags_set"] = [update("other")]
    elif case == "wrong_value":
        payload["flags_set"] = [update(value="no")]
    elif case == "wrong_operation":
        payload["events"][0]["flag_effects"][0] = link("door.open", "remove")
    elif case == "invalid_key":
        payload["events"][0]["flag_effects"][1] = link("bad key", "remove")
        payload["flags_remove"] = ["bad key"]
        initial.flags["bad key"] = "legacy"
    elif case in {"rejected_location", "wrong_location", "locationless"}:
        payload["events"][0]["location_id"] = {"rejected_location":"ghost","wrong_location":"archive","locationless":None}[case]
    elif case in {"witness", "remote"}:
        payload["events"][0]["participant_character_ids"] = ["mira"] if case == "witness" else ["hero","remote"]
        payload["events"][0]["known_by_character_ids"] = ["hero","mira"]
    elif case in {"duplicate_alias", "normalized_alias"}:
        payload["events"].append(event("open" if case == "duplicate_alias" else "open!", location="ghost"))
    elif case == "cross_kind_alias":
        payload["npc_interactions"] = [{
            "id": "open", "actor_character_id": "hero", "target_character_id": "mira",
            "location_id": "harbor", "summary": "另一个互动"}]
    elif case == "canonical_collision":
        initial.events.append(WorldEventRecord(id="turn-1-open", turn_index=1, summary="预置未来"))
    elif case == "duplicate_effect":
        payload["flags_set"].append(update(legacy=True))
    elif case == "missing_removal":
        payload["events"][0]["flag_effects"][1] = link("ghost", "remove")
        payload["flags_remove"] = ["ghost"]
    elif case == "missing_declared":
        payload["flags_remove"] = []
    elif case == "mixed_rule":
        payload["rule_actions"] = [{"action_id":"unknown","summary":"尝试规则"}]
    elif case == "bad_cause":
        payload["events"][0]["caused_by_event_ids"] = ["ghost"]
    elif case == "historical_collision":
        payload["events"].append(event("opening-scene"))
    elif case == "over_capacity":
        initial.flags = {f"old.{i}": "keep" for i in range(200)}
        payload["events"][0]["flag_effects"] = [link()]
        payload["flags_remove"] = []
    elif case == "set_remove_same_key":
        payload["events"][0]["flag_effects"] = [link("door.locked"), link("door.locked","remove")]
        payload["flags_set"] = [update("door.locked")]
    else:
        payload["flags_set"].append(update(source="ghost"))
    before = initial.model_dump_json()
    outcome = run(world, initial, payload)
    assert outcome.status == "accepted"
    assert outcome.state.flags == initial.flags and outcome.warnings
    assert initial.model_dump_json() == before
    assert not any(r.kind in {"flag_set","flag_remove"} for r in outcome.receipts)
    if case not in {"no_event", "unrelated", "canonical_collision"}:
        assert not any(e.id == "turn-1-open" for e in outcome.state.events)
    if case == "canonical_collision":
        assert [e for e in outcome.state.events if e.id.startswith("turn-1-open")] == [
            e for e in initial.events if e.id.startswith("turn-1-open")]


@pytest.mark.parametrize("fail", [
    "none", "flag", "inventory", "relationship", "implicit_relationship",
    "undeclared_inventory", "undeclared_flag", "extra_wrong_inventory_source",
])
def test_world_flag_shared_inventory_group_is_atomic(fail):
    world = world_fixture()
    initial = initial_state(world)
    payload = {
        "events": [event(effects=[link(), link("door.locked","remove")],
                         items=[{"item_id":"coin","operation":"remove"}])],
        "flags_set": [update()], "flags_remove": ["door.locked"],
        "inventory_removals": [{"item_id":"coin","source_event_id":"open"}],
    }
    if fail == "flag":
        payload["flags_remove"] = ["absent"]
        payload["events"][0]["flag_effects"][1] = link("absent","remove")
    elif fail == "inventory":
        payload["inventory_removals"][0]["item_id"] = "absent"
        payload["events"][0]["inventory_effects"][0]["item_id"] = "absent"
    elif fail in {"relationship", "implicit_relationship"}:
        payload["relationship_changes"] = [
            {"character_id":"mira","score_delta":5,
             **({"source_event_id":"open"} if fail == "relationship" else {})}]
    elif fail == "undeclared_inventory":
        payload["events"][0]["inventory_effects"] = []
    elif fail == "undeclared_flag":
        payload["events"][0]["flag_effects"] = []
        payload["flags_remove"] = [{"key":"door.locked","source_event_id":"open"}]
    elif fail == "extra_wrong_inventory_source":
        payload["inventory_removals"].append({"item_id":"coin","source_event_id":"ghost"})
    outcome = run(world, initial, payload)
    if fail in {"none", "relationship", "implicit_relationship"}:
        assert not outcome.warnings
        if fail != "none":
            assert outcome.state.relationships[0].score == 5
            assert outcome.state.relationships[0].evidence_event_ids == ["turn-1-open"]
            assert any(r.kind == "player_relationship" for r in outcome.receipts)
        assert outcome.state.flags == {"door.open":"yes","untouched":"old"}
        assert outcome.state.inventory == []
        source = next(e for e in outcome.state.events if e.id == "turn-1-open")
        assert source.flag_effects and source.inventory_effects
        from app.services.narrative_consistency import AcceptedNarrativeContext, reconcile_story_turn
        assert reconcile_story_turn(opening(), AcceptedNarrativeContext(
            world, initial, StateDelta.model_validate({"time_advance_minutes":0, **payload}),
            outcome.state, proposal_receipts=outcome.receipts)) == opening()
    else:
        assert outcome.state.flags == initial.flags
        assert outcome.state.inventory == initial.inventory
        assert outcome.state.relationships == initial.relationships
        assert outcome.warnings
        assert not any(e.id == "turn-1-open" for e in outcome.state.events)


def test_world_flag_sequential_changes_and_unrelated_relationship():
    world = world_fixture()
    initial = initial_state(world)
    payload = {
        "events": [
            event("first",[link("door.open",value="")],participants=("hero",)),
            event("second",[link("door.open",value="yes")],participants=("hero",),causes=("first",)),
            event("third",[link("door.open","remove")],participants=("hero",),causes=("second",)),
            event("friend",participants=("hero","mira")),
        ],
        "flags_set":[update("door.open","",source="first"),update("door.open","yes",source="second")],
        "flags_remove":[{"key":"door.open","source_event_id":"third"}],
        "relationship_changes":[{"character_id":"mira","score_delta":5,"source_event_id":"friend"}],
    }
    outcome = run(world,initial,payload)
    assert not outcome.warnings
    assert outcome.state.flags == initial.flags
    assert outcome.state.relationships[0].score == 5
    records = [e.flag_effects[0] for e in outcome.state.events if e.flag_effects]
    assert [(r.before_value,r.after_value) for r in records] == [(None,""),("","yes"),("yes",None)]
    from app.services.narrative_consistency import AcceptedNarrativeContext, reconcile_story_turn
    assert reconcile_story_turn(opening(),AcceptedNarrativeContext(
        world,initial,StateDelta.model_validate({"time_advance_minutes":0,**payload}),
        outcome.state,proposal_receipts=outcome.receipts)) == opening()


def test_world_flag_old_overcapacity_explicit_removal_without_eviction():
    world = world_fixture()
    initial = initial_state(world)
    initial.flags = {f"old.{i}":"keep" for i in range(205)}
    outcome = run(world,initial,{
        "events":[event(effects=[link("old.0","remove")])],"flags_remove":["old.0"],
    })
    assert not outcome.warnings
    assert outcome.state.flags == {k:v for k,v in initial.flags.items() if k!="old.0"}


def test_world_flag_independent_groups_and_rejected_causal_parent():
    world = world_fixture()
    initial = initial_state(world)
    outcome = run(world, initial, {
        "events": [
            event("bad", [link("bad"),link("absent","remove")]),
            event("dependent",[link("dependent")],causes=("bad",)),
            event("good",[link("good")]), event("independent")],
        "flags_set":[update("bad",source="bad"),update("dependent",source="dependent"),
                     update("good",source="good")],
        "flags_remove":["absent"],
    })
    assert outcome.state.flags == {**initial.flags, "good":"yes"}
    assert {e.id for e in outcome.state.events} == {
        "opening-scene","turn-1-good","turn-1-independent"}


def test_world_flag_replay_old_save_and_capacity_exchange():
    world = world_fixture()
    initial = initial_state(world)
    initial.flags = {f"old.{i}":"keep" for i in range(200)}
    payload = {"events":[event(effects=[link(),link("old.0","remove")])],
               "flags_set":[update(legacy=True)],"flags_remove":["old.0"]}
    first = run(world,initial,payload)
    assert not first.warnings and len(first.state.flags) == 200
    assert first.state.flags["door.open"] == "yes" and "old.0" not in first.state.flags
    assert initial.flags["old.0"] == "keep"
    stale, warnings = apply_state_delta(world,first.state,StateDelta.model_validate(payload),1)
    assert stale.flags == first.state.flags and warnings
    replay = run(world,first.state,{"flags_set":[update(source="turn-1-open")]},2)
    assert replay.state.flags == first.state.flags and replay.warnings
    old = WorldState.model_validate({"schema_version":13,
        "flags": {**{f"old.{i}":"keep" for i in range(205)},"bad key":"legacy"},
        "events":[{"id":"old","turn_index":0,"summary":"旧记录"}]})
    assert old.events[0].flag_effects == []
    kept = run(world,old,{})
    assert kept.state.flags == old.flags
    fallback = build_fallback_state_delta(GameTurnRequest(
        world=world,world_state=initial,history=[],player_action="开门"))
    assert not fallback.flags_set and not fallback.flags_remove


@pytest.mark.parametrize("case",["accepted","legacy","no_evidence","historical","rejected",
    "partial","duplicate","replaced","removed","altered_flag","exchange"])
def test_world_flag_real_api_fake_provider_and_reload(tmp_path,monkeypatch,case):
    from fastapi.testclient import TestClient
    from app import main as main_module
    from app.repositories.sessions import create_session
    from app.schemas import StoryDirectorOutput
    from app.services import story_director,jev_simulation
    from app.services.decision_router import ActionRoute
    from app.services.llm_client import ModelResult
    monkeypatch.setenv("EDEN_DATABASE_PATH",str(tmp_path/"flag.db"))
    world = world_fixture()
    created = create_session(world,opening())
    sid,initial = created["session_id"],created["world_state"]
    draft = StoryTurn(chapter="门已打开",narration="港口的门现在打开了。",
                      speaker_name="米拉",speaker_role="伙伴",dialogue="门已打开。")
    payload = {"time_advance_minutes":0,"events":[event(effects=[link()])],
               "flags_set":[update()]}
    if case == "legacy":
        payload["flags_set"] = [update(legacy=True)]
    elif case == "no_evidence":
        payload["events"] = [event()]
    elif case == "historical":
        payload["flags_set"] = [update(source="opening-scene")]
    elif case == "rejected":
        payload["events"][0]["location_id"] = "ghost"
    elif case == "partial":
        payload["events"][0]["flag_effects"].append(link("absent","remove"))
        payload["flags_remove"] = ["absent"]
    elif case == "duplicate":
        payload["flags_set"].append(update(legacy=True))
    elif case == "exchange":
        payload["events"][0]["flag_effects"].append(link("door.locked","remove"))
        payload["events"][0]["caused_by_event_ids"] = ["turn-1-lock"]
        payload["flags_remove"] = [{"key":"door.locked","source_event_id":"open"}]
    output = StoryDirectorOutput.model_validate({"turn":draft.model_dump(),"state_delta":payload})
    seed = StoryDirectorOutput.model_validate({"turn":opening().model_dump(),"state_delta":{
        "time_advance_minutes":0,"events":[event("lock",[link("door.locked")])],
        "flags_set":[update("door.locked",source="lock")]}})
    calls=[]
    class FakeClient:
        configured=True
        async def complete(self,messages,**kwargs):
            calls.append(messages)
            chosen=seed if case=="exchange" and len(calls)==1 else output
            return ModelResult(content=chosen.model_dump_json(),model="mock-story",
                               usage={"prompt_tokens":20,"completion_tokens":10})
    class DisabledJev:
        configured=False
        async def evaluate(self,*args,**kwargs):
            raise AssertionError("No real JEV allowed")
    async def route(_request,*,runtime_metadata=None):
        return ActionRoute(mode="deepseek",reason="test")
    monkeypatch.setattr(story_director,"OpenAICompatibleClient",FakeClient)
    monkeypatch.setattr(jev_simulation,"JevClient",DisabledJev)
    monkeypatch.setattr(main_module,"route_player_action",route)
    if case in {"replaced","removed","altered_flag"}:
        async def altered(_world,_prior,state,_turn,*,runtime_metadata=None, dispatcher=None):
            state=state.model_copy(deep=True)
            if case=="replaced":
                next(e for e in state.events if e.id=="turn-1-open").summary="另一个事件"
            elif case=="removed":
                state.events=[e for e in state.events if e.id!="turn-1-open"]
            else:
                state.flags["door.open"]="no"
            return state,[]
        monkeypatch.setattr(main_module,"run_jev_social_simulation",altered)
    client=TestClient(main_module.app)
    if case=="exchange":
        seeded=client.post(f"/api/sessions/{sid}/turns",json={
            "player_action":"锁门","request_id":"flag-seed"})
        assert seeded.status_code==200,seeded.text
        initial=WorldState.model_validate(seeded.json()["world_state"])
        assert initial.flags=={"door.locked":"yes"}
    expected_calls=3 if case=="exchange" else 2
    expected_turn=2 if case=="exchange" else 1
    ephemeral=client.post("/api/game/turn",json={
        "world":world.model_dump(mode="json"),"world_state":initial.model_dump(mode="json"),
        "history":[],"player_action":"开门"})
    saved=client.post(f"/api/sessions/{sid}/turns",json={
        "player_action":"开门","request_id":"flag-effect"})
    assert len(calls)==expected_calls
    for response in (ephemeral,saved):
        assert response.status_code==200,response.text
        data=response.json()
        expected={} if case in {"no_evidence","historical","rejected","partial","duplicate"} else {
            "door.open":"no" if case=="altered_flag" else "yes"}
        assert data["world_state"]["flags"]==expected
        if case in {"accepted","legacy","exchange"}:
            assert data["turn"]["chapter"]==draft.chapter
            source=next(e for e in data["world_state"]["events"] if e["id"]==f"turn-{expected_turn}-open")
            assert source["flag_effects"][0]["after_value"]=="yes"
            if case=="exchange":
                assert source["flag_effects"][1]["before_value"]=="yes"
                assert source["flag_effects"][1]["after_value"] is None
        else:
            assert data["turn"]["speaker_name"]=="旁白"
            assert "现在打开了" not in data["turn"]["narration"]
    duplicate=client.post(f"/api/sessions/{sid}/turns",json={
        "player_action":"开门","request_id":"flag-effect"})
    assert duplicate.status_code==409 and len(calls)==expected_calls
    loaded=client.get(f"/api/sessions/{sid}").json()
    assert loaded["turn_count"]==expected_turn
    assert loaded["world_state"]==saved.json()["world_state"]
    assert loaded["current_turn"]==saved.json()["turn"]

@pytest.mark.parametrize("effects", ["inventory", "flag", "both"])
@pytest.mark.parametrize("case", ["valid", "canonical", "implicit", "wrong_target", "duplicate",
    "old_revision", "duplicate_prior", "capacity", "ambiguous", "historical_alias", "bad_inventory",
    "bad_flag"])
def test_world_flag_mixed_player_action_atomicity(effects, case):
    from app.schemas import RelationshipRecord
    from app.services.narrative_consistency import AcceptedNarrativeContext, reconcile_story_turn
    if (effects == "inventory" and case == "bad_flag") or (effects == "flag" and case == "bad_inventory"):
        pytest.skip("not a declared effect")
    world = world_fixture()
    initial = initial_state(world)
    alias = "opening-scene" if case == "historical_alias" else "open"
    items = [{"item_id":"coin","operation":"remove"}] if effects in {"inventory","both"} else []
    flags = [link()] if effects in {"flag","both"} else []
    payload = {"events":[event(alias,effects=flags,items=items)],
               "relationship_changes":[{"character_id":"mira","score_delta":5,"source_event_id":alias}]}
    if items:
        payload["inventory_removals"]=[{"item_id":"coin","source_event_id":alias}]
    if flags:
        payload["flags_set"]=[update(source=alias)]
    if case == "canonical":
        payload["relationship_changes"][0]["source_event_id"]="turn-1-open"
    elif case in {"implicit","ambiguous"}:
        del payload["relationship_changes"][0]["source_event_id"]
        if case == "ambiguous":
            payload["events"].append(event("ambiguous"))
    elif case == "wrong_target":
        payload["relationship_changes"][0]["character_id"]="remote"
    elif case == "duplicate":
        payload["relationship_changes"].append({"character_id":"mira","score_delta":4,"source_event_id":"turn-1-open"})
    elif case == "old_revision":
        initial.relationships=[RelationshipRecord(character_id="mira",score=10,last_updated_turn=1)]
    elif case == "duplicate_prior":
        initial.relationships=[RelationshipRecord(character_id="mira",score=1),RelationshipRecord(character_id="mira",score=2)]
    elif case == "capacity":
        initial.relationships=[RelationshipRecord(character_id=f"old-{i}") for i in range(100)]
    elif case == "bad_inventory":
        payload["events"][0]["inventory_effects"][0]["item_id"]="absent"
        payload["inventory_removals"][0]["item_id"]="absent"
    elif case == "bad_flag":
        payload["flags_set"][0]["value"]="wrong"
    before = initial.model_dump_json()
    result=run(world,initial,payload)
    assert result.status=="accepted" and initial.model_dump_json()==before
    if case in {"valid","canonical","implicit"}:
        assert not result.warnings
        assert result.state.relationships[0].score==5
        assert result.state.relationships[0].evidence_event_ids==["turn-1-open"]
        assert result.state.inventory==([] if items else initial.inventory)
        assert result.state.flags==({**initial.flags,"door.open":"yes"} if flags else initial.flags)
        source=next(e for e in result.state.events if e.id=="turn-1-open")
        assert {r.kind for r in result.receipts if r.event_id==source.id}==(
            {"story_event","player_relationship"} | ({"inventory_removal"} if items else set()) |
            ({"flag_set"} if flags else set()))
        assert all(r.source_event_json==source.model_dump_json()
                   for r in result.receipts if hasattr(r,"source_event_json"))
        assert reconcile_story_turn(opening(),AcceptedNarrativeContext(
            world,initial,StateDelta.model_validate({"time_advance_minutes":0,**payload}),
            result.state,proposal_receipts=result.receipts))==opening()
    else:
        assert result.warnings
        assert result.state.inventory==initial.inventory and result.state.flags==initial.flags
        assert result.state.relationships==initial.relationships
        assert not any(r.kind in {"inventory_removal","flag_set","player_relationship"} for r in result.receipts)
        assert not any(e.id=="turn-1-open" for e in result.state.events)


def test_world_flag_mixed_independent_source_and_settlement_order():
    from app.schemas import RelationshipRecord
    from app.services.narrative_consistency import AcceptedNarrativeContext,reconcile_story_turn
    world=world_fixture()
    initial=initial_state(world)
    initial.relationships=[RelationshipRecord(character_id="mira",score=98)]
    # Mixed sources execute in accepted event order, not list order.
    payload={"events":[event("first",[link("first")]),event("second",[link("second")]),
                       event("bad",items=[{"item_id":"coin","operation":"remove"}]),
                       event("independent")],
             "flags_set":[update("first",source="first"),update("second",source="second")],
             "inventory_removals":[{"item_id":"coin","source_event_id":"bad"}],
             "relationship_changes":[{"character_id":"mira","score_delta":-5,"source_event_id":"second"},
                                     {"character_id":"mira","score_delta":5,"source_event_id":"first"},
                                     {"character_id":"remote","score_delta":5,"source_event_id":"bad"},
                                     {"character_id":"mira","score_delta":-1,"source_event_id":"independent"}]}
    result=run(world,initial,payload)
    assert result.state.relationships[0].score==94
    assert result.state.relationships[0].evidence_event_ids==[
        "turn-1-first","turn-1-second","turn-1-independent"]
    assert result.state.inventory==initial.inventory
    assert result.state.flags=={**initial.flags,"first":"yes","second":"yes"}
    assert "turn-1-bad" not in {e.id for e in result.state.events}
    # Remove the invalid group to prove narrative uses actual settlement order.
    payload["events"].pop(2)
    payload["inventory_removals"]=[]
    payload["relationship_changes"].pop(2)
    result=run(world,initial,payload)
    assert not result.warnings
    assert reconcile_story_turn(opening(),AcceptedNarrativeContext(
        world,initial,StateDelta.model_validate({"time_advance_minutes":0,**payload}),
        result.state,proposal_receipts=result.receipts))==opening()


@pytest.mark.parametrize("case", ["valid","invalid","duplicate","stale","insert_failure","retry"])
def test_world_flag_mixed_api_commit_and_runtime(tmp_path,monkeypatch,case):
    import sqlite3
    from fastapi.testclient import TestClient
    from app import main as main_module
    from app.database import get_connection
    from app.domain.runtime import load_persisted_runtime_metadata
    from app.repositories.sessions import create_session,get_session
    from app.schemas import CacheMetrics
    from app.services.decision_router import ActionRoute
    monkeypatch.setenv("EDEN_DATABASE_PATH",str(tmp_path/"mixed.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD","10")
    world=world_fixture()
    created=create_session(world,opening())
    sid=created["session_id"]
    draft=StoryTurn(chapter="交易成功",narration="米拉十分感激，门开了，得到了硬币。",
                    speaker_name="米拉",speaker_role="伙伴",dialogue="谢谢。")
    payload={"time_advance_minutes":0,
        "events":[event(effects=[link()],items=[{"item_id":"coin","operation":"add","quantity":1}])],
        "flags_set":[update()],
        "inventory_additions":[{"item_id":"coin","name":"硬币","quantity":1,"source_event_id":"open"}],
        "relationship_changes":[{"character_id":"mira","score_delta":5,"source_event_id":"open"}]}
    if case in {"invalid","retry"}:
        payload["relationship_changes"][0]["character_id"]="remote"
    if case=="duplicate":
        payload["relationship_changes"].append(payload["relationship_changes"][0].copy())
    calls=[]
    async def route(request,*,runtime_metadata=None):
        return ActionRoute(mode="deepseek",reason="test")
    async def story(request,*,runtime_metadata=None):
        calls.append(request.world_state.turn_index)
        if case=="stale":
            with get_connection() as db:
                db.execute("UPDATE game_sessions SET turn_count=1 WHERE id=?",(sid,))
        return draft,StateDelta.model_validate(payload),"mock",CacheMetrics(estimated_cost_usd=0.25)
    async def social(world,previous,state,turn_index,*,runtime_metadata=None, dispatcher=None):
        return state,[]
    monkeypatch.setattr(main_module,"route_player_action",route)
    monkeypatch.setattr(main_module,"direct_story_turn",story)
    monkeypatch.setattr(main_module,"run_jev_social_simulation",social)
    client=TestClient(main_module.app,raise_server_exceptions=False)
    def rows():
        with get_connection() as db:
            return (dict(db.execute("SELECT * FROM game_sessions WHERE id=?",(sid,)).fetchone()),
                    [tuple(r) for r in db.execute("SELECT * FROM session_turns WHERE session_id=?",(sid,))])
    before=rows()
    if case=="insert_failure":
        with get_connection() as db:
            db.execute("CREATE TRIGGER mixed_failure BEFORE INSERT ON session_turns BEGIN SELECT RAISE(ABORT,'mixed failed'); END")
    req={"player_action":"交易","request_id":"mixed"}
    result=client.post(f"/api/sessions/{sid}/turns",json=req)
    if case=="stale":
        assert result.status_code==409
        after=rows()
        assert after[0]["runtime_metadata_json"]==before[0]["runtime_metadata_json"]
        assert after[0]["world_state_json"]==before[0]["world_state_json"] and not after[1]
        return
    if case=="insert_failure":
        assert result.status_code==500 and rows()==before
        with get_connection() as db:
            db.execute("DROP TRIGGER mixed_failure")
        result=client.post(f"/api/sessions/{sid}/turns",json=req)
    assert result.status_code==200,result.text
    data=result.json()
    accepted=case in {"valid","insert_failure"}
    if accepted:
        assert data["turn"]["chapter"]==draft.chapter
        assert data["world_state"]["inventory"][0]["quantity"]==1
        assert data["world_state"]["flags"]=={"door.open":"yes"}
        assert data["world_state"]["relationships"][0]["score"]==5
    else:
        assert data["turn"]["speaker_name"]=="旁白"
        assert not data["world_state"]["inventory"] and not data["world_state"]["flags"]
        assert not data["world_state"]["relationships"]
    snapshot=get_session(sid)
    assert snapshot["world_state"].model_dump(mode="json")==data["world_state"]
    assert snapshot["runtime_metadata"].total_calls==1
    assert snapshot["runtime_metadata"].total_estimated_cost_usd==0.25
    assert load_persisted_runtime_metadata(rows()[0]["runtime_metadata_json"])==snapshot["runtime_metadata"]
    committed=rows()
    assert client.post(f"/api/sessions/{sid}/turns",json=req).status_code==409
    assert rows()==committed
    if case=="retry":
        payload["relationship_changes"][0]["character_id"]="mira"
        second=client.post(f"/api/sessions/{sid}/turns",json={"player_action":"再试","request_id":"mixed-retry"})
        assert second.status_code==200,second.text
        assert second.json()["world_state"]["relationships"][0]["score"]==5
        assert second.json()["world_state"]["inventory"][0]["quantity"]==1
        assert get_session(sid)["runtime_metadata"].total_calls==2

