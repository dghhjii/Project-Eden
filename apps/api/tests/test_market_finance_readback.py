"""Reviewed company -> meeting -> native market/rights -> reload -> captured story."""
import json

from app.schemas import NPCScheduleEntry, WorldDefinition, WorldState
from app.services import ame_market, decision_router, semantic_repair, story_director, urs_rights, urs_transactions
from app.services.completion_port import ModelResult
from app.services.mock_jev_client import MockJevClient
from app.services.oae_organization import CONFIG
from scripts.f10_turn_evidence import institution_effect
from test_ame_market import base, case
from test_npl3_orders import stock
from test_structured_actions import offline, ok
from test_task_routing import choice
from test_urs_rights import pool, ref


def trader_fixture():
    world,_=case(base(traders=[dict(faction="guild",actor="worker",side="sell",quantity=10,limit_price=1)]))
    world.title="合成对白测试：白栎粮行"
    world.opening_location_id=world.world_bible.locations[0].id
    world.opening_speaker_id="worker"
    world.opening_present_ids=["hero","worker","mira"]
    organization=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    organization["offices"]["manager"]["actions"]=sorted(set(organization["offices"]["manager"]["actions"]+["other"]))
    organization["offices"]["chair"]={"title":"掌柜","rank":70,"actions":["internal_reform","trade"]}
    organization["assignments"]["hero"]="chair"
    for c in world.world_bible.characters:
        if c.id in {"worker","mira"}:
            c.daily_schedule=[NPCScheduleEntry(id="duty",start_minute=0,end_minute=1440,
                                                location_id=world.opening_location_id,activity="值守")]
    hero,mira=ref("character","hero"),ref("character","mira")
    world.world_bible.entities.append(pool("review-equity",ref("faction","guild"),
        [(hero,40),(mira,60)],["ownership","vote","revenue"],transfer_rule="consent",
        cash_attribute="money",terms={"five":{"operation":"transfer","source":hero.model_dump(mode="json"),
            "recipient":mira.model_dump(mode="json"),"units":5,"cash":3,"npc_values":{"mira":100}}}))
    return world


def test_reviewed_market_and_rights_restored_then_false_model_claim_is_reconciled(offline,monkeypatch):
    world=trader_fixture()
    draft=ok(offline.post("/api/worlds/review/compile",json={"prompt":"合成市场对白测试"}))
    world.id=draft["world"]["id"]
    root="/api/worlds/review/"+draft["draft_id"]
    edited=ok(offline.post(root+"/edit",json={"expected_revision_id":draft["revision"]["revision_id"],
                                              "world":world.model_dump(mode="json")}))
    opening=ok(offline.post(root+"/confirm",json={"expected_revision_id":edited["revision"]["revision_id"],
                                                  "confirmed":True}))
    url="/api/sessions/"+opening["session_id"]
    def current():
        return ok(offline.get(url))
    def submit(action,key):
        return ok(offline.post(url+"/turns",json={"player_action":action,"request_id":key,
                                                 "director_style":"natural_simulation"}))
    original=current()
    denied=offline.post(url+"/turns",json={"player_action":"组织 buyer 会议","request_id":"no-authority"})
    assert (denied.status_code==409 or (denied.status_code==200
            and denied.json()["execution_status"] in {"read_only","not_executed","rejected"})) and current()==original
    menu=ok(offline.get(url+"/ui-actions?institutions=true"))["actions"]
    assert "组织 guild 会议" in {row["command"] for row in menu}
    submit("组织 guild 会议","meeting")
    mid=current()
    assert institution_effect(original["world_state"],mid,"组织 guild 会议")=="meeting_held"
    submit("界面行动 1 等待 15","market-period")
    settled=current()
    world=WorldDefinition.model_validate(settled["world"])
    pre,post=(WorldState.model_validate(s["world_state"]) for s in (mid,settled))
    ame_market.validate_continuation(world,pre,post)
    trade,=ame_market.known_market_trades(world,post,"worker")
    assert trade.settled_gross_cash==12 and trade.faction_trade_cash_delta==12
    assert stock(post,"guild")-stock(pre,"guild")==-6
    assert not ame_market.known_market_trades(world,post,"hero")
    sign="权益 同意 review-equity five character:hero"
    assert sign in {o["command"] for o in ok(offline.get(url+"/ui-actions?institutions=true"))["actions"]}
    submit(sign,"explicit-consent")
    before=current()
    state=WorldState.model_validate(before["world_state"])
    journal=urs_transactions._read(world,state)[2]["review-equity"]
    holdings=urs_rights.current_entries(world,state)["review-equity"][1].holders
    assert {r.actor for r in journal}=={"hero","mira"} and any(r.settled for r in journal)
    assert {h.holder.storage_key:h.units for h in holdings}=={"character:hero":35,"character:mira":65}

    backup=offline.get("/api/system/backup")
    assert backup.status_code==200
    assert ok(offline.post("/api/system/restore",content=backup.content))["session_count"]==1 and current()==before
    actor=next(c.name for c in world.world_bible.characters if c.id=="worker")
    prompts=[]
    class Director:
        configured=True
        model="mock-readback"
        async def complete(self,messages,**kwargs):
            prompts.append(json.loads(messages[2]["content"].split("\n",1)[1]))
            return ModelResult(json.dumps({"turn":{"chapter":"核对","narration":"两人核对货簿。",
                "speaker_name":actor,"speaker_role":"账房",
                "dialogue":"库存仍须抽查。我经手那笔售出六件、当时参考价二，回执的净额写零，货款未见入账；底下人担心下雨。",
                "choices":[{"id":"bad-fact","label":"确认这笔货款已收0元"},
                           {"id":"preserve-suggestion","label":"问他雨天如何搬货"}]},
                "state_delta":{"time_advance_minutes":0,"events":[]}}),
                self.model,{"prompt_tokens":30,"completion_tokens":10})
    fake_jev=MockJevClient([choice("story",.99)])
    monkeypatch.setattr(decision_router,"JevClient",lambda:fake_jev)
    monkeypatch.setattr(story_director,"OpenAICompatibleClient",Director)
    monkeypatch.setattr(semantic_repair,"OpenAICompatibleClient",Director)
    reply=submit(f"我找{actor}当面谈谈：请说说开会后最该复核的账目，以及你自己的顾虑。","bad-readback")
    assert reply["execution_status"]=="accepted" and len(prompts)==1
    fact,=prompts[0]["director_market_trade_reports"]
    assert (fact["unit_price"],fact["settled_gross_cash"],fact["faction_trade_cash_delta"])==(2,12,12)
    assert fact["net_evaluation"] is None and "net" not in fact and fact["known_by_character_ids"]==["worker"]
    after=current()
    scene=after["current_turn"]
    assert "净额写零" not in scene["dialogue"] and "未见入账" not in scene["dialogue"]
    assert "本笔交易收入 12" in scene["dialogue"] and "不能据此判断利润" in scene["dialogue"]
    assert "库存仍须抽查" in scene["dialogue"] and "底下人担心下雨" in scene["dialogue"]
    assert "两人核对货簿" in scene["narration"]
    assert "确认这笔货款已收0元" not in str(scene["choices"]) and "问他雨天如何搬货" in str(scene["choices"])
    assert after["world_state"]["entity_attributes"]==before["world_state"]["entity_attributes"]
    assert ame_market.known_market_trades(world,WorldState.model_validate(after["world_state"]))==[trade]


def test_unrelated_large_projection_cannot_crash_or_yield_wrong_receipt(monkeypatch):
    from app.schemas import StateDelta, StoryTurn
    from app.services.narrative_consistency import AcceptedNarrativeContext, reconcile_market_readback
    from test_ame_market import advance
    world=trader_fixture()
    from app.services.state_engine import create_initial_world_state
    state=advance(world,create_initial_world_state(world))
    trade,=ame_market.known_market_trades(world,state,"worker")
    # Native Trade and the readback projection cap a fill at 100. Still
    # exercise the defensive branch if a trusted future projection changes.
    forged=trade.model_copy(update={"quantity":275})
    monkeypatch.setattr(ame_market,"known_market_trades",lambda *_:[forged])
    actor=next(c.name for c in world.world_bible.characters if c.id=="worker")
    false=StoryTurn(chapter="核账",narration="风从门边吹进来。",speaker_name=actor,speaker_role="账房",
        dialogue="我经手那笔卖出6件，回执净额为0，钱账没有进项。",choices=[])
    ctx=AcceptedNarrativeContext(world,state,StateDelta(),state)
    safe=reconcile_market_readback(false,ctx,f"我找{actor}当面谈谈刚才的市场回执。",speaker_may_report=True)
    assert "须核对可查的结算回执" in safe.dialogue
    assert "275" not in safe.dialogue and "本笔交易收入" not in safe.dialogue
