"""Run the real F10 reporting driver through actual endpoints with fake ports."""
import json

from scripts import f10_real_player as audit
from scripts.f10_story_delivery import inspect, render
from app.services import story_director
from test_local_npc_behavior import offline
from test_story_patterns import FakePrimary
from test_wsi_dynamic_world import runner


def test_review_play_archive_restore_and_continue(offline, monkeypatch, tmp_path):
    from scripts.f10_enterprise_300 import reviewed_world

    world = reviewed_world()
    world.world_bible.mechanics["actions"]["audit-probe"]={"label":"整理记录","minutes":5}
    sid, _, _ = runner(offline, monkeypatch, world, True)
    endpoint=f"/api/sessions/{sid}"
    calls=[]
    case={"case":"offline-test","turns":[],"status":"running"}
    technical={"cases":[case],"status":"running","calls":calls}
    story=tmp_path/"story.jsonl"
    monkeypatch.setenv("EDEN_F10_STORY_PATH",str(story))
    monkeypatch.setenv("GITHUB_SHA","b"*40)
    monkeypatch.setenv("GITHUB_RUN_ID","7")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT","1")
    monkeypatch.setattr(audit, "REPORT", tmp_path/"technical.json")
    monkeypatch.setattr(audit,"RESULT",technical)
    monkeypatch.setattr(audit,"CALLS",calls)

    class Port(FakePrimary):
        async def complete(self,*args,**kwargs):
            result=await super().complete(*args,**kwargs)
            # Supply the audit's successful story-transport signal only
            # within this test. This is not evidence of live provider usage.
            calls.append({"status":200,"model_match":True,"task_type":"story_turn","story_shape":"pass",
                          "requested_model":"synthetic"})
            return result

    port=Port({"time_advance_minutes":0})
    monkeypatch.setattr(story_director,"OpenAICompatibleClient",lambda:port)
    from app.services import decision_router
    from app.services.mock_jev_client import MockJevClient
    jev=MockJevClient([{"answers":{"route":{"type":"choice","choice":"local_0","confidence":1.0}},
                       "usage":{"input_tokens":10,"output_tokens":2}},
                      {"answers":{"route":{"type":"choice","choice":"story","confidence":1.0}},
                       "usage":{"input_tokens":10,"output_tokens":2}},
                      {"answers":{"route":{"type":"choice","choice":"narrative","confidence":1.0}},
                       "usage":{"input_tokens":10,"output_tokens":2}}])
    monkeypatch.setattr(decision_router,"JevClient",lambda:jev)
    audit.play(offline,sid,case,8)
    audit.resume_saved(offline,sid,case)
    technical["status"]=case["status"]
    audit.save()
    records=[json.loads(line) for line in story.read_text(encoding="utf-8").splitlines()]
    report=json.loads(audit.REPORT.read_text(encoding="utf-8"))
    entries, checked=inspect(records,report)
    assert checked["complete"], ([(x.get("kind"),x.get("outcome"),x.get("disposition"),x.get("reason_code")) for x in case["turns"]], checked)
    assert checked["cases"]["offline-test"]["read_only"]>=1
    assert checked["cases"]["offline-test"]["committed"]==8
    assert "实游剧情档案" in render(entries,checked)
    assert case["story_real"]==1 and len(port.calls)>=1
    assert case["save_reload"]=={"restored":True,"continued":True,"replay_rejected":True}
    assert offline.get(endpoint).json()["turn_count"]==8


def test_long_driver_rewinds_to_exact_save_and_retains_technical_ledger(offline, monkeypatch, tmp_path):
    from scripts import f10_enterprise_300 as long
    from app.services import decision_router
    from app.services.mock_jev_client import MockJevClient
    from app.repositories.sessions import get_session

    world=long.reviewed_world()
    sid, _, _=runner(offline,monkeypatch,world,True)
    from app.services.model_attempts import account_balance, preserve_account_floor
    preserve_account_floor("saved",sid,.025,1)
    independent=account_balance("saved",sid,0)
    assert independent==(.025,1,0)
    case={"case":"offline-timeline","turns":[],"status":"running"}
    calls=[]
    technical={"cases":[case],"status":"running","calls":calls}
    path=tmp_path/"timeline.jsonl"
    monkeypatch.setenv("EDEN_F10_STORY_PATH",str(path))
    monkeypatch.setenv("GITHUB_SHA","c"*40)
    monkeypatch.setenv("GITHUB_RUN_ID","8")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT","1")
    monkeypatch.setattr(audit,"REPORT",tmp_path/"timeline-report.json")
    monkeypatch.setattr(audit,"RESULT",technical)
    monkeypatch.setattr(audit,"CALLS",calls)
    monkeypatch.setattr(long,"DIAGNOSTIC",False)

    class Port(FakePrimary):
        async def complete(self,*args,**kwargs):
            result=await super().complete(*args,**kwargs)
            calls.append({"status":200,"model_match":True,"task_type":"story_turn","story_shape":"pass",
                          "requested_model":"synthetic"})
            return result

    jev=MockJevClient([{"answers":{"route":{"type":"choice","choice":"story","confidence":1.0}},
                       "usage":{"input_tokens":12,"output_tokens":2}} for _ in range(2)])
    monkeypatch.setattr(decision_router,"JevClient",lambda:jev)
    monkeypatch.setattr(story_director,"OpenAICompatibleClient",lambda:Port({"time_advance_minutes":0}))

    def plan(n,state,_actions):
        if n in (1,3):
            return "我想找在场的同伴谈谈眼下的处境。","story",""
        if n==4:
            return f"界面行动 {state['turn_index']} 等待 15","wait",""
        return None  # n=2 is the actual anchored timeline command.

    from pathlib import Path
    import os
    db=Path(os.environ["EDEN_DATABASE_PATH"])
    long.play(offline,sid,case,db,target=4,max_attempts=5,anchor_at=2,scripted_action=plan)
    technical["status"]=case["status"]
    audit.save()
    assert not case["findings"],case["findings"]
    rewind=case["post_300_rewind"]
    assert rewind["before"]==4 and rewind["after"]==1
    assert all(rewind[key] for key in ("exact_checkpoint","technical_ledger_retained","restored_from_backup"))
    assert rewind["independent_attempt_account_retained"] and rewind["abandoned_request_rejected"]
    assert account_balance("saved",sid,0)==independent
    assert get_session(sid)["runtime_metadata"].total_calls>=2
    records=[json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    _, status=inspect(records,json.loads(audit.REPORT.read_text()))
    assert status["structure_verified"] and not status["complete"]  # Only mock providers participated.
    assert [row["timeline_kind"] for row in records if row["kind"]=="timeline"]==["anchor","rewind"]
