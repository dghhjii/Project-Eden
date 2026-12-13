"""Fresh seven-stage WCS via actual saved HTTP, no external requests."""
import json
import pytest

from scripts.f10_turn_evidence import institution_effect
from app.schemas import WorldDefinition, WorldState
from app.services import ame_market as ame
from test_wcs_required_review import confirm, edit, review
from test_wcs_tasks import fake, wcs


@pytest.mark.parametrize("broken,code,hint", [
    ({"min_price":3}, "market_price_order", "min_price ≤ base_price"),
    ({"initial_stock":101}, "market_opening_capacity", "initial_stock≤stock_capacity"),
    ({"cash_attribute": None}, "market_requires_cash_account", "cash_attribute 必须引用"),
])
def test_wcs_stage4_market_repair_is_scoped_then_reviewed_meeting_and_trade_settle(
        fake, monkeypatch, broken, code, hint):
    client,calls,options = fake
    options["requirements"]=[
        {"description":"粮行要有真正成交的市场","capability":"market","required":True},
        {"description":"粮行要有可管理的已配置组织","capability":"organization","required":True},
    ]
    marker="PRIVATE_BROKEN_MARKET_NAME_DO_NOT_ECHO"
    old_port=wcs.OpenAICompatibleClient
    stage4_turns=[]
    class Port(old_port):
        async def complete(self,messages,*,max_tokens):
            response=await super().complete(messages,max_tokens=max_tokens)
            data=json.loads(response.content)
            if "factions" in data:
                stage4_turns.append(messages[0]["content"])
                data["factions"][0]["resources"]=["goods"]
                market={"id":"local","name":"公议粮市","resource":"goods","cash_attribute":"money",
                        "period_minutes":15,"initial_cash":100,"cash_capacity":300,
                        "initial_stock":0,"stock_capacity":100,"demand":6,
                        "min_price":2,"base_price":2,"max_price":2,
                        "traders":[{"faction":"sect","actor":"mentor","side":"sell","quantity":8,"limit_price":1}]}
                if len(stage4_turns)==1:
                    market.update(broken,name=marker)
                data.update(mechanics={},design={
                    "attributes":{"skill":{"label":"熟练度","kind":"integer","minimum":0,"default":0,"maximum":20},
                                  "money":{"label":"资金","kind":"integer","minimum":0,"default":0,"maximum":300}},
                    "actions":{"check":{"label":"核账","minutes":5,"gains":{"skill":1}},
                               "study":{"label":"习练","minutes":5,"gains":{"skill":1}}},
                    "organizations":[{"faction_id":"sect","offices":{
                        "chair":{"title":"掌柜","actions":["internal_reform"],"rank":70},
                        "clerk":{"title":"账房","actions":["trade","other"],"rank":50}},
                        "members":{"hero":"chair","mentor":"clerk"},
                        "formation":{"kinds":["organization"],"autonomous":False}}],
                    "markets":[market],
                })
            elif "characters" in data:
                data["characters"][0]["faction_ids"]=["sect"]
                data["characters"][1].update(faction_ids=["sect"],daily_schedule=[{
                    "id":"duty","start_minute":0,"end_minute":1440,
                    "location_id":"hall","activity":"值守市场和账房"}])
            response.content=json.dumps(data,ensure_ascii=False)
            return response
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)

    task,draft=review(client)
    assert len(calls)==8 and len(stage4_turns)==2 and task["status"]=="completed"
    first,second=[entry for entry in task["budget"]["charges"] if entry["stage"]==4]
    assert first["source"]==second["source"]=="reported_usage"
    assert first["charged"]>0 and second["charged"]>0
    assert first["error_paths"]==["design.markets.0:"+code] and not second["error_paths"]
    assert hint in stage4_turns[1] and marker not in stage4_turns[1]
    assert marker not in json.dumps(task,ensure_ascii=False)
    # The generated candidates must still be explicitly reviewed.
    assert confirm(client,draft).json()["detail"]["code"]=="required_gameplay_missing"
    packet=draft["candidates"]["wcs_proposals"]
    world=draft["world"]
    world["world_bible"]["mechanics"].update(packet["mechanics"])
    world["world_bible"]["entities"].extend(packet["entities"])
    for c in world["world_bible"]["characters"]:
        c["faction_ids"]=["sect"]
    audited=edit(client,draft,world)
    status=audited["candidates"]["wcs_readiness"]["gameplay_requirements"]
    assert all(row["status"]=="candidate_present" for row in status)
    saved=confirm(client,audited)
    assert saved.status_code==200,saved.text
    assert "accepted_missing_required" not in saved.json()
    sid=saved.json()["session_id"]
    path=f"/api/sessions/{sid}"
    opening=client.get(path).json()
    menu=client.get(path+"/ui-actions?institutions=true").json()
    action="组织 sect 会议"
    assert action in {row["command"] for row in menu["actions"]}
    response=client.post(path+"/turns",json={"player_action":action,"request_id":"fresh-meeting"})
    assert response.status_code==200,response.text
    mid=client.get(path).json()
    assert institution_effect(opening["world_state"],mid,action)=="meeting_held"
    response=client.post(path+"/turns",json={"player_action":"界面行动 1 等待 15","request_id":"fresh-market"})
    assert response.status_code==200,response.text
    actual=client.get(path).json()
    assert actual["turn_count"]==2
    world=WorldDefinition.model_validate(actual["world"])
    before, after=(WorldState.model_validate(item["world_state"]) for item in (mid,actual))
    ame.validate_continuation(world,before,after)
    proof,=ame.known_market_trades(world,after,"mentor")
    assert proof.quantity==6 and proof.faction_trade_cash_delta==12 and proof.turn==2
    assert proof.settled_gross_cash==12 and proof.unit_price==2 and proof.net_evaluation is None
    assert after.entity_attributes["faction:sect"]["money"]-before.entity_attributes["faction:sect"]["money"]==12
    e,s,_,fp=ame.configurations(world,after)["local"]
    assert ame._pool(after,e,s,fp).cash-ame._pool(before,e,s,fp).cash==-12
