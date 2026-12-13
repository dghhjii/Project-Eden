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


def test_concrete_quotes_beat_echoed_followup_phrasing():
    history = rows(200)
    history[3].update(action="我和米拉商量：《试单簿》的内部代号先拟作「青桐」。",
                      dialogue="听见了，是青桐；但这不是同意。")
    history[34].update(action="我和米拉商量：《试单簿》首案，先送九箱样品，试行四天。",
                       dialogue="九箱样品、试行四天可以谈，数量未确定。")
    history[65].update(action="我和米拉商量：《试单簿》备选案，另提七箱样品、试行两天。",
                       dialogue="七箱样品、试行两天仍未答应。")
    review = "我找米拉当面谈谈：《试单簿》的内部代号，照最早原话复述，再按先后说清。"
    recap = "我和米拉商量：《试单簿》首案和备选案各几箱样品、试行几天？请按先后说清，定案要分清。"
    for n in (71, 91, 132, 156):
        history[n].update(action=review, dialogue="按先后说清，内部代号未核实。")
    for n in (99, 122, 151, 172):
        history[n].update(action=recap, dialogue="按先后说清，定案要分清，旧话不记得。")
    quotes = story_director._relevant_dialogue(request_for(history, recap))
    assert {35, 66} <= {r["turn"] for r in quotes}
    assert any(r["turn"] > 66 and "定案要分清" in r["speaker_said"] for r in quotes)
    assert "仍未答应" in str(quotes)
    quotes = story_director._relevant_dialogue(request_for(history, review))
    assert any(r["turn"] == 4 and "但这不是同意" in r["speaker_said"] for r in quotes)


def test_same_speaker_narration_tic_changes_only_prose_prompt(offline, monkeypatch):
    world = world_fixture()
    sid, _initial = saved_fixture(world)
    url = "/api/sessions/" + sid
    jev = MockJevClient([choice("story", .99)] * 5)
    contexts = []

    class Director:
        configured = True
        model = "fake-prose"
        async def complete(self, messages, **kwargs):
            ctx = json.loads(messages[-1]["content"])
            contexts.append(ctx)
            has_hint = "dialogue_pacing_guidance" in ctx
            return ModelResult(json.dumps({"turn": {"chapter": "商谈",
                "narration": "" if has_hint else "米拉把账簿推近。",
                "speaker_name":"米拉", "speaker_role":"管理者", "dialogue":"我们再看细项。",
                "choices":[]}, "state_delta": {"time_advance_minutes":0, "events":[]}}),
                self.model, {"prompt_tokens":30, "completion_tokens":10})

    monkeypatch.setattr(decision_router, "JevClient", lambda: jev)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", Director)
    monkeypatch.setattr(semantic_repair, "OpenAICompatibleClient", Director)
    for n in range(4):
        before = ok(offline.get(url))
        reply = ok(offline.post(url + "/turns", json={
            "player_action": "我找米拉谈谈账簿中的一项凭据。",
            "request_id": f"pacing-{n}"}))
        after = ok(offline.get(url))
        assert reply["execution_status"] == "accepted"
        assert after["turn_count"] == n + 1
        assert "dialogue_pacing_guidance" not in str(after)
        assert before["world_state"]["entity_attributes"] == after["world_state"]["entity_attributes"]
    assert all("dialogue_pacing_guidance" not in ctx for ctx in contexts[:3])
    assert "留空旁白" in contexts[3]["dialogue_pacing_guidance"]
    assert after["current_turn"]["narration"] == ""
    history = rows(25)
    for row in history[-8:]:
        row["narration"] = "米拉把账簿推近。"
    evidence = request_for(history)
    assert story_director._dialogue_pacing_note(evidence)
    evidence.world.world_bible.characters[1].daily_schedule = []
    assert not story_director._dialogue_pacing_note(evidence)


def test_sparse_dialogue_cue_does_not_treat_account_warning_as_narration():
    history=rows(25)
    history[-1]["narration"]="（人物说法和剧情中的付款描述不等于已结算资金；实际金额以本地回执与账户为准。）"
    history[-2]["narration"]=""
    assert "可见反应" in story_director._dialogue_pacing_note(request_for(history))
