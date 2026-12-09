"""D12/D13: real local F3/F4, saved HTTP and bounded workload; no providers."""
from copy import deepcopy
from collections import Counter
from time import perf_counter
import pytest
from app.schemas import CharacterProfile, NPCScheduleEntry, WorldFaction
from app.services.oae_organization import CONFIG, policies
from app.services.oae2_batch import batch_limit, apply_due, validate_snapshot
from app.services import oae2_opportunity as work, oae2_order_opportunity as orders
from app.services.oae2_compaction import compact_saved_state, merit_bases
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import migrate_world_state
from app.repositories.sessions import get_session, append_turn
from test_oae2_compaction import saved
from test_oae2_opportunity import case as work_case
from test_oae2_order_opportunity import case as order_case
from test_oae2_lifecycle import primary
from test_oae_operations import OPENING
from test_local_npc_behavior import offline

SCOPE=("ephemeral","ephemeral")


def add_producers(world, count, template, *, minutes=30, demand=100):
    orgs=world.world_bible.mechanics[CONFIG]["organizations"]
    for i in range(count):
        fid,actor=f"prod-{i:02}",f"employee-{i:02}"
        world.world_bible.factions.append(WorldFaction(id=fid,name=f"合成企业{i}",goal="生产",resources=["原料","成果"]))
        world.world_bible.characters.append(CharacterProfile(id=actor,name=f"合成职员{i}",
            faction_ids=[fid],simulation_tier="supporting",
            daily_schedule=[NPCScheduleEntry(id="work",start_minute=0,end_minute=1440,location_id="port",activity="经营")]))
        p=deepcopy(template)
        p["assignments"]={actor:"clerk"}
        p.pop("governance",None)
        p["decision"]={"action_cost":1,"organization_weight":10,"personal_weight":0}
        p["opportunities"]["local"].update(minutes=minutes,cooldown=15,
            inputs={"原料":1},outputs={"成果":1},demand={"成果":demand},
            ability_attribute=None,minimum_ability=0)
        p["merit"]={"report_to_members":False}
        orgs[fid]=p
    return world


def many(count,*,minutes=30,demand=100,batch=None):
    world,_=work_case(second=False)
    orgs=world.world_bible.mechanics[CONFIG]["organizations"]
    template=deepcopy(orgs["guild"])
    orgs["guild"].pop("opportunities")
    orgs["guild"]["governance"]["autonomous"]=False
    if batch is not None:
        world.world_bible.mechanics[CONFIG]["economic_batch_size"]=batch
    add_producers(world,count,template,minutes=minutes,demand=demand)
    state=create_initial_world_state(world,OPENING)
    for r in state.faction_states:
        if r.faction_id.startswith("prod-"):
            r.resource_levels={"原料":100,"成果":0}
    return world,state


def current(state):
    return [r for r in [*work.records(state),*orders.records(state)] if r.turn==state.turn_index]


def tick(world,state,minutes=15):
    baseline=primary(world,state,minutes)
    result=apply_due(world,state,baseline,scope=SCOPE)
    return result


def test_batch_uses_existing_f3_and_16_active_projects():
    world,state=many(16,minutes=120)
    assert batch_limit(world)==4
    for _ in range(4):
        state=tick(world,state)
        assert len(current(state))==4
    starts,ends=work.history(state)
    assert len(starts)==16 and not ends
    assert len({r.actor for r in starts.values()})==16
    assert len({r.faction for r in starts.values()})==16
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state
    for _ in range(8):
        state=tick(world,state)
        assert len(current(state))<=4
    assert sum(r.resource_levels["成果"] for r in state.faction_states if r.faction_id.startswith("prod-"))>=16


def test_legacy_and_explicit_batch_cap(offline,monkeypatch):
    world,initial=many(6,batch=1)
    sid,call=saved(offline,monkeypatch,world,initial)
    state=call()
    assert len(current(state))==1
    world,initial=many(6,batch=4)
    sid,call=saved(offline,monkeypatch,world,initial)
    state=call(request_id="batch-1")
    assert len(current(state))==4
    turn=state.turn_index
    call(request_id="batch-1",expected=409)
    assert get_session(sid)["world_state"]==state
    assert get_session(sid)["turn_count"]==turn
    # The same valid-shaped batch is forbidden by a world with a lower budget.
    low=world.model_copy(deep=True)
    low.world_bible.mechanics[CONFIG]["economic_batch_size"]=1
    with pytest.raises(ValueError,match="batch exceeds"):
        validate_snapshot(low,state)
    for _ in range(5):
        state=call()
        assert len(current(state))<=4
    assert len({r.faction for r in work.records(state)})==6


def test_mixed_order_and_production_share_budget(offline,monkeypatch):
    world,initial=order_case()
    world.world_bible.mechanics[CONFIG]["economic_batch_size"]=4
    world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["governance"]["autonomous"]=False
    template=work_case(second=False)[0].world_bible.mechanics[CONFIG]["organizations"]["guild"]
    add_producers(world,4,template)
    state=create_initial_world_state(world,OPENING)
    state.npc_relationships=initial.npc_relationships
    for r in state.faction_states:
        if r.faction_id.startswith("prod-"):
            r.resource_levels={"原料":100,"成果":0}
    _,call=saved(offline,monkeypatch,world,state)
    for _ in range(8):
        state=call()
        assert len(current(state))<=4
        validate_snapshot(world,state)
    assert any(r.stage=="delivered" for r in orders.records(state))
    assert any(r.stage=="success" for r in work.records(state))
    assert state.entity_attributes["faction:guild"]["money"]==40
    assert state.entity_attributes["faction:buyer"]["money"]==0


def test_scaled_long_run_bounded_retained_receipts_and_exact_stocks():
    world,state=many(8,minutes=15,demand=9)
    start=perf_counter()
    peak_receipts=0
    for _ in range(65):
        state=tick(world,state,30)
        state=compact_saved_state(world,state)
        peak_receipts=max(peak_receipts,len(work.records(state)))
        rows=[r for r in state.faction_states if r.faction_id.startswith("prod-")]
        if all(r.resource_levels["成果"]==9 for r in rows):
            break
    elapsed=perf_counter()-start
    assert len(rows)==8
    assert all(r.resource_levels=={"原料":91,"成果":9} for r in rows)
    assert peak_receipts<work.MAX_RECEIPTS
    assert merit_bases(state)
    assert all(work.merit(state,r.faction_id,"employee-"+r.faction_id[-2:])==36 for r in rows)
    assert all(work.merit(state,r.faction_id,"employee-"+r.faction_id[-2:],viewer="hero")==0 for r in rows)
    assert len(state.events)<=200
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state
    print(f"D13 workload: organizations={len(rows)} settlements=72 turns={state.turn_index} "
          f"peak_receipts={peak_receipts} snapshot_bytes={len(state.model_dump_json().encode())} seconds={elapsed:.2f}")


def test_dynamic_organization_directory_exceeds_old_16_identity_limit():
    from app.services import oae2_lifecycle as life
    from app.services.npl3_spawn import project_world
    from test_oae2_lifecycle import case as life_case, player, total
    world,state=life_case("现代企业",autonomous=False)
    # Four separately reviewed roots. Each root has a maximum of eight children;
    # the old global limit was sixteen, independent of the root's own cap.
    b=world.world_bible
    original=deepcopy(b.mechanics[CONFIG]["organizations"]["guild"])
    root=deepcopy(b.mechanics[life.CONFIG]["roots"]["guild"])
    hero=next(c for c in b.characters if c.id=="hero")
    for i in range(3):
        fid=f"root-{i}"
        hero.faction_ids.append(fid)
        b.factions.append(WorldFaction(id=fid,name=f"母公司{i}",goal="经营",resources=["资金"]))
        b.mechanics[CONFIG]["organizations"][fid]={**deepcopy(original),"assignments":{"hero":"manager"}}
        b.mechanics[life.CONFIG]["roots"][fid]=deepcopy(root)
    state=create_initial_world_state(world,OPENING)
    before=total(state)
    for i in range(17):
        fid=["guild","root-0","root-1","root-2"][i%4]
        state=player(world,state,f"组织演化 创建 {fid} organization 子公司{i}")
    assert len(life.records(state))==17
    assert len(project_world(world,state).world_bible.factions)==21
    assert total(state)==before
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state
