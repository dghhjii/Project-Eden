"""Real saved HTTP, synthetic ports. Quotes are conversation evidence only."""
import json

from app.schemas import GameTurnRequest
from app.services import decision_router, semantic_repair, story_director
from app.services.completion_port import ModelResult
from app.services.mock_jev_client import MockJevClient
from app.database import create_database_backup, restore_database_backup
from test_structured_actions import offline, world_fixture, saved_fixture, ok, get_session
from test_task_routing import choice

ASK = "我跟米拉讨论一开始那笔试单，请复述我们当时提出的内部代号。"
OFFER = "我和米拉商量，先把这笔试单的内部代号定为青桐，听听对方的意见。"
REPLY = "内部叫“青桐”，我没意见。它并不代表已经成交。"


def request_for(rows, action=ASK):
    world=world_fixture()
    from app.services.state_engine import create_initial_world_state
    s=create_initial_world_state(world)
    s.turn_index=rows[-1]["turn"]
    req=GameTurnRequest(world=world,world_state=s,player_action=action)
    req._accepted_scene_history=tuple(rows)
    return req


def rows(n=201):
    history=[dict(turn=i,action=f"我跟米拉讨论第{i}天的安排。",dialogue="仍待核实。",
                  speaker="米拉",narration="不得用作对话原文") for i in range(1,n+1)]
    history[3].update(action=OFFER,dialogue=REPLY)
    history[12].update(action="我跟米拉讨论试单的代号。", dialogue="可能从未提过。")
    history[21].update(speaker="普通雇员",action=OFFER,dialogue="其他角色的隐私")
    return history


def test_recall_ranks_first_source_not_repetitions_or_other_speakers():
    req=request_for(rows())
    before=req.model_dump_json()
    result=story_director._relevant_dialogue(req)
    assert 1 <= len(result) <= 3
    assert result[0]["turn"]==4 and result[0]["speaker_said"]==REPLY
    assert result[0]["player_said"]==OFFER
    assert not any("隐私" in str(row) or "旁白" in str(row) for row in result)
    assert req.model_dump_json()==before and "topic_source_quotes" not in before
    assert "青桐" not in str(story_director._relevant_dialogue(request_for(rows(270))))


def test_recall_requires_unique_current_partner_and_an_unbroken_timeline():
    for text in ("我找普通雇员讨论内部代号。","我找米拉和普通雇员讨论内部代号。"):
        assert not story_director._relevant_dialogue(request_for(rows(),text))
    req=request_for(rows())
    req.world.world_bible.characters[1].daily_schedule=[]
    assert not story_director._relevant_dialogue(req)
    req=request_for(rows())
    req.world.world_bible.characters[2].name="米拉"
    assert not story_director._relevant_dialogue(req)
    broken=rows()
    broken[99]["turn"]=1111
    assert "青桐" not in str(story_director._relevant_dialogue(request_for(broken)))
    req=request_for(rows())
    req.world_state.turn_index+=1
    assert not story_director._relevant_dialogue(req)


def test_http_recall_after_restore_and_intervening_local_actions(offline,monkeypatch):
    world=world_fixture()
    sid,initial=saved_fixture(world)
    url="/api/sessions/"+sid
    jev=MockJevClient([choice("story",.99),choice("story",.99)])
    seen=[]

    class Director:
        configured=True
        model="fake-dialogue"
        async def complete(self,messages,**kwargs):
            data=json.loads(messages[-1]["content"])
            seen.append(data)
            evidence=data.get("topic_source_quotes",[])
            line=REPLY if len(seen)==1 else (evidence[0]["speaker_said"] if evidence else "记不清了。")
            return ModelResult(json.dumps({"turn":{"chapter":"商谈","narration":"她合上卷宗。",
                "speaker_name":"米拉","speaker_role":"商会管理者","dialogue":line,"choices":[]},
                "state_delta":{"time_advance_minutes":5,"events":[]}}), self.model,
                {"prompt_tokens":30,"completion_tokens":12})

    monkeypatch.setattr(decision_router,"JevClient",lambda:jev)
    monkeypatch.setattr(story_director,"OpenAICompatibleClient",Director)
    monkeypatch.setattr(semantic_repair,"OpenAICompatibleClient",Director)
    def say(action,key):
        out=ok(offline.post(url+"/turns",json={"player_action":action,"request_id":key}))
        assert out["execution_status"]=="accepted"
        return out
    first=say(OFFER,"recall-offer")
    assert first["turn"]["dialogue"]==REPLY
    for n in range(22):
        options=ok(offline.get(url+"/action-options"))["options"]
        selection=next(r["selection"] for r in options if r["selection"]["action_id"]=="inspect")
        ok(offline.post(url+"/turns",json={"structured_action":selection,"request_id":f"recall-step-{n}"}))
    before=ok(offline.get(url))
    assert before["turn_count"]==23
    assert restore_database_backup(create_database_backup())==1
    assert ok(offline.get(url))==before
    response=say(ASK,"recall-followup")
    after=ok(offline.get(url))
    assert after["turn_count"]==24 and response["turn"]["dialogue"]==REPLY
    assert len(seen)==2 and "topic_source_quotes" not in seen[0]
    assert len(seen[1]["recent_accepted_scene_history"])==8
    assert "青桐" not in str(seen[1]["recent_accepted_scene_history"])
    assert seen[1]["topic_source_quotes"]==[dict(turn=1,speaker="米拉",player_said=OFFER,
        speaker_said=REPLY,excerpt=False)]
    assert after["world_state"]["entity_attributes"]==before["world_state"]["entity_attributes"]
    assert "topic_source_quotes" not in str(after)
    assert "recent_scene_history" not in get_session(sid)
