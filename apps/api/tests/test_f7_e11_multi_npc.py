"""F7-E11: finite multi-NPC cooperation/competition loop through real F2/F3 APIs.

Synthetic worlds and fake primary only. The local F6 selector and the existing
single-slot opportunity lifecycle remain the decision/settlement authorities.
"""
import json

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.domain.entities import ComponentInstance, EntityDefinition, EntityRef
from app.domain.psychology import PsychologyProfile
from app.repositories.sessions import get_session
from app.schemas import (
    CharacterProfile,
    NPCGoalDefinition,
    NPCGoalRecord,
    NPCPlanRecord,
    NPCPlanStepRecord,
    NPCScheduleEntry,
    WorldEventRecord,
    WorldLocation,
    WorldState,
)
from app.services import story_director
from app.services.actor_evidence import actor_known_events
from app.services.completion_port import ModelResult
from app.services.decision_router import ActionRoute
from app.services.opportunity_rules import (
    CONFIG,
    STATE,
    claim_available,
    expiry_event_id,
    npc_claim_event_id,
)
from app.services.story_patterns import JointTaskProgress
from test_director_opportunities import both
from test_f6_exit_matrix import NEUTRAL, seed
from test_local_npc_behavior import at_boundary, offline
from test_story_patterns import prepare as prepare_exchange

CLAIM_RULE = "opportunity_slot"
DECLINE_RULE = "decline_opportunity_slot"
CLAIM = "领取试行名额"
REFUSE = "拒绝试行名额"
OPEN_EVENT = "turn-5-opportunity-slot"
DECLINE_EVENT = "turn-6-rule-decline_opportunity_slot"


def _goal(goal_id, title, description, success, priority=3):
    return NPCGoalDefinition(
        id=goal_id, title=title, description=description,
        success_condition=success, priority=priority,
    )


def _plan(plan_id, character_id, goal_id, action_type, source, location):
    return NPCPlanRecord(
        id=plan_id,
        character_id=character_id,
        goal_id=goal_id,
        title=plan_id,
        current_step_id="start",
        last_event_id=source,
        created_turn=3,
        updated_turn=3,
        steps=[
            NPCPlanStepRecord(
                id="start", title="开始", action_type=action_type,
                location_id=location, last_event_id=source,
                created_turn=3, updated_turn=3,
            ),
            NPCPlanStepRecord(
                id="next", title="后续步骤", action_type="prepare",
                location_id=location, last_event_id=source,
                depends_on_step_ids=["start"], created_turn=3, updated_turn=3,
            ),
        ],
    )


def _event(event_id, summary, known_by, location):
    return WorldEventRecord(
        id=event_id, turn_index=3, event_type="story_event", summary=summary,
        location_id=location, known_by_character_ids=list(known_by),
        importance=2, day_index=2, minute_of_day=520,
    )


def prepare_world(*, cooperative=True, ivy_achievement=90,
                  worker_preference="protect", worker_plans=True, quiet=False):
    world, state, _ = prepare_exchange()
    at_boundary(world, state)
    state.current_location_id = "port"
    state.explored_location_ids = ["port"]
    world.world_bible.locations.append(
        WorldLocation(id="archive", name="档案室", description="独立的合成测试地点")
    )

    mira = next(c for c in world.world_bible.characters if c.id == "mira")
    worker = next(c for c in world.world_bible.characters if c.id == "worker")
    mira.goals = [_goal(
        "g1", "共同核对货运单", "与worker共同核对货运单",
        "共同核对货运单并形成可验证的任务进度" if cooperative else "独立完成货运单核查",
    )]
    worker.simulation_tier = "supporting"
    worker.psychology = (
        PsychologyProfile(facets={"compassion": 90, "intellectual_curiosity": 10},
                          values={"benevolence": 90, "self_direction": 10})
        if worker_preference == "protect" else
        PsychologyProfile(facets={"compassion": 10, "intellectual_curiosity": 90},
                          values={"benevolence": 10, "self_direction": 90})
    )
    worker.goals = [_goal("g_worker", "维持港口值班", "按职责完成港口值班", "完成值班")]
    worker.daily_schedule = [
        NPCScheduleEntry(id="work", start_minute=0, end_minute=1440,
                         location_id="port", activity="值班")
    ]

    ivy = CharacterProfile(
        id="ivy", name="艾薇", role="名额申请者",
        personality=["务实", "有竞争意识"], motivation="争取试行名额",
        simulation_tier="supporting",
        psychology=PsychologyProfile(values={"achievement": ivy_achievement}),
        goals=[_goal("g_slot", "争取试行名额", "争取获得港口试行名额", "取得正式名额")],
        daily_schedule=[NPCScheduleEntry(
            id="market", start_minute=0, end_minute=1440,
            location_id="port", activity="留意港口事务",
        )],
    )
    noah = CharacterProfile(
        id="noah", name="诺亚", role="独立观察者",
        personality=["谨慎", "安静"], motivation="完成自己的观察目标",
        simulation_tier="supporting",
        psychology=PsychologyProfile(facets={"intellectual_curiosity": 50},
                                     values={"self_direction": 50}),
        goals=[_goal("g_noah", "独立观察", "独立整理档案线索", "形成个人记录")],
        daily_schedule=[NPCScheduleEntry(
            id="archive", start_minute=0, end_minute=1440,
            location_id="archive", activity="整理档案",
        )],
    )
    world.world_bible.characters.extend([ivy, noah])

    market = next(e for e in state.events if e.id == "market-dispute")
    market.location_id = "port"
    market.known_by_character_ids = ["mira", "worker"]
    market.sync_legacy_event_refs()
    state.events.extend([
        _event("worker-duty", "Worker收到港口值班安排", ["worker"], "port"),
        _event("slot-interest", "Ivy留意到试行名额", ["ivy"], "port"),
        _event("noah-evidence", "Noah收到独立档案线索", ["noah"], "archive"),
    ])
    state.npc_goals = [
        NPCGoalRecord(character_id="mira", goal_id="g1", last_event_id="market-dispute",
                      last_updated_turn=3),
        NPCGoalRecord(character_id="worker", goal_id="g_worker", last_event_id="worker-duty",
                      last_updated_turn=3),
        NPCGoalRecord(character_id="ivy", goal_id="g_slot", last_event_id="slot-interest",
                      last_updated_turn=3),
        NPCGoalRecord(character_id="noah", goal_id="g_noah", last_event_id="noah-evidence",
                      last_updated_turn=3),
    ]

    mira_plan = next(p for p in state.npc_plans if p.id == "inspect")
    mira_plan.last_event_id = "market-dispute"
    mira_plan.steps[0].last_event_id = "market-dispute"
    mira_plan.steps[0].action_type = "exchange" if cooperative else "other"
    mira_plan.steps[0].target_character_id = "worker" if cooperative else None
    state.npc_plans = [mira_plan]
    if worker_plans:
        state.npc_plans.extend([
            _plan("worker-protect", "worker", "g_worker", "protect", "worker-duty", "port"),
            _plan("worker-investigate", "worker", "g_worker", "investigate", "worker-duty", "port"),
        ])

    if quiet:
        state.tasks = []
        state.npc_plans = [mira_plan]
    else:
        task = next(t for t in state.tasks if t.id == "shared")
        task.owner_character_ids = ["mira", "worker"]
        task.goal_character_id = "mira"
        task.goal_id = "g1"
        task.location_id = "port"
        task.status = "in_progress"
        task.progress = 10
        task.related_event_ids = ["market-dispute"]
        task.created_turn = task.updated_turn = 3

    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind="opportunity", id="slot"),
        name="港口试行名额",
        components={CONFIG: ComponentInstance(
            type_id=CONFIG,
            schema_version=4,
            data={
                "mode": "optional",
                "location_id": "port",
                "goal_character_id": "ivy",
                "goal_id": "g_slot",
                "not_before_turn": 5,
                "duration_minutes": 120,
                "capacity": 1,
                "npc_reward_attribute": "credit",
                "npc_reward_amount": 2,
            },
        )},
    ))
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {
            "credit": {"label": "积分", "kind": "integer", "default": 0,
                       "minimum": 0, "maximum": 10},
        },
        "actions": {
            CLAIM_RULE: {
                "label": CLAIM, "success_percent": 100, "minutes": 0,
                "success_effects": [{
                    "role": "actor", "attribute": "credit", "op": "add", "value": 1,
                }],
            },
            DECLINE_RULE: {
                "label": REFUSE, "success_percent": 100, "minutes": 0,
            },
        },
    }
    state.entity_attributes = {
        "character:hero": {"credit": 0},
        "character:ivy": {"credit": 0},
    }
    return world, state


def slot_component(snapshot):
    return next(item["components"][STATE] for item in snapshot["entity_states"]
                if item["ref"] == {"kind": "opportunity", "id": "slot"})


def configure_fake_api(monkeypatch):
    fake = E11Primary()
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)

    async def route(*args, **kwargs):
        return ActionRoute(mode="deepseek", reason="deterministic E11 fake")

    monkeypatch.setattr(main_module, "route_player_action", route)
    observed = []
    real = main_module.coordinate_turn

    async def capture(*args, **kwargs):
        result = await real(*args, **kwargs)
        observed.append(result.story_patterns)
        return result

    monkeypatch.setattr(main_module, "coordinate_turn", capture)
    return fake, observed


class E11Primary:
    configured = True
    model = "fake-f7-e11-primary"

    def __init__(self):
        self.calls = []
        self.contexts = []
        self.exchange_decisions = []

    async def complete(self, messages, **kwargs):
        stable = json.loads(messages[1]["content"].split("\n", 1)[1])
        dynamic = json.loads(messages[2]["content"].split("\n", 1)[1])
        world = stable
        turn_index = dynamic["turn_index"]
        self.calls.append(turn_index)
        self.contexts.append((turn_index, dynamic))

        delta = {"time_advance_minutes": 0}
        if turn_index == 4:
            characters = world["world_bible"]["characters"]
            mira = next(c for c in characters if c["id"] == "mira")
            goal = next(g for g in mira["goals"] if g["id"] == "g1")
            plan = next(p for p in dynamic["npc_plans"] if p["id"] == "inspect")
            step = next(s for s in plan["steps"] if s["id"] == "start")
            task = next((t for t in dynamic["tasks"] if t["id"] == "shared"), None)
            eligible = (
                "共同核对" in goal["success_condition"]
                and step["action_type"] == "exchange"
                and step["target_character_id"] == "worker"
                and task is not None
                and set(task["owner_character_ids"]) == {"mira", "worker"}
                and task["progress"] < 100
                and any(event["id"] == "market-dispute" for event in dynamic["recent_events"])
            )
            self.exchange_decisions.append(eligible)
            if eligible:
                delta = {
                    "time_advance_minutes": 0,
                    "npc_actions": [{
                        "id": "exchange-step",
                        "character_id": "mira",
                        "plan_id": "inspect",
                        "step_id": "start",
                        "action_type": "exchange",
                        "status": "completed",
                        "progress": 100,
                        "summary": "共同核对记录",
                        "source_event_id": "market-dispute",
                    }],
                    "task_updates": [{
                        "id": "shared",
                        "title": "共同核对货运单",
                        "owner_character_ids": ["mira", "worker"],
                        "goal_character_id": "mira",
                        "goal_id": "g1",
                        "location_id": "port",
                        "status": "in_progress",
                        "progress": 40,
                        "source_event_id": "exchange-step",
                    }],
                }
            else:
                delta = {"time_advance_minutes": 0}
        elif turn_index == 6:
            delta = {"time_advance_minutes": 15}
        elif turn_index == 7:
            delta = {"time_advance_minutes": 120}

        return ModelResult(
            content=json.dumps({
                "turn": NEUTRAL.model_dump(mode="json"),
                "state_delta": delta,
            }),
            model=self.model,
            usage={"prompt_tokens": 20, "completion_tokens": 10},
        )


def _open(world, state, offline, fake, sid, cooperative):
    result = both(offline, world, state.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "e11-open")
    snapshot = result["world_state"]
    assert snapshot["turn_index"] == 5
    assert (snapshot["day_index"], snapshot["minute_of_day"]) == (2, 1430)
    assert slot_component(snapshot)["schema_version"] == 1
    assert any(e["id"] == OPEN_EVENT for e in snapshot["events"])
    assert {c["id"]: c["label"] for c in result["turn"]["choices"]
            if c["id"].startswith("director-opportunity-")} == {
                "director-opportunity-slot": CLAIM,
                "director-opportunity-decline-slot": REFUSE,
            }
    assert fake.exchange_decisions == [cooperative, cooperative]
    return result


def _assert_threads(fake):
    contexts = [dynamic for turn, dynamic in fake.contexts if turn == 6]
    assert contexts
    context = contexts[-1]
    recent_ids = {event["id"] for event in context["recent_events"]}
    assert {"market-dispute", "worker-duty", "slot-interest", "noah-evidence"} <= recent_ids
    rows = {tuple(row["goal_key"]): row for row in context["director_goal_threads"]}
    assert set(rows) == {("mira", "g1"), ("worker", "g_worker"), ("ivy", "g_slot"), ("noah", "g_noah")}
    assert rows[("mira", "g1")]["plan_ids"] == ["inspect"]
    assert rows[("mira", "g1")]["task_ids"] == ["shared"]
    assert {"worker-protect", "worker-investigate"} <= set(rows[("worker", "g_worker")]["plan_ids"])
    assert rows[("mira", "g1")]["goal_evidence_ids"] == ["market-dispute"]
    assert rows[("worker", "g_worker")]["goal_evidence_ids"] == ["worker-duty"]
    assert rows[("ivy", "g_slot")]["goal_evidence_ids"] == ["slot-interest"]
    assert rows[("noah", "g_noah")]["goal_evidence_ids"] == ["noah-evidence"]


def _assert_known_scope(snapshot):
    state = WorldState.model_validate(snapshot)
    known = {actor: {event.id for event in actor_known_events(state, actor)}
             for actor in ("mira", "worker", "ivy", "noah")}
    assert "slot-interest" not in known["mira"]
    assert "noah-evidence" not in known["mira"]
    assert "noah-evidence" not in known["worker"]
    assert "worker-duty" not in known["ivy"]
    assert "noah-evidence" not in known["ivy"]
    assert "slot-interest" not in known["noah"]
    assert "market-dispute" not in known["noah"]
    return known


@pytest.mark.parametrize(
    "cooperative,ivy_achievement,worker_preference",
    [
        # Orthogonal 2x2x2 matrix: each system-owned input varies independently.
        (True, 90, "protect"),
        (True, 10, "protect"),
        (False, 90, "protect"),
        (False, 10, "protect"),
        (True, 90, "investigate"),
        (True, 10, "investigate"),
        (False, 90, "investigate"),
        (False, 10, "investigate"),
    ],
)
def test_e11_four_npc_goal_profile_driven_cooperation_and_competition(
    offline, monkeypatch, cooperative, ivy_achievement, worker_preference,
):
    expected_claim = ivy_achievement >= 60
    expected_worker_plan = f"worker-{worker_preference}"
    world, initial = prepare_world(
        cooperative=cooperative, ivy_achievement=ivy_achievement,
        worker_preference=worker_preference, worker_plans=True,
    )
    fake, observed = configure_fake_api(monkeypatch)
    sid = seed(world, initial)
    opened = _open(world, initial, offline, fake, sid, cooperative)

    # V4 refusal is private and only waives the player's own claim; it does
    # not close the shared slot or tell Ivy that the player declined.
    declined = both(offline, world, opened["world_state"], sid, REFUSE, "e11-refuse")
    state = declined["world_state"]
    assert slot_component(state)["schema_version"] == 4
    assert slot_component(state)["data"]["player_declined_turn"] == 6
    assert slot_component(state)["data"]["npc_claimed_turn"] is None
    assert state["entity_attributes"]["character:hero"]["credit"] == 0
    assert state["entity_attributes"]["character:ivy"]["credit"] == 0
    refusal = next(e for e in state["events"] if e["id"] == DECLINE_EVENT)
    assert refusal["known_by_character_ids"] == ["hero"]
    assert DECLINE_EVENT not in {e.id for e in actor_known_events(WorldState.model_validate(state), "ivy")}
    assert fake.calls == [4, 4]

    daily = both(offline, world, state, sid, "等待", "e11-daily")
    after = daily["world_state"]
    assert after["turn_index"] == 7
    assert (after["day_index"], after["minute_of_day"]) == (3, 5)
    worker_actions = [
        e for e in after["events"]
        if e["turn_index"] == 7 and e["event_type"] == "npc_action"
        and e["actor_ref"] == {"kind": "character", "id": "worker"}
    ]
    assert len(worker_actions) == 1
    worker_plans = {p["id"]: p for p in after["npc_plans"] if p["character_id"] == "worker"}
    assert worker_plans[expected_worker_plan]["steps"][0]["status"] == "in_progress"
    other = "worker-investigate" if expected_worker_plan == "worker-protect" else "worker-protect"
    assert worker_plans[other]["steps"][0]["status"] == "pending"

    claim_id = npc_claim_event_id("slot", 7)
    claim_events = [e for e in after["events"] if e["id"] == claim_id]
    if expected_claim:
        assert len(claim_events) == 1
        record = slot_component(after)
        assert record["schema_version"] == 4
        assert record["data"]["player_declined_turn"] == 6
        assert record["data"]["npc_claimed_turn"] == 7
        assert record["data"]["npc_character_id"] == "ivy"
        assert after["entity_attributes"]["character:ivy"]["credit"] == 2
        assert after["entity_attributes"]["character:hero"]["credit"] == 0
        assert claim_events[0]["actor_ref"] == {"kind": "character", "id": "ivy"}
        assert claim_events[0]["caused_by_event_ids"] == [OPEN_EVENT]
        assert set(claim_events[0]["known_by_character_ids"]) == {"hero", "ivy"}
        assert not claim_available(world, WorldState.model_validate(after), "slot")
    else:
        assert not claim_events
        assert slot_component(after)["schema_version"] == 4
        assert slot_component(after)["data"]["npc_claimed_turn"] is None
        assert after["entity_attributes"]["character:ivy"]["credit"] == 0

    _assert_known_scope(after)
    assert len({e["id"] for e in after["events"]}) == len(after["events"])
    assert (after["day_index"], after["minute_of_day"]) == (3, 5)
    task_after_daily = next(t for t in after["tasks"] if t["id"] == "shared")
    mira_after_daily = next(p for p in after["npc_plans"] if p["id"] == "inspect")
    if cooperative:
        assert task_after_daily["progress"] == 40
        assert mira_after_daily["steps"][0]["status"] == "completed"
    else:
        assert task_after_daily["progress"] == 10
        assert mira_after_daily["steps"][0]["status"] == "pending"

    late = both(offline, world, after, sid, "等待", "e11-late")
    final = late["world_state"]
    assert final["turn_index"] == 8
    assert (final["day_index"], final["minute_of_day"]) == (3, 125)
    expiry_id = expiry_event_id("slot", 8)
    if expected_claim:
        assert not any(e["id"] == expiry_id for e in final["events"])
        assert slot_component(final)["data"]["npc_claimed_turn"] == 7
    else:
        assert any(e["id"] == expiry_id for e in final["events"])
        assert slot_component(final)["schema_version"] == 5
        assert slot_component(final)["data"]["player_declined_turn"] == 6
        assert slot_component(final)["data"]["expired_turn"] == 8
        assert slot_component(final)["data"]["crossed_from_minute"] == 2885
        assert slot_component(final)["data"]["crossed_to_minute"] == 3005
        assert not claim_available(world, WorldState.model_validate(final), "slot")

    inspected = both(offline, world, final, sid, "我想与在场同伴谈谈近况", "e11-inspect")
    snapshot = inspected["world_state"]
    assert snapshot["turn_index"] == 9
    assert (snapshot["day_index"], snapshot["minute_of_day"]) == (3, 125)
    _assert_known_scope(snapshot)
    _assert_threads(fake)
    assert fake.exchange_decisions == [cooperative, cooperative]
    assert fake.calls == [4, 4, 6, 6, 7, 7, 8, 8]
    assert len({e["id"] for e in snapshot["events"]}) == len(snapshot["events"])
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot

    if cooperative:
        assert all(len(rows) == 1 and isinstance(rows[0], JointTaskProgress)
                   for rows in observed[:2])
        assert all(rows[0].goal_key == ("mira", "g1") and rows[0].task_id == "shared"
                   and (rows[0].before_progress, rows[0].after_progress) == (10, 40)
                   for rows in observed[:2])
    else:
        assert observed[:2] == [(), ()]

    calls_before = list(fake.calls)
    replay = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "e11-inspect",
    })
    assert replay.status_code == 409
    assert fake.calls == calls_before
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot


def test_e11_player_claim_preempts_npc_without_suppressing_other_npc_story(offline, monkeypatch):
    world, initial = prepare_world(cooperative=True, ivy_achievement=90,
                                   worker_preference="protect", worker_plans=True)
    _fake, observed = configure_fake_api(monkeypatch)
    sid = seed(world, initial)
    opened = _open(world, initial, offline, _fake, sid, cooperative=True)
    player_claim = both(offline, world, opened["world_state"], sid, CLAIM, "e11-player-claim")
    state = player_claim["world_state"]
    assert slot_component(state)["schema_version"] == 1
    assert slot_component(state)["data"]["claimed_turn"] == 6
    assert state["entity_attributes"]["character:hero"]["credit"] == 1
    assert state["entity_attributes"]["character:ivy"]["credit"] == 0

    daily = both(offline, world, state, sid, "等待", "e11-player-won-daily")
    after = daily["world_state"]
    assert (after["day_index"], after["minute_of_day"]) == (3, 5)
    assert not any(e["id"] == npc_claim_event_id("slot", 7) for e in after["events"])
    assert after["entity_attributes"]["character:hero"]["credit"] == 1
    assert after["entity_attributes"]["character:ivy"]["credit"] == 0
    worker_actions = [e for e in after["events"] if e["turn_index"] == 7
                      and e["event_type"] == "npc_action"
                      and e["actor_ref"] == {"kind": "character", "id": "worker"}]
    assert len(worker_actions) == 1
    assert any(rows and rows[0].kind == "joint_task_progress" for rows in observed[:2])
    assert len({e["id"] for e in after["events"]}) == len(after["events"])


def test_e11_no_action_is_a_valid_result_and_unclaimed_slot_expires(offline, monkeypatch):
    world, initial = prepare_world(
        cooperative=False, ivy_achievement=10, worker_preference="investigate",
        worker_plans=False, quiet=True,
    )
    _fake, _ = configure_fake_api(monkeypatch)
    sid = seed(world, initial)
    opened = _open(world, initial, offline, _fake, sid, cooperative=False)
    declined = both(offline, world, opened["world_state"], sid, REFUSE, "e11-quiet-refuse")
    daily = both(offline, world, declined["world_state"], sid, "等待", "e11-quiet-daily")
    state = daily["world_state"]
    assert (state["day_index"], state["minute_of_day"]) == (3, 5)
    assert state["last_jev_evaluation_day"] == 3
    assert state["last_jev_evaluation_turn"] == 7
    assert not any(e["turn_index"] == 7 and e["event_type"] in {
        "npc_action", "npc_interaction", "faction_action",
    } for e in state["events"])
    assert not any(e["id"] == npc_claim_event_id("slot", 7) for e in state["events"])
    assert state["npc_plans"] == [p for p in state["npc_plans"] if p["character_id"] == "mira"]
    assert state["entity_attributes"]["character:ivy"]["credit"] == 0

    late = both(offline, world, state, sid, "等待", "e11-quiet-expiry")
    final = late["world_state"]
    assert (final["day_index"], final["minute_of_day"]) == (3, 125)
    assert any(e["id"] == expiry_event_id("slot", 8) for e in final["events"])
    assert slot_component(final)["schema_version"] == 5
    assert slot_component(final)["data"].get("npc_claimed_turn") is None
    assert slot_component(final)["data"]["expired_turn"] == 8
    assert final["entity_attributes"]["character:hero"]["credit"] == 0
    assert final["entity_attributes"]["character:ivy"]["credit"] == 0


def test_e11_failed_multi_npc_saved_append_rolls_back_and_same_request_retries_once(
    offline, monkeypatch,
):
    world, initial = prepare_world(cooperative=True, ivy_achievement=90,
                                   worker_preference="protect", worker_plans=True)
    fake, _ = configure_fake_api(monkeypatch)
    sid = seed(world, initial)
    opened = _open(world, initial, offline, fake, sid, cooperative=True)
    declined = both(offline, world, opened["world_state"], sid, REFUSE, "e11-rollback-refuse")
    before = get_session(sid)

    with get_connection() as db:
        db.execute(
            "CREATE TRIGGER fail_e11_append BEFORE INSERT ON session_turns "
            "BEGIN SELECT RAISE(ABORT, 'synthetic E11 rollback'); END"
        )
    client = TestClient(main_module.app, raise_server_exceptions=False)
    failed = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "等待", "request_id": "e11-multi-npc-retry",
    })
    assert failed.status_code == 500
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_e11_append")

    after_failure = get_session(sid)
    for key in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after_failure[key] == before[key]
    assert after_failure["world_state"].model_dump(mode="json") == declined["world_state"]
    assert fake.calls == [4, 4, 6]

    retried = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "等待", "request_id": "e11-multi-npc-retry",
    })
    assert retried.status_code == 200, retried.text
    snapshot = retried.json()["world_state"]
    assert snapshot["turn_index"] == 7
    assert slot_component(snapshot)["data"]["npc_claimed_turn"] == 7
    assert slot_component(snapshot)["data"]["npc_character_id"] == "ivy"
    assert snapshot["entity_attributes"]["character:ivy"]["credit"] == 2
    assert len([e for e in snapshot["events"] if e["id"] == npc_claim_event_id("slot", 7)]) == 1
    worker_actions = [e for e in snapshot["events"] if e["turn_index"] == 7
                      and e["event_type"] == "npc_action"
                      and e["actor_ref"] == {"kind": "character", "id": "worker"}]
    assert len(worker_actions) == 1
    assert fake.calls == [4, 4, 6, 6]

    replay = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "等待", "request_id": "e11-multi-npc-retry",
    })
    assert replay.status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
    assert fake.calls == [4, 4, 6, 6]
