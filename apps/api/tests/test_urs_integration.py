"""URS R02–R04: actual F3, D04, cash, saved/ephemeral and bounded replay."""
from fractions import Fraction
import pytest

from app import main as api
from app.schemas import CacheMetrics, StateDelta, WorldState, NPCScheduleEntry
from app.services import urs_rights as u, urs_transactions as tx, urs_governance as ug
from app.services import oae2_governance as gov
from app.services.oae_organization import CONFIG, organization_roster, permitted
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService as F3, migrate_world_state
from app.repositories.sessions import create_session, get_session
from test_urs_rights import ref, pool, world_case
from test_oae_operations import primary, OPENING
from test_local_npc_behavior import offline

SCOPE=("ephemeral","ephemeral")
H=ref("character","hero")
M=ref("character","mira")
W=ref("character","worker")
G=ref("faction","guild")
B=ref("faction","buyer")


def wire(r):
    return r.model_dump(mode="json")


def term(op,source=None,recipient=None,units=0,cash=0,npc=None):
    return dict(operation=op,source=wire(source) if source else None,
        recipient=wire(recipient) if recipient else None,units=units,cash=cash,npc_values=npc or {})


def individual_world(genre="现代企业"):
    world=world_case()
    world.world_bible.genre=genre
    for c in world.world_bible.characters:
        c.simulation_tier="core"
        c.daily_schedule=[NPCScheduleEntry(id="work",start_minute=0,end_minute=1440,location_id="port",activity="活动")]
    return world


def amount(s,r,key="money"):
    return s.entity_attributes[r.storage_key][key]


def consent(world,before,key,term_id,principal,actor=None):
    candidate=primary(world,before,0)
    actor=actor or principal.id
    if actor=="hero":
        result,event=F3.apply_urs_rights(world,before,candidate,
            player_action=f"权益 同意 {key} {term_id} {principal.storage_key}")
    else:
        result,event=tx.settle(world,candidate,actor,(key,term_id,principal),autonomous=True)
    assert event is not None
    tx.validate_continuation(world,before,result)
    assert migrate_world_state(world,result.model_dump(mode="json"))[0]==result
    return result


@pytest.mark.parametrize("genre",["现代企业","古代商号","修仙宗门","都市共同财产"])
def test_transfer_independent_consent_cash_and_restore(genre):
    world=individual_world(genre)
    world.world_bible.entities=[pool("equity",G,[(M,100)],["ownership","revenue","vote"],
        transfer_rule="consent",cash_attribute="money",
        terms={"sale":term("transfer",M,H,60,8,{"mira":20})})]
    start=create_initial_world_state(world,OPENING)
    state=consent(world,start,"equity","sale",H)
    assert u.direct_fraction(world,state,H,G,"ownership")==0
    assert amount(state,H)==amount(start,H)
    state=consent(world,state,"equity","sale",M)
    assert u.direct_fraction(world,state,H,G,"ownership")==Fraction(3,5)
    assert u.direct_fraction(world,state,H,G,"vote")==Fraction(3,5)
    assert amount(state,H)==amount(start,H)-8
    assert amount(state,M)==amount(start,M)+8
    assert amount(state,G)==amount(start,G)
    candidate=primary(world,state,0)
    out,event=F3.apply_urs_rights(world,state,candidate,player_action="权益 同意 equity sale character:hero")
    assert event is None and out==candidate
    forged=state.model_copy(deep=True)
    forged.entity_attributes[H.storage_key]["money"]+=1
    # Last settlement must match exact prior state, including cash.
    prior=consent(world,start,"equity","sale",H)
    with pytest.raises(ValueError):
        tx.validate_continuation(world,prior,forged)


def test_approved_issue_and_actual_distribution_budget():
    world=individual_world()
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["assignments"]={"worker":"manager"}
    world.world_bible.mechanics["attributes"]["surplus"]={"label":"批准可分配额","kind":"integer","default":12,"minimum":0,"maximum":1000}
    world.world_bible.entities=[pool("equity",G,[(H,100)],["ownership","vote","revenue"],
        cash_attribute="money",distribution_budget_attribute="surplus",representatives={"guild":"manager"},
        terms={"issue":term("issue",recipient=M,units=100,cash=10,npc={"worker":30,"mira":30}),
               "div":term("distribute",cash=9,npc={"worker":30,"mira":30})})]
    start=create_initial_world_state(world,OPENING)
    state=consent(world,start,"equity","issue",H)
    state=consent(world,state,"equity","issue",M)
    state=consent(world,state,"equity","issue",G,"worker")
    assert u.direct_fraction(world,state,H,G,"ownership")==Fraction(1,2)
    assert amount(state,G)==amount(start,G)+10
    assert amount(state,M)==amount(start,M)-10
    state=consent(world,state,"equity","div",G,"worker")
    state=consent(world,state,"equity","div",H)
    state=consent(world,state,"equity","div",M)
    assert amount(state,G)==amount(start,G)+1
    assert amount(state,G,"surplus")==3
    assert amount(state,H)==amount(start,H)+5
    assert amount(state,M)==amount(start,M)-6
    assert sum(amount(state,x) for x in (H,M,G))==sum(amount(start,x) for x in (H,M,G))


def governance_world(genre="现代企业",root=False):
    world=individual_world(genre)
    for c in world.world_bible.characters:
        if c.id=="hero":
            c.faction_ids=[]
        elif c.id in {"mira","worker"}:
            c.faction_ids=list(set(c.faction_ids)|{"guild"})
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["offices"]={"director":{"title":"董事","actions":["internal_reform"],"rank":80},
                    "manager":{"title":"经理","actions":["trade","internal_reform"],"rank":40}}
    org["assignments"]={"worker":"director","mira":"manager"}
    org["governance"]={"mode":"vote","autonomous":False,"voting_minutes":240}
    rights=["root_authority"] if root else ["ownership","vote"]
    world.world_bible.entities=[pool("charter",G,[(H,1 if root else 100)],rights,
        mode="exclusive" if root else "share",governs_offices=["director"],
        board_offices=["director"],managed_offices=["manager"])]
    return world,create_initial_world_state(world,OPENING)


def command(world,before,action,ok=True):
    candidate=primary(world,before,0)
    state,event=F3.apply_oae2_governance(world,before,candidate,scope=SCOPE,player_action=action)
    if not ok:
        assert event is None and state==candidate
        return before
    assert event is not None,action
    ug.validate_continuation(world,before,state)
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state
    return state


def tick(world,before,minutes=15):
    candidate=primary(world,before,minutes)
    state,event=F3.apply_oae2_governance(world,before,candidate,scope=SCOPE)
    ug.validate_continuation(world,before,state)
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state
    return state,event


@pytest.mark.parametrize("genre,root",[("现代企业",False),("古代朝堂",True),("修仙宗门",True),("校园学生会",False)])
def test_external_root_elects_board_but_cannot_act_as_manager(genre,root):
    world,state=governance_world(genre,root)
    assert "hero" not in organization_roster(world,state,"guild")[0]
    assert not permitted(world,state,"guild","hero","trade")
    # A shareholder cannot directly fire the manager: that is the board's vote.
    command(world,state,"组织治理 罢免 guild mira",ok=False)
    state=command(world,state,"组织治理 罢免 guild worker")
    motion=gov.records(state)[-1]
    assert motion.motion.electorate=={"hero":1 if root else 100}
    state=command(world,state,f"组织治理 表决 {gov.identity(motion)} 赞成")
    state,event=tick(world,state)
    assert event and gov.records(state)[-1].status=="passed"
    assert "worker" not in organization_roster(world,state,"guild")[1]
    assert not permitted(world,state,"guild","worker","internal_reform")
    assert permitted(world,state,"guild","mira","trade")
    assert u.has_right(world,state,H,G,"root_authority" if root else "ownership")


def test_organization_is_shareholder_not_admin_parent():
    world,state=governance_world()
    # Buyer's director is a representative, not a member of the investee's board.
    s=world.world_bible.entities[0].components[u.CONFIG].data
    s["holders"]=[{"holder":wire(B),"units":100}]
    s["representatives"]={"buyer":"manager"}
    world.world_bible.entities.append(pool("parent",B,[(H,100)],["ownership","vote"]))
    state=create_initial_world_state(world,OPENING)
    assert ug.majority_control(world,state,H,G)
    assert u.indirect_ownership(world,state,H,G)==1
    assert not permitted(world,state,"guild","hero","internal_reform")
    members,offices=organization_roster(world,state,"guild")
    rule=gov._config(world,"guild","director")
    assert ug.electorate(world,state,"guild","director",members,offices,rule)=={"mira":100}
    assert ug.electorate(world,state,"guild","manager",members,offices,gov._config(world,"guild","manager"))=={"worker":1}


@pytest.mark.parametrize("saved",[False,True])
def test_real_http_external_shareholder_vote_and_own_view(offline,monkeypatch,saved):
    world,state=governance_world()
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    def call(action):
        nonlocal state
        body={"player_action":action,"director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        response=offline.post(endpoint,json=body)
        assert response.status_code==200,response.text
        state=WorldState.model_validate(response.json()["world_state"])
        return response.json()
    before_view=state.model_copy(deep=True)
    response=call("权益 查看")
    assert response["disposition"]=="display"
    assert response["reason_code"]=="local_read_only"
    assert response["execution_status"]=="read_only"
    assert response["provider_attempted"] is False
    assert state.turn_index==before_view.turn_index
    assert state.day_index==before_view.day_index
    assert state.minute_of_day==before_view.minute_of_day
    assert state.events==before_view.events
    assert state.entity_attributes==before_view.entity_attributes
    assert state.model_usage_total_calls==before_view.model_usage_total_calls
    if saved:
        assert get_session(sid)["world_state"]==before_view
        assert get_session(sid)["turn_count"]==before_view.turn_index
    assert ug.player_view(world,state)
    call("组织治理 罢免 guild worker")
    motion=gov.records(state)[-1]
    call(f"组织治理 表决 {gov.identity(motion)} 赞成")
    before=state
    call("观察")
    assert state==before
    call("等待15分钟")
    assert gov.records(state)[-1].status=="passed"
    assert not permitted(world,state,"guild","worker","internal_reform")
    if saved:
        restored=get_session(sid)["world_state"]
        assert restored==state


def test_inherit_root_only_after_actual_life_expiry():
    from app.domain.entities import EntityDefinition,EntityProvenance,ComponentInstance
    from app.services import npl3_life as life
    world=individual_world("古代王朝")
    world.world_bible.mechanics["attributes"]["hp"]={"label":"生命","kind":"integer","default":10,"minimum":0,"maximum":10}
    world.world_bible.entities=[
        EntityDefinition(ref=ref(life.KIND,"life"),name="君主寿命",provenance=EntityProvenance(note="Synthetic reviewed life"),
            components={life.CONFIG:ComponentInstance(type_id=life.CONFIG,data={
                "owner_id":"mira","health_attribute":"hp","initial_age_years":79,"lifespan_years":80})}),
        pool("throne",G,[(M,1)],["root_authority"],mode="exclusive",succession_rule="approved",
            terms={"succession":term("inherit",M,H,1)})]
    state=create_initial_world_state(world,OPENING)
    state.day_index=366
    state.minute_of_day=479
    state.world_time="第 366 天 07:59"
    assert not life.dead(world,state,"mira")
    candidate=primary(world,state,0)
    rejected,event=F3.apply_urs_rights(world,state,candidate,player_action="权益 同意 throne succession character:hero")
    assert event is None and rejected==candidate
    state=primary(world,state,1)
    assert life.dead(world,state,"mira")
    state=consent(world,state,"throne","succession",H)
    assert u.has_right(world,state,H,G,"root_authority")
    assert not u.has_right(world,state,M,G,"root_authority")
    assert not u.has_right(world,state,H,G,"ownership")


def test_group_distributions_move_cash_once_per_level_and_keep_entities_separate():
    world=individual_world()
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["assignments"]={"worker":"manager"}
    world.world_bible.mechanics["attributes"]["surplus"]={"label":"批准可分配额","kind":"integer","default":12,"minimum":0,"maximum":1000}
    world.world_bible.entities=[
        pool("subsidiary",G,[(B,100)],["ownership","vote","revenue"],cash_attribute="money",
            distribution_budget_attribute="surplus",representatives={"guild":"manager","buyer":"manager"},
            terms={"div":term("distribute",cash=9,npc={"worker":30,"mira":30})}),
        pool("parent",B,[(H,100)],["ownership","vote","revenue"],cash_attribute="money",
            distribution_budget_attribute="surplus",representatives={"buyer":"manager"},
            terms={"div":term("distribute",cash=6,npc={"mira":30})})]
    start=create_initial_world_state(world,OPENING)
    state=consent(world,start,"subsidiary","div",B,"mira")
    state=consent(world,state,"subsidiary","div",G,"worker")
    assert amount(state,G)==amount(start,G)-9
    assert amount(state,B)==amount(start,B)+9
    assert amount(state,H)==amount(start,H)
    state=consent(world,state,"parent","div",B,"mira")
    state=consent(world,state,"parent","div",H)
    assert amount(state,G)==amount(start,G)-9
    assert amount(state,B)==amount(start,B)+3
    assert amount(state,H)==amount(start,H)+6
    assert sum(amount(state,x) for x in (G,B,H))==sum(amount(start,x) for x in (G,B,H))
    assert u.indirect_ownership(world,state,H,G)==1


def test_completed_rights_journal_stays_bounded_over_48_real_clock_turns():
    world=individual_world()
    world.world_bible.entities=[pool("equity",G,[(M,100)],["ownership","vote"],transfer_rule="consent",
        cash_attribute="money",terms={"sale":term("transfer",M,H,60,8,{"mira":20})})]
    state=create_initial_world_state(world,OPENING)
    state=consent(world,state,"equity","sale",H)
    state=consent(world,state,"equity","sale",M)
    rows=[x.model_dump(mode="json") for x in state.entity_states if x.ref.kind==u.KIND]
    for _ in range(48):
        before=state
        state=primary(world,state,15)
        state,event=F3.apply_urs_rights(world,before,state)
        assert event is None
        tx.validate_continuation(world,before,state)
    assert [x.model_dump(mode="json") for x in state.entity_states if x.ref.kind==u.KIND]==rows
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state
    assert u.direct_fraction(world,state,H,G,"ownership")==Fraction(3,5)


def _pending_world():
    world=individual_world()
    world.world_bible.entities=[pool("equity",G,[(M,100)],["ownership","vote"],transfer_rule="consent",
        cash_attribute="money",terms={"sale":term("transfer",M,H,60,8,{"mira":20})})]
    return world,create_initial_world_state(world,OPENING)


def test_player_withdrawal_requires_current_principal_and_fresh_consent():
    world,start=_pending_world()
    state=consent(world,start,"equity","sale",H)
    candidate=primary(world,state,0)
    denied,event=F3.apply_urs_rights(world,state,candidate,
        player_action="权益 撤回 equity sale character:mira")
    assert denied==candidate and event is None
    reset,event=F3.apply_urs_rights(world,state,candidate,
        player_action="权益 撤回 equity sale character:hero")
    assert event is not None
    assert amount(reset,H)==amount(start,H)
    assert u.direct_fraction(world,reset,H,G,"ownership")==0
    assert migrate_world_state(world,reset.model_dump(mode="json"))[0]==reset
    state=consent(world,reset,"equity","sale",M)
    assert u.direct_fraction(world,state,H,G,"ownership")==0
    state=consent(world,state,"equity","sale",H)
    assert u.direct_fraction(world,state,H,G,"ownership")==Fraction(3,5)


def test_expired_pending_signatures_reset_without_cash_or_impersonation():
    world,start=_pending_world()
    state=consent(world,start,"equity","sale",H)
    for _ in range(2):
        state=primary(world,state,720)
    candidate=primary(world,state,1)
    reset,event=F3.apply_urs_rights(world,state,candidate)
    assert event is not None and "失效" in event.summary
    assert tx._read(world,reset)[2]["equity"][-1].reset=="expired"
    assert not tx._active(tx._read(world,reset)[2]["equity"])
    assert amount(reset,H)==amount(start,H)
    state=consent(world,reset,"equity","sale",M)
    assert u.direct_fraction(world,state,H,G,"ownership")==0
    state=consent(world,state,"equity","sale",H)
    assert amount(state,H)==amount(start,H)-8


def test_representative_replacement_invalidates_previous_consent():
    world=individual_world()
    for c in world.world_bible.characters:
        if c.id=="worker":
            c.faction_ids=list(set(c.faction_ids)|{"buyer"})
    org=world.world_bible.mechanics[CONFIG]["organizations"]["buyer"]
    org["offices"]["manager"]["rank"]=80
    org["governance"]={"mode":"vote","autonomous":False,"voting_minutes":240}
    world.world_bible.entities=[
        pool("parent",B,[(H,100)],["ownership","vote"],governs_offices=["manager"]),
        pool("subsidiary",G,[(B,100)],["ownership","vote"],transfer_rule="consent",
             cash_attribute="money",representatives={"buyer":"manager"},
             terms={"sale":term("transfer",B,H,60,8,{"mira":30,"worker":30})})]
    start=create_initial_world_state(world,OPENING)
    state=consent(world,start,"subsidiary","sale",B,"mira")
    state=command(world,state,"组织治理 交接 buyer mira worker")
    motion=gov.records(state)[-1]
    state=command(world,state,f"组织治理 表决 {gov.identity(motion)} 赞成")
    for _ in range(4):
        state,event=tick(world,state)
        if event and gov.records(state)[-1].kind=="resolution":
            break
    assert gov.records(state)[-1].status=="passed"
    assert organization_roster(world,state,"buyer")[1]=={"worker":"manager"}
    candidate=primary(world,state,0)
    denied,event=F3.apply_urs_rights(world,state,candidate,player_action="权益 同意 subsidiary sale character:hero")
    assert denied==candidate and event is None
    candidate=primary(world,state,1)
    state,event=F3.apply_urs_rights(world,state,candidate)
    assert event and tx._read(world,state)[2]["subsidiary"][-1].reset=="stale"
    assert amount(state,H)==amount(start,H)
    state=consent(world,state,"subsidiary","sale",H)
    assert u.direct_fraction(world,state,H,G,"ownership")==0
    state=consent(world,state,"subsidiary","sale",B,"worker")
    assert u.direct_fraction(world,state,H,G,"ownership")==Fraction(3,5)
    assert amount(state,B)==amount(start,B)+8


def test_real_checkpoint_rolls_back_units_cash_and_pending_signatures(offline,monkeypatch):
    from app.domain.entities import EntityDefinition,EntityProvenance,ComponentInstance
    from app.repositories import npl3_checkpoints as ck
    world,_=_pending_world()
    world.world_bible.entities.append(EntityDefinition(ref=ref(ck.KIND,"rewind"),name="回溯",
        provenance=EntityProvenance(note="Synthetic reviewed checkpoint"),
        components={ck.CONFIG:ComponentInstance(type_id=ck.CONFIG,data={"owner_id":"hero","max_turn_distance":8})}))
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    sid=create_session(world,OPENING)["session_id"]
    endpoint=f"/api/sessions/{sid}/turns"
    def call(action):
        response=offline.post(endpoint,json={"player_action":action,"director_preference":"no_intervention"})
        assert response.status_code==200,response.text
        return get_session(sid)["world_state"]
    anchor=get_session(sid)["world_state"]
    call("机制 rewind 锚定")
    state=call("权益 同意 equity sale character:hero")
    assert u.direct_fraction(world,state,H,G,"ownership")==0
    for _ in range(3):
        state=call("等待15分钟")
        if u.direct_fraction(world,state,H,G,"ownership")>0:
            break
    assert u.direct_fraction(world,state,H,G,"ownership")==Fraction(3,5)
    assert amount(state,H)==amount(anchor,H)-8
    restored=call("机制 rewind 回溯")
    assert u.direct_fraction(world,restored,H,G,"ownership")==0
    assert amount(restored,H)==amount(anchor,H)
    assert tx._read(world,restored)[2]["equity"]==[]


def test_event_pruning_does_not_erase_rights_or_block_new_settlement():
    from app.schemas import WorldEventProposal
    from app.services.state_transition import MAX_WORLD_EVENTS
    world=individual_world()
    world.world_bible.entities=[
        pool("equity",G,[(M,100)],["ownership","vote"],transfer_rule="consent",
            cash_attribute="money",terms={
                "sale":term("transfer",M,H,60,8,{"mira":20}),
                "return":term("grant",H,M,10,0,{"mira":20})})]
    start=create_initial_world_state(world,OPENING)
    state=consent(world,start,"equity","sale",H)
    state=consent(world,state,"equity","sale",M)
    original={ev.id for ev in state.events if ev.id.startswith("urs-")}
    for _ in range(MAX_WORLD_EVENTS//8+2):
        delta=StateDelta(time_advance_minutes=1,events=[
            WorldEventProposal(id=f"routine-{n}",summary="日常工作记录",participant_character_ids=["hero"],
                known_by_character_ids=["hero"]) for n in range(8)])
        outcome=F3.apply_with_outcome(world,state,delta,state.turn_index+1)
        assert outcome.status=="accepted",outcome.warnings
        state=outcome.state
    assert len(state.events)==MAX_WORLD_EVENTS
    assert not original & {e.id for e in state.events}
    assert u.direct_fraction(world,state,H,G,"ownership")==Fraction(3,5)
    state=consent(world,state,"equity","return",H)
    state=consent(world,state,"equity","return",M)
    assert len(state.events)==MAX_WORLD_EVENTS
    assert u.direct_fraction(world,state,H,G,"ownership")==Fraction(1,2)
    assert amount(state,H)==amount(start,H)-8
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state


def test_board_actually_appoints_manager_with_nonshareholder_vote():
    world,state=governance_world()
    # An actual board member, not the owner, is the sole manager elector.
    # Use a reviewed autonomous motion with a vacant manager seat.
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["assignments"].pop("mira")
    org["governance"]["autonomous"]=True
    state=create_initial_world_state(world,OPENING)
    command(world,state,"组织治理 任命 guild manager mira",ok=False)
    candidate=primary(world,state,1)
    state,event=gov.settle(world,candidate,"worker",("appoint",("guild","manager","mira")),
        scope=SCOPE,autonomous=True)
    assert event
    motion=gov.records(state)[-1]
    assert motion.motion.electorate=={"worker":1}
    key=gov.identity(motion)
    for actor in ("worker","mira"):
        before=state
        candidate=primary(world,state,1)
        state,event=gov.settle(world,candidate,actor,("ballot",(key,"yes")),scope=SCOPE,autonomous=True)
        assert event
        ug.validate_continuation(world,before,state)
    state,event=tick(world,state)
    assert event and gov.records(state)[-1].status=="passed"
    assert permitted(world,state,"guild","mira","trade")
    assert not permitted(world,state,"guild","hero","trade")


def test_sale_changes_voting_control_and_stales_old_electorate():
    world,state=governance_world()
    # External owner transfers majority to a different person while a
    # director-removal motion is open. The old electorate cannot resolve it.
    raw=world.world_bible.entities[0].components[u.CONFIG].data
    raw["transfer_rule"]="consent"
    raw["cash_attribute"]="money"
    raw["terms"]={"sale":term("transfer",H,M,60,8,{"mira":20})}
    state=create_initial_world_state(world,OPENING)
    assert ug.majority_control(world,state,H,G)
    state=command(world,state,"组织治理 罢免 guild worker")
    original=gov.records(state)[-1]
    key=gov.identity(original)
    state=consent(world,state,"charter","sale",H)
    state=consent(world,state,"charter","sale",M)
    assert not ug.majority_control(world,state,H,G)
    assert ug.majority_control(world,state,M,G)
    command(world,state,f"组织治理 表决 {key} 赞成",ok=False)
    state,event=tick(world,state)
    assert event and gov.history(state)[2][key].status=="stale"
    assert permitted(world,state,"guild","worker","internal_reform")
    state=command(world,state,"组织治理 罢免 guild worker")
    assert gov.records(state)[-1].motion.electorate=={"hero":40,"mira":60}


def test_maximum_configured_pool_count_is_bounded_and_sparse():
    world=individual_world()
    from app.domain.entities import EntityDefinition,EntityProvenance
    assets=[EntityDefinition(ref=ref("asset",f"a{n}"),name=f"资产{n}",
             provenance=EntityProvenance(note="Synthetic reviewed resource")) for n in range(u.MAX_POOLS+1)]
    world.world_bible.entities=assets+[
        pool(f"p{n}",a.ref,[(H,1)],["ownership"],mode="exclusive")
        for n,a in enumerate(assets[:u.MAX_POOLS])]
    # Test actual configuration capacity, not a fictional unlimited world.
    assert len(u.configurations(world))==u.MAX_POOLS
    world.world_bible.entities.append(pool("overflow",assets[-1].ref,[(H,1)],["ownership"],mode="exclusive"))
    with pytest.raises(ValueError,match="capacity"):
        u.configurations(world)
