"""Shared saved HTTP exit scenarios. Fake only the planning/narrative ports;
all authorization, confirmation, effects, solver, querying and SQLite are real.
Representative configurations are test fixtures, not shipped presets.
"""
import json
from types import SimpleNamespace
import pytest
from app import main as api
from app.schemas import StateDelta,CacheMetrics,WorldState,WorldLocation,InventoryAddition
from app.repositories.sessions import create_session,get_session
from app.services import npl3_configuration as design,npl3_mechanism as m,npl3_effects as effects
from app.services.state_transition import migrate_world_state
from app.services.decision_router import ActionRoute
from test_npl3_configuration import FakeJev,OfflineJev
from test_npl3_mechanism import OPENING,const,balance,base_spec
from test_npl3_effects import world_case,bundle,credit,mods,modifier,template
from test_local_npc_behavior import offline


class Driver:
    def __init__(self,offline,monkeypatch,world):
        self.client=offline
        self.world=world
        self.sid=create_session(world,OPENING)["session_id"]
        self.path=f"/api/sessions/{self.sid}"
        self.planner=OfflineJev()
        self.delta=StateDelta(time_advance_minutes=15)
        monkeypatch.setattr(api,"JevClient",lambda:self.planner)
        monkeypatch.setattr(design,"check_runtime_budget",lambda *a,**k:SimpleNamespace(allowed=True,estimated_cost_usd=.001))
        async def story(*args,**kwargs):
            return OPENING,self.delta,"local-fallback",CacheMetrics()
        monkeypatch.setattr(api,"direct_story_turn",story)
        actual_route=api.route_player_action
        async def route(request, *, runtime_metadata=None):
            if request.player_action=="我想与在场同伴谈谈近况":
                return ActionRoute("deepseek","no_unambiguous_local_rule",disposition="display")
            return await actual_route(request,runtime_metadata=runtime_metadata)
        monkeypatch.setattr(api,"route_player_action",route)

    @property
    def state(self):
        return get_session(self.sid)["world_state"]

    def panel(self):
        r=self.client.get(self.path+"/mechanisms")
        assert r.status_code==200,r.text
        data=r.json()
        assert data["revision"]==self.state.turn_index
        return data

    def item(self,key):
        return next(i for i in self.panel()["items"] if i["key"]=="live-"+key)

    def configure(self,key,text,spec=None):
        before=self.state
        self.planner=FakeJev({"status":"exact","spec_json":json.dumps(spec or {}),
            "explanation":"合成测试规划结果，实际执行由规则决定。","differences":[]})
        if spec is None:
            self.planner.configured=False
        r=self.client.post(self.path+"/mechanisms/design",json={"key":key,"text":text})
        assert r.status_code==200,r.text
        data=r.json()
        assert data["status"]=="exact" and data["offer"],data
        assert self.planner.calls==(1 if spec is not None else 0)
        assert self.state==before
        assert not any(i["key"]=="live-"+key for i in self.panel()["items"])
        self.turn(data["offer"]["command"])
        assert self.state.entity_attributes==before.entity_attributes
        assert self.item(key)["configuration"]==data["offer"]["configuration"]
        return self.state

    def turn(self,action,*,ok=True,request_id=None):
        before=self.state
        body={"player_action":action,"director_preference":"no_intervention"}
        if request_id is not None: body["request_id"]=request_id
        r=self.client.post(self.path+"/turns",json=body)
        if not ok:
            assert r.status_code==409,r.text
            assert self.state==before
            return before
        assert r.status_code==200,r.text
        after=WorldState.model_validate(r.json()["world_state"])
        assert self.state==after
        assert after.turn_index==before.turn_index+1
        return after

    def use(self,key,*,ok=True,request_id=None):
        before=self.state
        after=self.turn("机制 live-"+key+" 使用",ok=ok,request_id=request_id)
        if ok:
            assert any(e.actor_ref and e.actor_ref.id=="live-"+key and e.turn_index==after.turn_index for e in after.events)
        else:
            assert after==before
        return after

    def wait(self,minutes=15,**updates):
        self.delta=StateDelta(time_advance_minutes=minutes,**updates)
        before=m.clock(self.state)
        action="我想与在场同伴谈谈近况" if updates else f"界面行动 {self.state.turn_index} 等待 {minutes}"
        after=self.turn(action)
        assert m.clock(after)-before==minutes
        return after

    def reload(self):
        state=self.state
        assert migrate_world_state(self.world,state.model_dump(mode="json"))[0]==state
        r=self.client.get(self.path)
        assert r.status_code==200,r.text
        assert WorldState.model_validate(r.json()["world_state"])==state
        return state


def test_E01_business_real_periodic_member_orders(offline,monkeypatch):
    from test_npl3_orders import case,effect,cash,stock
    world,_=case()
    d=Driver(offline,monkeypatch,world)
    spec=bundle(effects=[effect("order_open",{"op":"member_count","key":"guild"})])
    spec["trigger"]={"kind":"period","period_minutes":1440,"phase_minute":495}
    d.configure("order","每天按当前企业员工数生成真实采购订单",spec)
    d.configure("deliver","交付实际订单货物",bundle(effects=[effect("order_deliver")]))
    opened=d.wait()
    assert cash(opened,"guild")==20 and cash(opened,"buyer")==10
    delivered=d.use("deliver")
    assert cash(delivered,"guild")==30 and stock(delivered,"guild")==48 and stock(delivered,"buyer")==52
    d.use("deliver",ok=False)
    d.reload()


def test_E02_refund_actual_rule_receipt(offline,monkeypatch):
    world,_=world_case()
    world.world_bible.mechanics["actions"]["train"]["costs"]=[{"role":"actor","attribute":"money","op":"add","value":-4}]
    d=Driver(offline,monkeypatch,world)
    spec=base_spec(amount={"op":"abs","args":[{"op":"event_delta","key":"money"}]},
        trigger={"kind":"event","event_type":"rule_action","event_rule_id":"train","event_outcome":"success"})
    d.configure("refund","练习真实消耗的资金全部返还",spec)
    after=d.turn("练习",request_id="practice-refund")
    assert balance(after)==20 and after.entity_attributes["character:hero"]["skill"]==1
    assert d.item("refund")["count"]==1
    d.turn("练习",ok=False,request_id="practice-refund")
    d.reload()


def test_E03_local_daily_signin_no_model_and_pause(offline,monkeypatch):
    world,_=world_case()
    d=Driver(offline,monkeypatch,world)
    d.configure("daily","每天增加5资金")
    assert balance(d.wait(720))==20
    assert balance(d.wait(720))==25
    assert d.item("daily")["count"]==1
    d.turn("机制 live-daily 暂停")
    for _ in range(2): d.wait(720)
    assert balance(d.reload())==25
    d.turn("机制 live-daily 恢复")
    for _ in range(2): d.wait(720)
    assert balance(d.reload())==30 and d.item("daily")["count"]==2


def test_E04_hundredfold_real_work(offline,monkeypatch):
    from test_objective_work import mechanics
    world,_=world_case()
    world.world_bible.mechanics=mechanics()
    world.world_bible.mechanics["attributes"]["energy"]["default"]=100
    world.world_bible.mechanics["attributes"]["progress"].update(default=0,maximum=1000)
    world.world_bible.mechanics["actions"]["practice"]["minutes"]=2
    d=Driver(offline,monkeypatch,world)
    d.configure("speed","真实修炼进度乘100，资源照常扣除",
        mods(modifier("objective_work.base_rate","multiply_bp",1000000,rule="practice")))
    after=d.turn("练习")
    assert after.entity_attributes["character:hero"]=={"energy":98,"progress":200}
    d.turn("机制 live-speed 暂停")
    assert d.turn("练习").entity_attributes["character:hero"]=={"energy":96,"progress":202}
    d.reload()


def test_E06_draw_real_reward_and_pity(offline,monkeypatch):
    world,_=world_case()
    d=Driver(offline,monkeypatch,world)
    d.configure("draw","抽奖，第二次保底稀有奖励",bundle(rewards={
        "pity_after":2,"pity_id":"rare","options":[
            {"id":"common","weight":const(1),"effects":[credit("money",2,random_max=const(5))]},
            {"id":"rare","weight":const(0),"effects":[credit("money",20)]}]}))
    first=d.use("draw",request_id="draw-first")
    assert 22<=balance(first)<=25
    d.reload()
    d.use("draw",ok=False,request_id="draw-first")
    second=d.use("draw")
    assert balance(second)==balance(first)+20
    assert d.item("draw")["last_reward"]=="rare"
    d.reload()


def test_E07_E08_exchange_and_consumption(offline,monkeypatch):
    world,_=world_case()
    world.world_bible.entities=[template("ore","asset")]
    d=Driver(offline,monkeypatch,world)
    d.configure("exchange","支付7资金，得到3技能和2资金",bundle(
        costs=[dict(kind="debit",attribute="money",amount=const(7))],
        effects=[credit("skill",3),credit("money",2)]))
    state=d.use("exchange")
    assert balance(state)==15 and state.entity_attributes["character:hero"]["skill"]==3
    d.configure("mint","生成已审核矿石",bundle(effects=[dict(kind="create_asset",template_id="ore")]))
    d.use("mint")
    d.configure("devour","吞噬一份矿石增加4技能",bundle(
        costs=[dict(kind="consume_asset",template_id="ore")],effects=[credit("skill",4)]))
    state=d.use("devour")
    assert state.entity_attributes["character:hero"]["skill"]==7
    assert not effects.owned_assets(world,state,"hero","ore")
    d.use("devour",ok=False)
    d.reload()


def test_E09_E10_growth_unlock_and_copy(offline,monkeypatch):
    world,_=world_case()
    world.world_bible.entities=[template("talent","ability","train")]
    d=Driver(offline,monkeypatch,world)
    d.configure("growth","每次增加5经验，达到2级后可获得练习能力",bundle(
        growth={"experience":const(5),"thresholds":[5,20]},
        effects=[dict(kind="create_asset",template_id="talent",minimum_level=2)]))
    first=d.use("growth")
    assert d.item("growth")["experience"]==5 and d.item("growth")["level"]==2
    assert d.panel()["abilities"]==[]
    assert not effects.ability_rule_available(world,first,"hero","train")
    second=d.use("growth")
    assert effects.ability_rule_available(world,second,"hero","train")
    d.configure("copy","复制已有永久练习能力",bundle(effects=[dict(kind="copy_asset",template_id="talent")]))
    copied=d.use("copy")
    assert len(effects.owned_assets(world,copied,"hero","talent"))==2
    assert len(d.panel()["abilities"])==2 and all(a["remaining_minutes"] is None for a in d.panel()["abilities"])
    assert d.turn("练习").entity_attributes["character:hero"]["skill"]==1
    d.reload()


def test_E11_real_native_entities(offline,monkeypatch):
    from test_npl3_spawn import case,config,ID,ORG,LOC
    from app.services.npl3_spawn import project_world,CONFIG
    world,_=case()
    world.world_bible.entities[0].components[CONFIG].data["repeat_limit"]=2
    d=Driver(offline,monkeypatch,world)
    d.configure("summon","召唤审核过的工匠、组织和地点，可两次",config())
    first=d.use("summon")
    assert "character:"+ID in first.entity_attributes
    second=d.use("summon")
    projected=project_world(world,second)
    assert len([c for c in projected.world_bible.characters if c.id.startswith("npl3spawn-")])==2
    assert len([f for f in projected.world_bible.factions if f.id.startswith("npl3spawn-")])==2
    assert len([l for l in projected.world_bible.locations if l.id.startswith("npl3spawn-")])==2
    d.use("summon",ok=False)
    d.reload()


def test_E12_private_insight(offline,monkeypatch):
    from test_npl3_insight import case,spec,notice
    from app.services.actor_evidence import actor_known_events
    world,_=case()
    d=Driver(offline,monkeypatch,world)
    d.configure("insight","使用已有洞察授权查看米拉的秘密",spec("secret"))
    before=d.state
    after=d.use("insight")
    assert "隐秘的约定" in notice(after).summary and notice(after).known_by_character_ids==["hero"]
    assert notice(after) not in actor_known_events(after,"mira")
    assert after.entity_attributes==before.entity_attributes
    d.reload()


def test_E13_E18_forecast_and_probability(offline,monkeypatch):
    from test_npl3_advanced import action,receipt
    world,_=world_case()
    world.world_bible.mechanics["actions"]["train"]["success_percent"]=0
    d=Driver(offline,monkeypatch,world)
    d.configure("luck","将练习真实成功概率修正为100%",mods(modifier("success_percent","override",100)))
    d.configure("forecast","只读预测练习的可能结果",bundle(effects=[action("forecast_rule","train")]))
    before=d.state
    forecast=d.use("forecast")
    assert forecast.entity_attributes==before.entity_attributes
    assert "100%" in receipt(forecast).summary
    assert d.turn("练习").entity_attributes["character:hero"]["skill"]==1
    d.turn("机制 live-luck 暂停")
    assert d.turn("练习").entity_attributes["character:hero"]["skill"]==1
    d.reload()


def test_E15_teleport_explored_location(offline,monkeypatch):
    from test_npl3_advanced import action
    world,_=world_case()
    world.world_bible.locations.append(WorldLocation(id="garden",name="花园",description="合成地点"))
    d=Driver(offline,monkeypatch,world)
    d.wait(current_location_id="garden")
    d.wait(current_location_id="port")
    assert "garden" in d.state.explored_location_ids
    d.configure("door","传送至已经探索的花园",bundle(effects=[action("teleport","garden")]))
    before=m.clock(d.state)
    assert d.use("door").current_location_id=="garden" and m.clock(d.state)==before
    d.reload()


def test_E16_death_and_revival(offline,monkeypatch):
    from test_npl3_life import case,cfg
    from app.services.npl3_life import dead
    world,_=case()
    d=Driver(offline,monkeypatch,world)
    d.configure("revive","死亡后使用已审核生命策略复活",cfg("life_revive"))
    assert dead(world,d.turn("冒险"))
    after=d.use("revive")
    assert not dead(world,after) and after.entity_attributes["character:hero"]["hp"]==10
    d.use("revive",ok=False)
    d.reload()


def test_E20_independent_mechanisms_stack_and_conflict(offline,monkeypatch):
    world,_=world_case()
    d=Driver(offline,monkeypatch,world)
    d.configure("a","练习效果增加1",mods(modifier("success_effects.0.value","add",1)))
    d.configure("b","练习效果再乘2",mods(modifier("success_effects.0.value","multiply_bp",20000)))
    assert d.turn("练习").entity_attributes["character:hero"]["skill"]==4
    d.turn("机制 live-a 暂停")
    assert d.turn("练习").entity_attributes["character:hero"]["skill"]==6
    d.turn("机制 live-b 暂停")
    assert d.turn("练习").entity_attributes["character:hero"]["skill"]==7
    d.reload()


def test_E14_private_farm_real_seed_and_production(offline,monkeypatch):
    from test_npl3_spaces import case,effect,CONFIG,STATE
    world,_=case(capacity=10)
    world.world_bible.entities[0].components[CONFIG].data["production"]={
        "farm":{"period_minutes":1440,"phase_minute":600,"minutes":30,
                "inputs":{"seed":2},"outputs":{"fruit":3},"output_names":{"fruit":"果实"}}}
    d=Driver(offline,monkeypatch,world)
    # The existing F3 inventory consumer validates the actual accepted source
    # event; no test mutation of saved inventory.
    seeded=d.wait(15,events=[{"id":"seed-acquisition","summary":"玩家得到种子。",
        "location_id":"port","participant_character_ids":["hero"],"known_by_character_ids":["hero"],
        "inventory_effects":[{"item_id":"seed","operation":"add","quantity":4}]}],
        inventory_additions=[{"item_id":"seed","name":"种子","quantity":4}])
    assert [(i.item_id,i.quantity) for i in seeded.inventory]==[("seed",4)]
    d.configure("enter","进入审核私有农场",bundle(effects=[effect("space_enter")]))
    d.configure("store","将实际持有的种子存入农场",bundle(effects=[effect("space_store","seed")]))
    d.configure("exit","离开农场",bundle(effects=[effect("space_exit")]))
    farm=bundle(effects=[effect("space_produce","farm")])
    farm["trigger"]={"kind":"period","period_minutes":1440,"phase_minute":600}
    d.configure("farm","每天按审核配方消耗2种子生产3果实",farm)
    d.use("enter")
    d.use("store")
    d.use("exit")
    after=d.wait(600-m.clock(d.state))
    row=next(r for r in after.entity_states if STATE in r.components)
    assert {i["item_id"]:i["quantity"] for i in row.components[STATE].data["items"]}=={"seed":2,"fruit":3}
    assert not after.inventory and after.current_location_id=="port"
    assert d.item("farm")["count"]==1
    d.reload()


@pytest.mark.parametrize("genre,resource,unit,action,rate",[
    ("modern","funds","yuan","经营",2),
    ("school","credits","credit","学习",3),
    ("ancient","grain","sack","耕作",4),
    ("cultivation","qi","breath","修炼",5),
    ("scifi","charge","cell","充能",6),
])
def test_cross_genre_distinct_accounts_rules_and_consumer(offline,monkeypatch,genre,resource,unit,action,rate):
    world,_=world_case()
    world.title=genre
    package=world.world_bible.mechanics
    package["attributes"]={resource:{"label":resource,"kind":"integer","default":20,
        "minimum":0,"maximum":1000,"unit":unit},
        "skill":{"label":"进度","kind":"integer","default":0,"minimum":0,"maximum":100}}
    package["actions"]={"work":{"label":action,"minutes":15,"success_percent":100,
        "costs":[{"role":"actor","attribute":resource,"op":"add","value":-rate}],
        "success_effects":[{"role":"actor","attribute":"skill","op":"add","value":1}]}}
    d=Driver(offline,monkeypatch,world)
    spec=base_spec(attribute_id=resource,amount={"op":"abs","args":[{"op":"event_delta","key":resource}]},
        trigger={"kind":"event","event_type":"rule_action","event_rule_id":"work","event_outcome":"success"})
    d.configure("refund",f"{action}实际消耗的{resource}全部返还",spec)
    for i in range(3):
        after=d.turn(action)
        assert after.entity_attributes["character:hero"]=={resource:20,"skill":i+1}
    assert d.item("refund")["count"]==3
    d.reload()


def test_long_run_saved_daily_and_delay_capacity(offline,monkeypatch):
    """Real accepted turns + SQLite, bounded history and 16 configured mechanisms.
    Conservative pre-run guard: 100 turns in 180s and bounded snapshot size;
    this is a new NPL3-specific guard, not a replacement for older benchmarks.
    """
    import time
    from app.database import create_database_backup,restore_database_backup
    from test_npl3_configuration import OfflineJev
    world,_=world_case()
    d=Driver(offline,monkeypatch,world)
    d.configure("daily","每天增加5资金")
    # Idle reviewed delay mechanisms test worst catalogue count without
    # multiplying ordinary grants on every round; all use the same engine.
    for i in range(15):
        d.configure("delay-"+str(i),"365天后增加1资金",base_spec(amount=const(1),
            trigger={"kind":"delay","delay_minutes":365*1440}))
    assert len(d.panel()["items"])==16
    d.planner=OfflineJev()
    start=time.perf_counter()
    for i in range(100):
        state=d.wait(720)
        if i in (13,59,99):
            assert balance(state)==20+5*((i+1)//2)
            assert d.item("daily")["count"]==(i+1)//2
            d.reload()
    elapsed=time.perf_counter()-start
    assert elapsed<=180,elapsed
    assert len(state.events)<=200 and len(state.model_dump_json().encode())<=2*1024*1024
    assert all(i["count"]==0 for i in d.panel()["items"] if i["key"]!="live-daily")
    assert restore_database_backup(create_database_backup())==1
    assert d.reload()==state
    print(f"NPL3_100_TURN_SECONDS={elapsed:.3f}; SNAPSHOT_BYTES={len(state.model_dump_json().encode())}")


def test_panel_actual_cooldown_and_own_account(offline,monkeypatch):
    world,_=world_case()
    d=Driver(offline,monkeypatch,world)
    spec=base_spec(amount=const(5),trigger={"kind":"manual","cooldown_minutes":30})
    d.configure("cooldown","手动领取5资金，每次冷却30游戏分钟",spec)
    assert d.item("cooldown")["cooldown_remaining_minutes"]==0
    d.use("cooldown")
    assert d.item("cooldown")["cooldown_remaining_minutes"]==30
    assert "使用" not in d.item("cooldown")["commands"]
    assert next(r["value"] for r in d.panel()["resources"] if r["id"]=="money")==25
    d.use("cooldown",ok=False)
    d.wait(30)
    assert "使用" in d.item("cooldown")["commands"]
    assert balance(d.use("cooldown"))==30
    d.reload()
