"""Offline ancient rehearsal: no keys or network, synthetic HTTP and SQLite."""
import asyncio
import json
import time

import pytest

from app.repositories.sessions import create_session
from app.schemas import WorldLocation
from app.services import decision_router, semantic_repair, story_director
from app.services.completion_port import ModelResult
from app.services.mock_jev_client import MockJevClient
from scripts import ancient_200 as trial
from scripts.f10_story_delivery import inspect
from test_f6_exit_matrix import NEUTRAL
from test_structured_actions import offline, world_fixture
from test_task_routing import choice


def test_player_never_supplies_callback_answer_or_waits():
    lines = [trial.speech(i, "主簿", 0) for i in range(1, 201)]
    assert len(set(lines)) == 200
    assert not [line for line in lines if not decision_router.explicit_story_interaction(line)]
    assert all("等待" not in x for x in lines)
    assert all("汀芦" not in lines[n-1] and "七斗" not in lines[n-1] and "五斗" not in lines[n-1]
               for n in trial.QUESTIONS)
    assert trial.pick_rule([{"label": "等待一天"}], {}) is None
    assert trial.source_ids({"messages":[{"content":'{"topic_source_quotes":[{"turn":4,"speaker_said":"私密"}]}'}]}) == [4]


def test_budget_and_deadline_guards_precede_network(monkeypatch):
    audit = trial.audit
    monkeypatch.setattr(audit, "RESULT", {})
    monkeypatch.setattr(audit, "CALLS", [])
    monkeypatch.setattr(trial.runner, "LIMIT", 0)
    monkeypatch.setattr(trial.FiniteGuard, "deadline", time.monotonic() + 5)
    async def invoke():
        async with trial.FiniteGuard() as port:
            await port.post(audit.BASE + "/chat/completions", json={"model": trial.STORY_MODEL})
    with pytest.raises(RuntimeError, match="estimated cost limit"):
        asyncio.run(invoke())
    assert not audit.CALLS
    monkeypatch.setattr(trial.FiniteGuard, "deadline", 0)
    with pytest.raises(RuntimeError, match="elapsed limit"):
        asyncio.run(invoke())
    assert not audit.CALLS
    assert trial.limit_reason(0, 0, 0) == "elapsed_limit"
    assert trial.limit_reason(time.monotonic() + 5, 0, 0) == "estimate_limit"
    audit.RESULT.clear()
    assert trial.limit_reason(time.monotonic() + 5, 3, 0) == "no_progress_limit"


def test_no_task_or_interlocutor_in_archive_uses_real_return(monkeypatch):
    monkeypatch.setattr(trial.audit, "read_ordinary_options", lambda *a: [])
    monkeypatch.setattr(trial.audit, "get", lambda *a: {
        "revision":72,"locations":[{"id":"port","name":"县署","move":"界面行动 72 移动 port"}]})
    cov = trial.new_coverage()
    cov["excursion_origin"] = "port"
    state = {"world_state":{"current_location_id":"archive"}}
    assert trial.plan(None, "", state, cov, 73, "主簿", 0) == (
        "move", "前往县署", {"player_action":"界面行动 72 移动 port"})
    assert cov["unavailable"] == [[73, "no_ordinary_option"]]


def test_report_does_not_equate_denial_with_correct_recall():
    cov = trial.new_coverage()
    trial.score_memory(cov, 20, dict(addressed="罗", real_story=True, source_turns=[4]),
                       dict(dialogue="不是汀芦", speaker_name="罗"), "罗")
    assert cov["memory"][0]["marker_present"] and cov["findings"] == [[20, "review_callback"]]


def rehearsal(offline, monkeypatch, tmp_path, target):
    audit = trial.audit
    case, cov = trial.new_case(), trial.new_coverage()
    case.update(target=target, world_source="mock_fixture")
    technical = {"cases": [case], "calls": [], "status": "running", "mock_only": True}
    monkeypatch.setattr(audit, "RESULT", technical)
    monkeypatch.setattr(audit, "CALLS", technical["calls"])
    monkeypatch.setattr(audit, "REPORT", tmp_path / "technical.json")
    monkeypatch.setenv("EDEN_F10_STORY_PATH", str(tmp_path / "story.jsonl"))
    monkeypatch.setenv("GITHUB_SHA", "a"*40)
    monkeypatch.setenv("GITHUB_RUN_ID", "12")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    monkeypatch.setattr(trial, "STORY_MODEL", "mock-director")
    monkeypatch.setattr(trial, "JEV_MODEL", "mock-jev")
    world = world_fixture()
    world.world_bible.locations[0].connections = ["archive"]
    world.world_bible.locations.append(WorldLocation(id="archive",name="档房",description="档房",connections=["port"]))
    world.world_bible.mechanics["actions"] = {
        "check": {"label":"核查簿册","minutes":10,
                  "success_effects":[{"attribute":"supply","op":"add","value":1}]}}
    world.world_bible.mechanics["attributes"]["supply"]["maximum"] = 100
    opening = NEUTRAL.model_copy(update={"speaker_name": "米拉", "speaker_role":"主簿"})
    sid = create_session(world, opening)["session_id"]

    class Director:
        configured = True
        model = trial.STORY_MODEL
        async def complete(self, messages, **kwargs):
            n = int(audit.phase.split("-")[1])
            prompts = json.loads(messages[-1]["content"])
            ids = trial.source_ids({"messages": messages})
            usage = {"prompt_tokens":30, "completion_tokens":8}
            audit.CALLS.append(dict(requested_model=self.model, model_match=True, task_type="story_turn",
                                    usage=usage, status=200, story_shape="pass", source_turns=ids))
            line = f"商议其{n}。"
            refs = json.dumps(prompts.get("topic_source_quotes", []), ensure_ascii=False)
            for term in ("汀芦", "七斗米、试行三日", "五斗米、试行两日"):
                if term in trial.OFFER.get(n, "") or (n in trial.PROBES and term in refs):
                    line += term + "。"
            return ModelResult(json.dumps({"turn": {"chapter":"赈务","narration":"她合上卷宗。",
                "speaker_name":"米拉","speaker_role":"主簿","dialogue":line,"choices":[]},
                "state_delta":{"time_advance_minutes":5,"events":[]}}), self.model, usage)

    class Jev(MockJevClient):
        async def evaluate(self, *args, **kwargs):
            audit.CALLS.append(dict(requested_model=self.model, model_match=True, status=200,
                                    usage={"input_tokens":12, "output_tokens":2}))
            return await super().evaluate(*args, **kwargs)
    jev = Jev([choice("story", .99)] * (target+10))
    monkeypatch.setattr(decision_router, "JevClient", lambda: jev)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", Director)
    monkeypatch.setattr(semantic_repair, "OpenAICompatibleClient", Director)
    trial.play(offline, sid, case, cov, time.monotonic() + 600, target=target)
    assert case["committed"] == target, (case.get("stop_reason"), case["turns"][-3:])
    assert (tmp_path/"checkpoint.sqlite3").read_bytes().startswith(b"SQLite format 3")
    assert cov["checkpoints"][-1] == target
    assert cov["rules"]["check"] == len(cov["attributes_changed"]) > 0
    assert case["restore_checks"] == [{"revision":i, "pass":True} for i in range(25, target+1, 25)]
    assert cov["idempotency"]["pass"]
    assert not cov["findings"], (cov["findings"], cov["memory"])
    assert all(r["original_sources_present"] for r in cov["memory"] if not r["anchor"])
    assert cov["acceptance"] == "manual_review_required"
    assert len(cov["memory"]) == sum(n <= target for n in trial.OFFER | trial.QUESTIONS)
    if target >= 74:
        assert cov["lanes"]["move"] == 2
    rows = [json.loads(line) for line in (tmp_path/"story.jsonl").read_text().splitlines()]
    _, report = inspect(rows, technical)
    assert report["complete"] and report["structure_verified"] and len(rows) == target+1


def test_mock_gameplay_with_restore_and_manifest(offline, monkeypatch, tmp_path):
    rehearsal(offline, monkeypatch, tmp_path, 25)



def test_dual_offers_not_replaced_by_frequently_repeated_wrong_retelling():
    from test_story_recall import request_for, rows
    history = rows(199)
    for n, dialogue in [(35,"七斗米，先试三日，我担心不够。"), (66,"五斗米，先试两日，仍未定案。")]:
        history[n-1].update(action=trial.speech(n,"米拉",0), dialogue=dialogue)
    for n in (90, 113, 128, 149, 176, 182):
        history[n-1].update(action=trial.speech(200,"米拉",0), dialogue="首案和备选案都是八斗，俱是六日。")
    request = request_for(history, trial.speech(200,"米拉",0))
    result = story_director._relevant_dialogue(request)
    assert [row["turn"] for row in result[:2]] == [35, 66]
    assert len(result) == 3 and "仍未定案" in result[1]["speaker_said"]
