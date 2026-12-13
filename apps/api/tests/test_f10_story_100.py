import pytest

from scripts import f10_real_player as audit, f10_story_100 as runner
from scripts.f10_story_delivery import inspect
from test_structured_actions import offline, saved_fixture, world_fixture


@pytest.mark.parametrize("target", [2,25])
def test_same_save_archive_keeps_read_only_separate_and_no_filler(offline, monkeypatch, tmp_path, target):
    import json
    from types import SimpleNamespace
    from app.services import decision_router, semantic_repair
    from app.services.mock_jev_client import MockJevClient

    world = world_fixture()
    world.world_bible.mechanics["actions"] = {
        "practice": {"label":"业务调研","minutes":10,
                     "success_effects":[{"attribute":"supply","op":"add","value":1}]}}
    world.world_bible.mechanics["attributes"]["supply"]["maximum"] = 100
    sid, start = saved_fixture(world)
    original = {
        "cases":[{"case":runner.CASE,"target":target,"turns":[],"restore_checks":[],"committed":0,"status":"running"}],
        "calls":[], "status":"running",
    }
    monkeypatch.setattr(audit,"RESULT",original)
    monkeypatch.setattr(audit,"CALLS",original["calls"])
    monkeypatch.setattr(audit,"REPORT",tmp_path/"technical.json")
    monkeypatch.setenv("EDEN_F10_STORY_PATH",str(tmp_path/"story.jsonl"))
    monkeypatch.setenv("GITHUB_SHA","a"*40)
    monkeypatch.setenv("GITHUB_RUN_ID","12")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT","1")
    monkeypatch.setattr(decision_router,"JevClient",lambda:MockJevClient([]))
    monkeypatch.setattr(semantic_repair,"OpenAICompatibleClient",lambda:SimpleNamespace(configured=False))
    turn_inputs=iter([{"text":"我希望继续经营。"}]+[{"option":0}]*target)
    def fake_player(system,data,max_tokens):
        return next(turn_inputs)
    case=original["cases"][0]
    runner.play(offline,sid,case,fake_player,target=target,max_attempts=target+1)
    original["status"]=case["status"]
    assert case["committed"]==target
    assert [row["outcome"] for row in case["turns"]]==["read_only"]+["committed"]*target
    assert all(row["rule_receipt"] for row in case["turns"][1:])
    assert audit.get(offline,f"/api/sessions/{sid}")["world_state"]["turn_index"]==start["turn_index"]+target
    assert case["restore_checks"]==([{"revision":25,"pass":True}] if target==25 else [])
    rows=[json.loads(s) for s in (tmp_path/"story.jsonl").read_text().splitlines()]
    _,report=inspect(rows,original)
    assert report["complete"] and report["structure_verified"]


def test_invalid_plan_cannot_issue_timeline_or_guess_index():
    import pytest
    options=[("业务调研",{"structured_action":{"action_id":"practice"}})]
    with pytest.raises(ValueError):runner.pick({"option":True},options)
    with pytest.raises(ValueError):runner.pick({"option":1},options)
    with pytest.raises(ValueError):runner.pick({"text":"机制 career-anchor 回溯"},options)
    assert runner.pick({"option":0},options)==options[0]
