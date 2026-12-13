from copy import deepcopy

from app.services import oae2_opportunity as work
from app.services.oae_organization import CONFIG
from app.services.organization_briefing import briefing_notices, _reconcile
from test_oae_operations import case as managed, OPENING
from test_oae2_opportunity import case, work as advance


def parallel(shared=False):
    world,state=case(second=False)
    office=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    office["offices"]["second"]={"title":"联络员","rank":20,"actions":["trade"]}
    office["assignments"]["advisor"]="second"
    actor=next(c for c in world.world_bible.characters if c.id=="advisor")
    actor.simulation_tier="core"
    worker=next(c for c in world.world_bible.characters if c.id=="worker")
    actor.daily_schedule=deepcopy(worker.daily_schedule)
    state.entity_attributes.setdefault("character:advisor",{})["money"]=80
    world.world_bible.factions[0].resources+=["线索","返单"]
    state.faction_states[0].resource_levels.update({"线索":50,"返单":20})
    stock="原料" if shared else "线索"
    office["opportunities"]["renew"]={**office["opportunities"]["local"],
        "inputs":{stock:2},"outputs":{"返单":4},"values":{stock:1,"返单":5},
        "demand":{"返单":28},"action":"trade","title":"客户续单"}
    return world,state


def test_disjoint_jobs_overlap_but_each_commits_once():
    world,state=parallel()
    for _ in range(4):
        state,_=advance(world,state)
    rows=work.records(state)
    assert [x.stage for x in rows]==["start","start","success","success"]
    assert len({x.actor for x in rows})==2
    assert state.faction_states[0].resource_levels=={"原料":48,"成果":25,"线索":48,"返单":24}
    work.validate_snapshot(world,state)


def test_shared_resource_is_not_reserved_twice():
    world,state=parallel(True)
    for _ in range(2):
        state,_=advance(world,state)
    assert len(work.records(state))==1


def test_low_stock_proposal_needs_authorized_manager_and_changes_no_stock():
    world,state=managed()
    prior=state.model_copy(deep=True)
    prior.minute_of_day=599
    state.minute_of_day=600
    snapshot=state.model_copy(deep=True)
    _,notes=briefing_notices(world,prior,state,OPENING,"",False)
    assert any("补给" in line for line in notes)
    assert state==snapshot
    world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["assignments"].pop("hero")
    assert not briefing_notices(world,prior,state,OPENING,"",False)[1]


def test_replay_wrong_report_and_historical_price():
    summary=dict(account="现金",balance=30000000,unit="CNY",
                 completed_in_retained_reports=12,by_project={"交付":6,"续单":6})
    assert "30,000,000" in _reconcile("公司账户余额仍是零，这两句不冲突。",summary)
    assert "12 项" in _reconcile("今天公司主动完成的，有回执的只有两件：交付和返单。",summary)
    wrong="账面现金仍是零，你那三千万元认购二十五份虽已结算，钱没进公司账。"
    assert "没进公司账" not in _reconcile(wrong,summary)
    old="开局公司账户余额是零，后来才有认购。"
    assert _reconcile(old,summary)==old
    personal="我的资产，账户余额为零。今天我完成的只有两件。"
    assert _reconcile(personal,summary)==personal


def test_absent_worker_does_not_block_other_work():
    from app.schemas import NPCScheduleEntry
    world,state=parallel()
    first,_=advance(world,state)
    absent=work.records(first)[0].actor
    world,state=parallel()
    actor=next(c for c in world.world_bible.characters if c.id==absent)
    actor.daily_schedule=[NPCScheduleEntry(id="short",location_id="port",start_minute=0,
        end_minute=state.minute_of_day+16,activity="早班")]
    for _ in range(4):
        state,_=advance(world,state)
    rows=work.records(state)
    assert [x.stage for x in rows]==["start","start","success"]
    assert rows[0].actor==absent
    assert rows[1].actor==rows[2].actor!=absent
    work.validate_snapshot(world,state)


def test_proposal_checks_real_input_gap_and_remaining_demand():
    world,state=managed()
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["opportunities"] = case(second=False)[0].world_bible.mechanics[CONFIG]["organizations"]["guild"]["opportunities"]
    state.faction_states[0].resource_levels={"原料":1,"成果":20}
    state.minute_of_day=600
    prior=state.model_copy(update={"minute_of_day":599})
    _,notes=briefing_notices(world,prior,state,OPENING,"",False)
    assert any("原料还差1" in line for line in notes)
    state.faction_states[0].resource_levels["成果"]=25
    assert not briefing_notices(world,prior,state,OPENING,"",False)[1]
