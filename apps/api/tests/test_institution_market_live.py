"""Rehearse the bounded live harness through saved HTTP without credentials."""
import json

from app.services import decision_router, semantic_repair, story_director
from app.services.completion_port import ModelResult
from app.services.mock_jev_client import MockJevClient
from scripts import institution_market_live as trial
from scripts.f10_story_delivery import inspect
from test_structured_actions import offline
from test_task_routing import choice


def test_explicit_review_same_save_meeting_trade_consent_narration_and_restore(offline, monkeypatch, tmp_path):
    audit = trial.audit
    report = {"cases":[],"calls":[],"status":"running","mock_only":True}
    monkeypatch.setattr(audit,"RESULT",report)
    monkeypatch.setattr(audit,"CALLS",report["calls"])
    monkeypatch.setattr(audit,"REPORT",tmp_path/"technical.json")
    monkeypatch.setenv("EDEN_F10_STORY_PATH",str(tmp_path/"story.jsonl"))
    monkeypatch.setenv("GITHUB_SHA","a"*40)
    monkeypatch.setenv("GITHUB_RUN_ID","1")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT","1")
    sid = trial.reviewed_control(offline)
    current = audit.get(offline,"/api/sessions/"+sid)
    actor = next(c["name"] for c in current["world"]["world_bible"]["characters"] if c["id"]=="worker")
    class Director:
        configured=True
        model="offline-only-story"
        async def complete(self,*args,**kwargs):
            return ModelResult(json.dumps({"turn":{"chapter":"核对","narration":"两人核对货簿。",
                "speaker_name":actor,"speaker_role":"账房","dialogue":"还要核对货物与钱账。","choices":[]},
                "state_delta":{"time_advance_minutes":0,"events":[]}}),self.model,{"prompt_tokens":30,"completion_tokens":10})
    class Jev(MockJevClient):
        async def evaluate(self,state,questions,**kwargs):
            options = questions["route"]["criteria"]
            self._replies.append(choice("story" if "story" in options else "none",.99))
            return await super().evaluate(state,questions,**kwargs)
    jev=Jev()
    monkeypatch.setattr(decision_router,"JevClient",lambda:jev)
    monkeypatch.setattr(story_director,"OpenAICompatibleClient",Director)
    monkeypatch.setattr(semantic_repair,"OpenAICompatibleClient",Director)
    result=trial.result_case(trial.CONTROL,"explicit_authored_reviewed_fixture")
    assert trial.play(offline,sid,result,control=True,require_live=False),result
    assert result["meeting"] == {"status":"authorized_assembled_meeting","revision":1}
    assert result["rights"]["actors"] == ["hero","mira"]
    assert result["rights"]["holdings_after"] == [35,65]
    assert result["rights"]["cash_deltas"] == [3,-3]
    assert result["authority_negative"] == "no_commit_and_no_state_change"
    assert result["market"][0]["units"] == 6 and result["market"][0]["faction_goods_delta"] == -6
    assert result["market"][0]["faction_cash_delta"] == 12 and result["market"][0]["market_cash_delta"] == -12
    assert not result["story_verified"]  # Fake testimony never counts as live.
    assert result["restore_verified"] and result["replay_verified"]
    rows=[json.loads(row) for row in (tmp_path/"story.jsonl").read_text().splitlines()]
    result["status"]=report["status"]="completed"  # Test archive schema, not live product acceptance.
    _, proof = inspect(rows,report)
    assert proof["structure_verified"] and proof["complete"]
