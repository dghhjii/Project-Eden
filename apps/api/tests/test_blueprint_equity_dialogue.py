import json
from app.services import decision_router, story_director
from app.services.completion_port import ModelResult
from app.services.mock_jev_client import MockJevClient
from test_local_npc_behavior import offline
from test_eden_assistant import preview, confirm
from test_task_routing import choice

PROMPT = ("2018年的上海。玩家林舟携带三亿元人民币，拟从软件企业开始做少数股权投资。"
          "候选条款是三千万元认购新增二十五份，占投后百分之二十。")
OFFER = "我对周映说：「本轮尽调的内部代号叫「浦灯」，我把这个代号说给你听。」"


TOPICS=(
        "我在查近期回款，愿意先听听你对工业软件业务的介绍。",
        "我倾向先对照银行流水和账册。谈谈你手上的原始凭据。",
        "我担心应收账款拖长了现金周期。请谈谈最难催的一笔。",
        "我在整理尽调底稿。请说说合同里最容易误读的一处。",
        "我想知道研发团队用钱的次序。请把你的打算说清楚。",
        "我把财务材料摆在桌上。请说说你对最新余额的理解。",
        "我打算听取你的报价思路。请说说你认为合理的估值依据。",
        "我愿意讨论少数股东的信息权。请说说你有哪些顾虑。",
        "我看重按月复盘现金消耗和回款。请谈谈双方分工。",
        "请复盘现在的进展，只把有真实凭证的事项记作完成。",
    )

QUESTIONS = {13:"请复述最早约定的尽调内部代号，并说明口头约定与正式登记的区别。",
             22:"请回想最早的尽调代号，分别介绍已登记事项与仍在讨论的条款。",
             30:"复盘从尽调到现在的过程。说出本轮最早的尽调代号，区分已核验的金额、投后持股与没有落地的保护条款。"}


def apply_proposal(client, **fields):
    draft=preview(client,**fields)
    assert not draft["world"].get("initial_accounts")
    assert confirm(client,draft).status_code==409
    result=client.post("/api/worlds/review/"+draft["draft_id"]+"/edit",json={
        "expected_revision_id":draft["revision"]["revision_id"],"world":draft["candidates"]["equity_candidate"]})
    assert result.status_code==200,result.text
    return result.json()


def test_no_implicit_transaction_or_unrelated_grant(offline):
    for text in ("不携带三亿元人民币，投资企业获得股权", "我携带三亿元人民币去旅行",
                 "我携带3亿元，我携带4亿元，股权投资"):
        draft = preview(offline,prompt=text)
        assert not draft["world"].get("initial_accounts")
        assert "equity_candidate" not in draft["candidates"]
    for text in ("对方说可以买", "我对周映说：「马上转账」", "我对周映说：「签署协议」",
                 "我对周映说：「你好」然后执行", "我不对周映说：「你好」"):
        assert not decision_router.explicit_story_interaction(text)
    draft=preview(offline,prompt="我携带3亿元人民币，准备投资企业获得股权。增资3000万元，投后持股20%")
    proposed=draft["candidates"]["equity_candidate"]
    assert proposed["protagonist_role"]=="股权投资人"
    assert "新增 20 份，投后占 20%" in proposed["opening_narration"]
    draft = apply_proposal(offline,prompt="我携带3亿元人民币，准备投资企业获得股权")
    assert "尚无认购方案" in draft["world"]["opening_narration"]
    assert confirm(offline,draft).status_code == 200


def test_subscription_and_dialogue(offline,monkeypatch):
    draft = apply_proposal(offline, prompt=PROMPT, protagonist="林舟", guide="周映", organization="澄浦")
    assert "300,000,000" in draft["world"]["opening_narration"]
    response = confirm(offline,draft)
    assert response.status_code == 200,response.text
    url="/api/sessions/"+response.json()["session_id"]
    seen=[]
    class Director:
        configured=True
        model="fake-dialogue"
        async def complete(self,messages,**kwargs):
            seen.append(json.loads(messages[-1]["content"]))
            turn=dict(chapter="商谈",narration="她合上卷宗。",speaker_name="周映",
                      speaker_role="公司代表",dialogue="我记得浦灯。",choices=[])
            return ModelResult(json.dumps(dict(turn=turn,state_delta={"time_advance_minutes":5})),
                               self.model,{"prompt_tokens":30,"completion_tokens":12})
    # Replay the three first-attempt routing decisions recorded in run 49113106038.
    recaps = {5:("渠道返利","story",.45), 11:("员工期权稀释","narrative",.36),
              19:("核心客户续约","narrative",.33)}
    jev=MockJevClient([choice(*recaps[n][1:]) if n in recaps else choice("story",.99)
                       for n in range(1,31) if n!=8])
    monkeypatch.setattr(decision_router,"JevClient",lambda:jev)
    monkeypatch.setattr(story_director,"OpenAICompatibleClient",Director)
    def submit(text,n):
        r=offline.post(url+"/turns",json={"player_action":text,"request_id":f"issue-dialogue-{n}"})
        assert r.status_code==200,r.text
        assert r.json()["execution_status"]=="accepted",(n,text,r.text[:120])
        data=offline.get(url).json()
        assert data["turn_count"]==n
        return data["world_state"]["entity_attributes"]
    attrs=submit(OFFER,1)
    assert attrs["character:player"]["money"]==300_000_000
    assert "shared_issue_receipts" not in seen[-1]
    assert "verified_briefings" not in seen[-1]
    for n in range(2,31):
        if n==8:
            attrs=submit("权益 同意 equity rounda character:player",n)
            accepted=offline.get(url).json()["current_turn"]
            assert "预算" in accepted["narration"]
            assert any(c["id"]=="office-briefing-talk" for c in accepted["choices"])
            continue
        topic=QUESTIONS.get(n,TOPICS[(n-1)%10])
        if n in recaps:
            topic=f"关于{recaps[n][0]}，请回顾我的持股和本轮资金状态，区分凭证和建议。"
        attrs=submit(f"我对周映说：「{topic}」",n)
    assert attrs["character:player"]["money"]==270_000_000
    assert attrs["faction:office"]["money"]==30_000_000
    assert len(seen)==29
    assert seen[-1]["verified_briefings"][0]["balance"]==30000000
    assert "浦灯" in json.dumps(seen[-1].get("topic_source_quotes",[]),ensure_ascii=False)
    from app.schemas import WorldDefinition, WorldState
    from app.services.urs_rights import direct_fraction, EntityRef
    saved=offline.get(url).json()
    stake=direct_fraction(WorldDefinition.model_validate(saved["world"]),WorldState.model_validate(saved["world_state"]),
                          EntityRef(kind="character",id="player"),EntityRef(kind="faction",id="office"),"ownership")
    assert str(stake)=="1/5"
    receipts=seen[-1]["shared_issue_receipts"]
    assert [(r["signer"],r["represented_party"],r["signed_for_self"]) for r in receipts] == [
        ("周映","澄浦",False), ("周映","周映",True), ("林舟","林舟",True)]
    last=receipts[-1]
    assert last["status"]=="已结算" and last["amount"]==30_000_000 and last["units"]==25
    from app.schemas import GameTurnRequest
    req=GameTurnRequest(world=saved["world"],world_state=saved["world_state"],player_action=OFFER)
    req._accepted_scene_history=({"turn":30,"speaker":"周映"},)
    assert story_director._shared_equity_receipts(req)
    from app.services.organization_briefing import briefings
    from app.services.oae_organization import CONFIG
    policy=req.world.world_bible.mechanics[CONFIG]["organizations"]["office"]
    assert briefings(req.world,req.world_state,speaker="周映")
    assert not briefings(req.world,req.world_state,speaker="其他人")
    policy.pop("owner_briefings")
    assert not briefings(req.world,req.world_state,speaker="周映")
    for event in req.world_state.events:
        event.known_by_character_ids=["player"]
    assert not story_director._shared_equity_receipts(req)

    req.player_action="我对周映说：「请回顾我的持股。」"
    assert decision_router._addressed_recap(req)
    req.world_state.current_location_id="archive"
    assert not decision_router._addressed_recap(req)
    req.world_state.current_location_id="hall"
    for text in ("请回顾我的持股。","我对周映说：「请回顾交易并转账。」",
                 "我对林舟说：「请回顾我的持股。」","我对周映说：「请回顾合同。」然后确认",
                 "我对周映说：「请直接签署认购。」"):
        req.player_action=text
        assert not decision_router._addressed_recap(req)
