import asyncio

from app.schemas import (
    CharacterProfile,
    FactionStateRecord,
    WorldDefinition,
    WorldEventRecord,
    WorldFaction,
    WorldState,
    WorldBible,
)
from app.services import jev_client, jev_simulation
from app.services.jev_client import JevClient, JevResult
from app.services.jev_simulation import build_social_decision_batch, propose_jev_social_simulation
from app.services.social_transition import run_jev_social_simulation
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION


def make_world() -> WorldDefinition:
    return WorldDefinition(
        id="jev-test-world",
        title="测试世界",
        tagline="测试。",
        premise="一个用于测试社会模拟的世界。",
        setting="测试设定。",
        protagonist_name="主角",
        protagonist_role="玩家",
        opening_narration="开始。",
        opening_line="你好。",
        world_bible=WorldBible(
            locations=[],
            factions=[
                WorldFaction(
                    id="guild",
                    name="港口商会",
                    goal="维持贸易和影响力。",
                    leader="米拉",
                    methods="谈判与交易。",
                    resources=["资金"],
                )
            ],
            characters=[
                CharacterProfile(
                    id="hero",
                    name="主角",
                    simulation_tier="core",
                ),
                CharacterProfile(
                    id="mira",
                    name="米拉",
                    role="商会管理者",
                    motivation="维持商会稳定。",
                    personality=["谨慎", "务实"],
                    faction_ids=["guild"],
                    simulation_tier="supporting",
                ),
                CharacterProfile(
                    id="worker",
                    name="普通雇员",
                    simulation_tier="background",
                ),
            ],
        ),
    )


def make_state(day: int = 2) -> WorldState:
    return WorldState(
        schema_version=11,
        turn_index=4,
        world_time=f"第 {day} 天 09:00",
        day_index=day,
        minute_of_day=540,
        events=[
            WorldEventRecord(
                id="market-dispute",
                turn_index=3,
                summary="商会的货物运输受到阻碍。",
                known_by_character_ids=["mira"],
                importance=3,
                day_index=2,
                minute_of_day=500,
            )
        ],
        faction_states=[
            FactionStateRecord(
                faction_id="guild",
                member_character_ids=["mira"],
                influence=55,
                cohesion=62,
                resource_levels={"资金": 48},
            )
        ],
    )


def test_jev_client_reuses_command_code_provider_key_only_for_official_base(monkeypatch) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "https://api.commandcode.ai/provider/v1")
    monkeypatch.setenv("LLM_API_KEY", "command-code-test-key")
    monkeypatch.delenv("JEV_API_KEY", raising=False)
    monkeypatch.setenv("JEV_ENABLED", "true")

    client = JevClient()
    assert client.available is True
    assert client.configured is True
    assert client.api_key == "command-code-test-key"
    assert client.api_key_source == "shared_command_code"


def test_jev_client_does_not_leak_unrelated_gateway_key(monkeypatch) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "https://gateway.example/v1")
    monkeypatch.setenv("LLM_API_KEY", "unrelated-gateway-key")
    monkeypatch.delenv("JEV_API_KEY", raising=False)

    client = JevClient()
    assert client.available is False
    assert client.api_key == ""
    assert client.api_key_source == "missing"


def test_jev_client_posts_systemone_request_and_parses_answers(monkeypatch) -> None:
    monkeypatch.setenv("JEV_API_KEY", "jev-test-key")
    monkeypatch.setenv("JEV_ENABLED", "true")
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "model": "typesafe/jev",
                "answers": {
                    "stance": {
                        "type": "choice",
                        "choice": "trade",
                        "confidence": 0.82,
                        "probabilities": {"trade": 0.82, "wait": 0.18},
                    }
                },
                "usage": {"input_tokens": 123, "output_tokens": 4},
            }

    class FakeAsyncClient:
        def __init__(self, timeout):
            captured["timeout"] = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, headers, json):
            captured.update({"url": url, "headers": headers, "json": json})
            return FakeResponse()

    monkeypatch.setattr(jev_client.httpx, "AsyncClient", FakeAsyncClient)
    result = asyncio.run(JevClient().evaluate(
        {"world_time": "第 1 天 08:00"},
        {
            "stance": {
                "type": "choice",
                "instructions": "选择最合理的策略。",
                "criteria": {"trade": "交易", "wait": "等待"},
            }
        },
    ))

    assert captured["url"] == "https://api.commandcode.ai/provider/v1/systemone"
    assert captured["headers"]["Authorization"] == "Bearer jev-test-key"
    assert captured["json"]["model"] == "typesafe/jev"
    assert captured["json"]["questions"]["stance"]["type"] == "choice"
    assert result.answers["stance"]["choice"] == "trade"
    assert result.usage["input_tokens"] == 123


def test_jev_rejects_more_than_one_hundred_questions(monkeypatch) -> None:
    monkeypatch.setenv("JEV_API_KEY", "jev-test-key")
    questions = {
        f"q_{index}": {
            "type": "noul",
            "instructions": "判断这个命题是否成立。",
        }
        for index in range(101)
    }
    try:
        asyncio.run(JevClient().evaluate("state", questions, require_enabled=False))
    except ValueError as error:
        assert "100 questions" in str(error)
    else:
        raise AssertionError("JEV should reject batches larger than 100 questions")


def test_social_decision_batch_excludes_core_and_background_npcs() -> None:
    world = make_world()
    state = make_state()
    payload, questions, metadata = build_social_decision_batch(world, state)

    assert set(questions) == {"faction_guild", "npc_mira"}
    assert set(metadata) == set(questions)
    assert "faction:guild" in payload["entities"]
    assert "npc:mira" in payload["entities"]
    assert "npc:hero" not in payload["entities"]
    assert "npc:worker" not in payload["entities"]
    assert payload["entities"]["npc:mira"]["known_events"][0]["id"] == "market-dispute"
    assert "private_memories" not in payload["entities"]["npc:mira"]
    assert payload["entities"]["faction:guild"]["member_knowledge"]["mira"][0]["id"] == "market-dispute"


def test_jev_simulation_records_probabilistic_tendencies_only(monkeypatch) -> None:
    world = make_world()
    previous = make_state(day=1)
    previous.last_jev_evaluation_day = 1
    next_state = make_state(day=2)
    next_state.turn_index = 5

    class FakeJevClient:
        configured = True

        async def evaluate(self, state, questions):
            assert len(questions) == 2
            return JevResult(
                answers={
                    key: {
                        "type": "choice",
                        "choice": "trade" if key == "faction_guild" else "seek_information",
                        "confidence": 0.8,
                        "probabilities": {"trade": 0.8, "maintain_status_quo": 0.2},
                    }
                    for key in questions
                },
                model="typesafe/jev",
                usage={"input_tokens": 300, "output_tokens": 8},
            )

    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    result, warnings = asyncio.run(
        run_jev_social_simulation(world, previous, next_state, turn_index=5)
    )

    assert warnings == []
    assert result.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert result.last_jev_evaluation_day == 2
    assert result.last_jev_evaluation_turn == 5
    assert len(result.simulation_decisions) == 2
    assert {item.entity_type for item in result.simulation_decisions} == {"npc", "faction"}
    assert all(item.confidence == 0.8 for item in result.simulation_decisions)
    assert not any(event.event_type == "faction_action" for event in result.events)


def test_jev_simulation_is_not_called_when_disabled(monkeypatch) -> None:
    world = make_world()
    previous = make_state(day=1)
    next_state = make_state(day=2)

    class DisabledJevClient:
        configured = False

        async def evaluate(self, state, questions):
            raise AssertionError("disabled JEV must not be called")

    monkeypatch.setattr(jev_simulation, "JevClient", DisabledJevClient)
    result, warnings = asyncio.run(
        run_jev_social_simulation(world, previous, next_state, turn_index=5)
    )
    assert result.simulation_decisions == []
    assert result.last_jev_evaluation_day == 0
    assert warnings == []


def test_social_decision_batch_caps_questions_and_context_size() -> None:
    world = make_world()
    world.world_bible.characters = [
        CharacterProfile(
            id="hero",
            name="主角",
            simulation_tier="core",
        )
    ] + [
        CharacterProfile(
            id=f"support-{index}",
            name=f"次要人物{index}",
            role="城市居民",
            motivation="希望改善自己的处境。",
            simulation_tier="supporting",
        )
        for index in range(75)
    ]
    state = WorldState(
        schema_version=7,
        turn_index=75,
        day_index=5,
        minute_of_day=500,
        events=[
            WorldEventRecord(
                id=f"event-{index}",
                turn_index=index + 1,
                summary=f"次要人物{index}听到一则与城市贸易有关的消息。",
                known_by_character_ids=[f"support-{index}"],
                importance=2,
                day_index=5,
                minute_of_day=500,
            )
            for index in range(75)
        ],
    )
    payload, questions, metadata = build_social_decision_batch(world, state)
    import json

    assert 0 < len(questions) <= 60
    assert len(questions) == len(metadata)
    assert len(json.dumps(payload, ensure_ascii=False, separators=(",", ":"))) <= 24_000

 
def test_jev_router_uses_local_rule_for_explicit_unambiguous_action(monkeypatch) -> None:
    from app.schemas import GameTurnRequest, WorldLocation
    from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
    from app.services.decision_router import route_player_action

    world = make_world()
    world.protagonist_name = "主角"
    world.world_bible.locations = [WorldLocation(id="room",name="练习室",description="合成地点")]
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {"energy": {"label": "精力", "kind": "integer", "default": 50, "minimum": 0, "maximum": 100}},
        "actions": {"rest": {"label": "休息", "minutes": 30}},
    }
    request = GameTurnRequest(
        world=world,
        world_state=WorldState(
            schema_version=CURRENT_WORLD_STATE_SCHEMA_VERSION,
            current_location_id="room",
            entity_attributes={"character:hero": {"energy": 40}},
        ),
        player_action="我想休息",
    )

    class FakeJev:
        configured = True
        async def evaluate(self, state, questions):
            assert state["player_action"] == "我想休息"
            assert "local_0" in questions["route"]["criteria"]
            return JevResult(
                answers={"route": {"type": "choice", "choice": "local_0", "confidence": 0.93}},
                model="typesafe/jev",
                usage={"input_tokens": 40, "output_tokens": 2},
            )

    monkeypatch.setattr("app.services.decision_router.JevClient", FakeJev)
    route = asyncio.run(route_player_action(request))
    assert route.mode == "local"
    assert route.action_id == "rest"
    assert route.confidence == 0.93


def test_jev_router_escalates_ambiguous_or_low_confidence_actions(monkeypatch) -> None:
    from app.schemas import GameTurnRequest
    from app.services.decision_router import route_player_action

    world = make_world()
    world.protagonist_name = "主角"
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {},
        "actions": {"rest": {"label": "休息", "minutes": 30}},
    }
    request = GameTurnRequest(world=world, world_state=make_state(), player_action="我不想休息")
    assert asyncio.run(route_player_action(request)).mode == "deepseek"

    class FakeJev:
        configured = True
        async def evaluate(self, state, questions):
            return JevResult(
                answers={"route": {"type": "choice", "choice": "local_0", "confidence": 0.54}},
                model="typesafe/jev",
                usage={},
            )

    monkeypatch.setattr("app.services.decision_router.JevClient", FakeJev)
    route = asyncio.run(route_player_action(request.model_copy(update={"player_action": "我想休息"})))
    assert route.mode == "deepseek"
    assert route.reason == "jev_low_confidence"


def test_jev_unavailable_preserves_deepseek_fallback(monkeypatch) -> None:
    from app.schemas import GameTurnRequest
    from app.services.decision_router import route_player_action

    world = make_world()
    world.protagonist_name = "主角"
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {},
        "actions": {"rest": {"label": "休息", "minutes": 30}},
    }
    request = GameTurnRequest(world=world, world_state=make_state(), player_action="我想休息")

    class DisabledJev:
        configured = False

    monkeypatch.setattr("app.services.decision_router.JevClient", DisabledJev)
    route = asyncio.run(route_player_action(request))
    assert route.mode == "deepseek"
    assert route.reason == "jev_unavailable"



def test_jev_can_start_one_evidence_backed_low_risk_npc_plan_step(monkeypatch) -> None:
    from app.schemas import (
        NPCGoalDefinition, NPCGoalRecord, NPCPlanRecord, NPCPlanStepRecord,
        NPCScheduleEntry, WorldLocation,
    )

    world = make_world()
    world.world_bible.locations = [
        WorldLocation(id="port", name="港口", description="商会的货运码头。")
    ]
    mira = next(item for item in world.world_bible.characters if item.id == "mira")
    mira.goals = [
        NPCGoalDefinition(
            id="stabilize",
            title="稳定货运",
            description="查明货物运输受阻的原因。",
            priority=4,
        )
    ]
    mira.daily_schedule = [
        NPCScheduleEntry(
            id="port-duty",
            start_minute=0,
            end_minute=1440,
            location_id="port",
            activity="巡查港口",
        )
    ]

    previous = make_state(day=1)
    previous.last_jev_evaluation_day = 1
    next_state = make_state(day=2)
    next_state.turn_index = 5
    next_state.npc_goals = [
        NPCGoalRecord(
            character_id="mira",
            goal_id="stabilize",
            status="active",
            progress=0,
            current_step="调查港口货运",
        )
    ]
    next_state.npc_plans = [
        NPCPlanRecord(
            id="mira-plan",
            character_id="mira",
            goal_id="stabilize",
            title="查明货运延误",
            status="active",
            steps=[
                NPCPlanStepRecord(
                    id="inspect",
                    title="调查港口货运",
                    description="核实货物延误的原因。",
                    action_type="investigate",
                    location_id="port",
                    status="pending",
                ),
                NPCPlanStepRecord(
                    id="report",
                    title="整理调查结果",
                    action_type="prepare",
                    location_id="port",
                    depends_on_step_ids=["inspect"],
                    status="pending",
                ),
            ],
            current_step_id="inspect",
            last_event_id="market-dispute",
            created_turn=3,
            updated_turn=4,
        )
    ]

    class FakeJevClient:
        configured = True

        async def evaluate(self, payload, questions):
            assert "execute_current_step" in questions["npc_mira"]["criteria"]
            assert payload["entities"]["npc:mira"]["current_plan_step"]["title"] == "调查港口货运"
            return JevResult(
                answers={
                    "faction_guild": {
                        "type": "choice",
                        "choice": "trade",
                        "confidence": 0.82,
                    },
                    "npc_mira": {
                        "type": "choice",
                        "choice": "execute_current_step",
                        "confidence": 0.91,
                    },
                },
                model="typesafe/jev",
                usage={"input_tokens": 240, "output_tokens": 6},
            )

    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    result, warnings = asyncio.run(
        run_jev_social_simulation(world, previous, next_state, turn_index=5)
    )

    assert warnings == []
    plan = result.npc_plans[0]
    assert plan.current_step_id == "inspect"
    assert plan.steps[0].status == "in_progress"
    assert plan.steps[0].progress == 0
    action_events = [
        event for event in result.events
        if event.event_type == "npc_action" and event.turn_index == 5
    ]
    assert len(action_events) == 1
    assert "开始执行计划" in action_events[0].summary
    assert "mira" in action_events[0].known_by_character_ids
    assert any(
        memory.character_id == "mira" and memory.source_event_id == action_events[0].id
        for memory in result.npc_memories
    )


def test_jev_does_not_autonomously_start_social_or_remote_npc_plan_steps() -> None:
    from app.schemas import (
        NPCGoalDefinition, NPCGoalRecord, NPCPlanRecord, NPCPlanStepRecord,
        NPCScheduleEntry, WorldLocation,
    )

    world = make_world()
    world.world_bible.locations = [
        WorldLocation(id="port", name="港口", description="商会的货运码头。"),
        WorldLocation(id="office", name="办公室", description="商会办公室。"),
    ]
    mira = next(item for item in world.world_bible.characters if item.id == "mira")
    mira.goals = [
        NPCGoalDefinition(id="goal", title="处理争端", description="处理货运争端。")
    ]
    mira.daily_schedule = [
        NPCScheduleEntry(
            id="port-duty", start_minute=0, end_minute=1440,
            location_id="port", activity="巡查港口",
        )
    ]
    state = make_state()
    state.npc_goals = [NPCGoalRecord(character_id="mira", goal_id="goal", status="active")]
    state.npc_plans = [
        NPCPlanRecord(
            id="social-plan", character_id="mira", goal_id="goal", title="协商争端",
            steps=[
                NPCPlanStepRecord(
                    id="talk", title="与雇员交谈", action_type="conversation",
                    location_id="port", target_character_id="worker", status="pending",
                ),
                NPCPlanStepRecord(
                    id="travel", title="前往办公室", action_type="travel",
                    location_id="office", status="pending",
                ),
            ],
            current_step_id="talk", last_event_id="market-dispute",
        )
    ]
    payload, questions, metadata = build_social_decision_batch(world, state)
    assert "execute_current_step" not in questions["npc_mira"]["criteria"]
    assert "autonomous_plan_action" not in metadata["npc_mira"]



def test_jev_social_batch_caps_executable_npc_steps_to_state_delta_limit() -> None:
    from app.schemas import (
        NPCGoalDefinition, NPCGoalRecord, NPCPlanRecord, NPCPlanStepRecord,
        NPCScheduleEntry, WorldLocation,
    )

    world = make_world()
    world.world_bible.locations = [
        WorldLocation(id="port", name="港口", description="商会货运码头。")
    ]
    state = make_state()
    for index in range(5):
        character_id = f"support-{index}"
        character = CharacterProfile(
            id=character_id,
            name=f"支援人物{index}",
            simulation_tier="supporting",
            goals=[NPCGoalDefinition(
                id="goal", title="处理货运", description="调查货运情况。", priority=3,
            )],
            daily_schedule=[NPCScheduleEntry(
                id=f"schedule-{index}", start_minute=0, end_minute=1440,
                location_id="port", activity="在港口工作",
            )],
        )
        world.world_bible.characters.append(character)
        event_id = f"known-event-{index}"
        state.events.append(WorldEventRecord(
            id=event_id, turn_index=3, summary="港口货运出现延误。",
            known_by_character_ids=[character_id], importance=2,
            day_index=2, minute_of_day=500,
        ))
        state.npc_goals.append(NPCGoalRecord(
            character_id=character_id, goal_id="goal", status="active",
        ))
        state.npc_plans.append(NPCPlanRecord(
            id=f"plan-{index}", character_id=character_id, goal_id="goal",
            title="调查货运",
            steps=[
                NPCPlanStepRecord(
                    id="inspect", title="调查货运", action_type="investigate",
                    location_id="port", status="pending",
                ),
                NPCPlanStepRecord(
                    id="report", title="整理结果", action_type="prepare",
                    location_id="port", depends_on_step_ids=["inspect"], status="pending",
                ),
            ],
            current_step_id="inspect", last_event_id=event_id,
        ))

    _payload, questions, metadata = build_social_decision_batch(world, state)
    offered = [
        key for key, meta in metadata.items()
        if meta.get("autonomous_plan_action")
    ]
    assert len(offered) <= 4
    assert sum(
        "execute_current_step" in questions[key]["criteria"]
        for key in questions
    ) <= 4



def test_jev_executes_bounded_internal_faction_strategy_with_known_member_evidence(monkeypatch) -> None:
    world = make_world()
    previous = make_state(day=1)
    previous.last_jev_evaluation_day = 1
    next_state = make_state(day=2)
    next_state.turn_index = 5

    class FakeJevClient:
        configured = True

        async def evaluate(self, payload, questions):
            assert "market-dispute" in payload["entities"]["faction:guild"]["member_knowledge"]["mira"][0]["id"]
            return JevResult(
                answers={
                    "faction_guild": {
                        "type": "choice",
                        "choice": "internal_reform",
                        "confidence": 0.93,
                    },
                    "npc_mira": {
                        "type": "choice",
                        "choice": "seek_information",
                        "confidence": 0.82,
                    },
                },
                model="typesafe/jev",
                usage={"input_tokens": 180, "output_tokens": 5},
            )

    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    result, warnings = asyncio.run(
        run_jev_social_simulation(world, previous, next_state, turn_index=5)
    )

    assert warnings == []
    faction_events = [
        event for event in result.events
        if event.event_type == "faction_action" and event.turn_index == 5
    ]
    assert len(faction_events) == 1
    assert "调整内部制度" in faction_events[0].summary
    assert faction_events[0].participant_character_ids == ["mira"]
    assert faction_events[0].known_by_character_ids == ["mira"]
    faction_state = next(item for item in result.faction_states if item.faction_id == "guild")
    assert faction_state.cohesion == 64
    assert faction_state.influence == 55
    assert faction_state.last_event_id == faction_events[0].id


def test_jev_does_not_execute_faction_strategy_without_member_evidence(monkeypatch) -> None:
    world = make_world()
    previous = make_state(day=1)
    previous.last_jev_evaluation_day = 1
    next_state = make_state(day=2)
    next_state.turn_index = 5
    next_state.events[0].known_by_character_ids = []

    class FakeJevClient:
        configured = True

        async def evaluate(self, payload, questions):
            return JevResult(
                answers={
                    "faction_guild": {
                        "type": "choice",
                        "choice": "mobilization",
                        "confidence": 0.99,
                    },
                    "npc_mira": {
                        "type": "choice",
                        "choice": "avoid_risk",
                        "confidence": 0.88,
                    },
                },
                model="typesafe/jev",
                usage={},
            )

    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    result, warnings = asyncio.run(
        run_jev_social_simulation(world, previous, next_state, turn_index=5)
    )

    assert warnings == []
    assert not any(
        event.event_type == "faction_action" and event.turn_index == 5
        for event in result.events
    )
    assert next(item for item in result.faction_states if item.faction_id == "guild").cohesion == 62



def test_faction_autonomy_requires_evidence_newer_than_last_action(monkeypatch) -> None:
    world = make_world()
    previous = make_state(day=1)
    previous.last_jev_evaluation_day = 1
    next_state = make_state(day=2)
    next_state.turn_index = 6
    next_state.faction_states[0].last_updated_turn = 4

    class FakeJevClient:
        configured = True

        async def evaluate(self, payload, questions):
            assert payload["entities"]["faction:guild"]["has_fresh_member_evidence"] is False
            return JevResult(
                answers={
                    "faction_guild": {
                        "type": "choice",
                        "choice": "mobilization",
                        "confidence": 0.99,
                    },
                    "npc_mira": {
                        "type": "choice",
                        "choice": "avoid_risk",
                        "confidence": 0.90,
                    },
                },
                model="typesafe/jev",
                usage={},
            )

    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    result, warnings = asyncio.run(
        run_jev_social_simulation(world, previous, next_state, turn_index=6)
    )

    assert warnings == []
    assert not any(
        event.event_type == "faction_action" and event.turn_index == 6
        for event in result.events
    )
    assert result.faction_states[0].cohesion == 62



def test_jev_faction_router_can_choose_targeted_diplomacy_and_trade(monkeypatch) -> None:
    world = make_world()
    world.world_bible.factions[0].resources.append("情报")
    world.world_bible.factions.append(
        WorldFaction(
            id="academy",
            name="星辉学院",
            goal="研究并保存知识。",
            resources=["资金", "情报"],
        )
    )
    next(item for item in world.world_bible.characters if item.id == "worker").faction_ids = ["academy"]
    previous = make_state(day=1)
    previous.last_jev_evaluation_day = 1
    next_state = make_state(day=2)
    next_state.turn_index = 5
    next_state.faction_states[0].resource_levels["情报"] = 50
    next_state.faction_states.append(FactionStateRecord(
        faction_id="academy",
        member_character_ids=["mira"],
        influence=50,
        cohesion=50,
        resource_levels={"资金": 50, "情报": 50},
    ))

    class FakeJevClient:
        configured = True

        async def evaluate(self, payload, questions):
            criteria = questions["faction_guild"]["criteria"]
            assert "diplomacy__academy" in criteria
            assert "trade__academy__exchange_0" in criteria
            return JevResult(
                answers={
                    "faction_guild": {
                        "type": "choice",
                        "choice": "trade__academy__exchange_0",
                        "confidence": 0.94,
                    },
                    "npc_mira": {
                        "type": "choice",
                        "choice": "avoid_risk",
                        "confidence": 0.88,
                    },
                },
                model="typesafe/jev",
                usage={"input_tokens": 180, "output_tokens": 5},
            )

    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    result, warnings = asyncio.run(
        run_jev_social_simulation(world, previous, next_state, turn_index=5)
    )

    assert warnings == []
    states = {item.faction_id: item for item in result.faction_states}
    assert states["guild"].resource_levels["资金"] == 47
    assert states["guild"].resource_levels["情报"] == 51
    assert states["academy"].resource_levels["资金"] == 51
    assert states["academy"].resource_levels["情报"] == 49
    trade_events = [
        event for event in result.events
        if event.event_type == "faction_action" and event.turn_index == 5
    ]
    assert len(trade_events) == 1
    assert "一单位资金交换一单位情报" in trade_events[0].summary


def test_jev_intelligence_action_never_claims_unverified_intel(monkeypatch) -> None:
    world = make_world()
    world.world_bible.factions.append(
        WorldFaction(id="academy", name="星辉学院", goal="研究知识。", resources=["资金"])
    )
    next(item for item in world.world_bible.characters if item.id == "worker").faction_ids = ["academy"]
    previous = make_state(day=1)
    previous.last_jev_evaluation_day = 1
    next_state = make_state(day=2)
    next_state.turn_index = 5
    next_state.faction_states[0].resource_levels["情报"] = 50
    next_state.faction_states.append(FactionStateRecord(
        faction_id="academy",
        member_character_ids=["mira"],
        resource_levels={"资金": 50},
    ))

    class FakeJevClient:
        configured = True
        async def evaluate(self, payload, questions):
            assert "intelligence__academy" in questions["faction_guild"]["criteria"]
            return JevResult(
                answers={
                    "faction_guild": {
                        "type": "choice",
                        "choice": "intelligence__academy",
                        "confidence": 0.91,
                    },
                    "npc_mira": {"type": "choice", "choice": "avoid_risk", "confidence": 0.9},
                },
                model="typesafe/jev",
                usage={},
            )

    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    result, warnings = asyncio.run(
        run_jev_social_simulation(world, previous, next_state, turn_index=5)
    )
    assert warnings == []
    event = next(
        event for event in result.events
        if event.event_type == "faction_action" and event.turn_index == 5
    )
    assert "尚未获得可确认的新情报" in event.summary
    assert "发现了" not in event.summary



def test_jev_completes_npc_plan_step_only_with_new_known_evidence(monkeypatch) -> None:
    from app.schemas import (
        NPCGoalDefinition, NPCGoalRecord, NPCPlanRecord, NPCPlanStepRecord,
        NPCScheduleEntry, WorldLocation,
    )

    world = make_world()
    world.world_bible.locations = [
        WorldLocation(id="port", name="港口", description="货运码头。")
    ]
    mira = next(item for item in world.world_bible.characters if item.id == "mira")
    mira.goals = [
        NPCGoalDefinition(id="inspect", title="查明货运延误", description="调查货物为何延误。")
    ]
    mira.daily_schedule = [
        NPCScheduleEntry(
            id="port-duty", start_minute=0, end_minute=1440,
            location_id="port", activity="巡查港口",
        )
    ]
    previous = make_state(day=1)
    previous.last_jev_evaluation_day = 1
    next_state = make_state(day=2)
    next_state.turn_index = 6
    next_state.events.append(WorldEventRecord(
        id="npc-action-start", turn_index=4,
        summary="米拉开始调查港口货运延误。",
        known_by_character_ids=["mira"], importance=2,
        day_index=1, minute_of_day=600,
    ))
    next_state.events.append(WorldEventRecord(
        id="inspection-result", turn_index=5,
        summary="港口账簿证实货物因仓库登记错误而延误，米拉完成核对。",
        known_by_character_ids=["mira"], importance=3,
        day_index=2, minute_of_day=520,
    ))
    next_state.npc_goals = [
        NPCGoalRecord(character_id="mira", goal_id="inspect", status="active")
    ]
    next_state.npc_plans = [
        NPCPlanRecord(
            id="mira-plan", character_id="mira", goal_id="inspect",
            title="查明货运延误", status="active",
            steps=[
                NPCPlanStepRecord(
                    id="investigate", title="调查港口货运",
                    description="核对账簿和货物记录。",
                    action_type="investigate", location_id="port",
                    status="in_progress", progress=0,
                    last_event_id="npc-action-start", created_turn=3, updated_turn=4,
                ),
                NPCPlanStepRecord(
                    id="report", title="整理调查结果", action_type="prepare",
                    location_id="port", depends_on_step_ids=["investigate"],
                    status="pending",
                ),
            ],
            current_step_id="investigate", last_event_id="npc-action-start",
            created_turn=3, updated_turn=4,
        )
    ]

    class FakeJevClient:
        configured = True
        async def evaluate(self, payload, questions):
            criteria = questions["npc_mira"]["criteria"]
            option = next(key for key in criteria if key.startswith("complete__"))
            assert payload["entities"]["npc:mira"]["completion_evidence"][0]["event_id"] == "inspection-result"
            return JevResult(
                answers={
                    "faction_guild": {"type": "choice", "choice": "maintain_status_quo", "confidence": 0.9},
                    "npc_mira": {"type": "choice", "choice": option, "confidence": 0.96},
                },
                model="typesafe/jev",
                usage={"input_tokens": 180, "output_tokens": 4},
            )

    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    result, warnings = asyncio.run(
        run_jev_social_simulation(world, previous, next_state, turn_index=6)
    )
    assert warnings == []
    plan = result.npc_plans[0]
    assert plan.steps[0].status == "completed"
    assert plan.steps[0].progress == 100
    assert plan.current_step_id == "report"
    completion_events = [
        event for event in result.events
        if event.event_type == "npc_action" and event.turn_index == 6
    ]
    assert len(completion_events) == 1
    assert completion_events[0].caused_by_event_ids == ["inspection-result"]


def test_jev_does_not_offer_npc_plan_completion_without_new_known_evidence() -> None:
    from app.schemas import (
        NPCGoalDefinition, NPCGoalRecord, NPCPlanRecord, NPCPlanStepRecord,
        NPCScheduleEntry, WorldLocation,
    )

    world = make_world()
    world.world_bible.locations = [
        WorldLocation(id="port", name="港口", description="货运码头。")
    ]
    mira = next(item for item in world.world_bible.characters if item.id == "mira")
    mira.goals = [
        NPCGoalDefinition(id="inspect", title="查明货运延误", description="调查货物为何延误。")
    ]
    mira.daily_schedule = [
        NPCScheduleEntry(
            id="port-duty", start_minute=0, end_minute=1440,
            location_id="port", activity="巡查港口",
        )
    ]
    state = make_state(day=2)
    state.npc_goals = [
        NPCGoalRecord(character_id="mira", goal_id="inspect", status="active")
    ]
    state.npc_plans = [
        NPCPlanRecord(
            id="mira-plan", character_id="mira", goal_id="inspect",
            title="查明货运延误", status="active",
            steps=[
                NPCPlanStepRecord(
                    id="investigate", title="调查港口货运",
                    action_type="investigate", location_id="port",
                    status="in_progress", last_event_id="market-dispute",
                    created_turn=3, updated_turn=4,
                ),
                NPCPlanStepRecord(
                    id="report", title="整理调查结果", action_type="prepare",
                    location_id="port", depends_on_step_ids=["investigate"],
                    status="pending",
                ),
            ],
            current_step_id="investigate", last_event_id="market-dispute",
            created_turn=3, updated_turn=4,
        )
    ]
    from app.services.state_engine import resolve_npc_presence
    presence = resolve_npc_presence(world, state.day_index, state.minute_of_day, state.npc_travel)
    presence_by_id = {item.character_id: item for item in presence}
    assert jev_simulation._eligible_autonomous_plan_completion(
        world, state, "mira", presence_by_id
    ) is None



def test_jev_can_schedule_one_co_located_npc_interaction_from_shared_evidence(monkeypatch) -> None:
    from app.schemas import NPCScheduleEntry, WorldLocation

    world = make_world()
    world.world_bible.locations = [
        WorldLocation(id="port", name="港口", description="货运码头。")
    ]
    mira = next(item for item in world.world_bible.characters if item.id == "mira")
    worker = next(item for item in world.world_bible.characters if item.id == "worker")
    worker.simulation_tier = "supporting"
    for character, schedule_id in ((mira, "mira-port"), (worker, "worker-port")):
        character.daily_schedule = [
            NPCScheduleEntry(
                id=schedule_id, start_minute=0, end_minute=1440,
                location_id="port", activity="在港口工作",
            )
        ]
    previous = make_state(day=1)
    previous.last_jev_evaluation_day = 1
    next_state = make_state(day=2)
    next_state.turn_index = 5
    next_state.events[0].known_by_character_ids = ["mira", "worker"]
    # Both snapshots refer to the same authoritative historical occurrence.
    # Dispatch must not treat a changed past record as newly accepted evidence.
    previous.events[0] = next_state.events[0].model_copy(deep=True)

    class FakeJevClient:
        configured = True
        async def evaluate(self, payload, questions):
            criteria = questions["npc_mira"]["criteria"]
            option = next(key for key in criteria if key.endswith("_talk"))
            assert payload["entities"]["npc:mira"]["possible_interactions"][0]["target"] == "普通雇员"
            assert payload["entities"]["npc:mira"]["possible_interactions"][0]["shared_event"] == "商会的货物运输受到阻碍。"
            assert not any(key.endswith("_talk") for key in questions["npc_worker"]["criteria"])
            return JevResult(
                answers={
                    "faction_guild": {
                        "type": "choice", "choice": "maintain_status_quo", "confidence": 0.9
                    },
                    "npc_mira": {"type": "choice", "choice": option, "confidence": 0.92},
                    "npc_worker": {
                        "type": "choice", "choice": "continue_routine", "confidence": 0.85
                    },
                },
                model="typesafe/jev",
                usage={"input_tokens": 220, "output_tokens": 5},
            )

    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    result, warnings = asyncio.run(
        run_jev_social_simulation(world, previous, next_state, turn_index=5)
    )
    assert warnings == []
    interactions = [
        event for event in result.events
        if event.event_type == "npc_interaction" and event.turn_index == 5
    ]
    assert len(interactions) == 1
    assert set(interactions[0].participant_character_ids) == {"mira", "worker"}
    assert interactions[0].caused_by_event_ids == ["market-dispute"]
    assert any(
        memory.character_id == "mira" and memory.source_event_id == interactions[0].id
        for memory in result.npc_memories
    )
    assert any(
        memory.character_id == "worker" and memory.source_event_id == interactions[0].id
        for memory in result.npc_memories
    )


def test_jev_does_not_offer_npc_interaction_without_shared_knowledge_or_presence() -> None:
    from app.schemas import NPCScheduleEntry, WorldLocation
    from app.services.state_engine import resolve_npc_presence

    world = make_world()
    world.world_bible.locations = [
        WorldLocation(id="port", name="港口", description="货运码头。"),
        WorldLocation(id="archive", name="档案馆", description="保存档案。"),
    ]
    mira = next(item for item in world.world_bible.characters if item.id == "mira")
    worker = next(item for item in world.world_bible.characters if item.id == "worker")
    worker.simulation_tier = "supporting"
    mira.daily_schedule = [
        NPCScheduleEntry(id="mira-port", start_minute=0, end_minute=1440, location_id="port", activity="工作")
    ]
    worker.daily_schedule = [
        NPCScheduleEntry(id="worker-archive", start_minute=0, end_minute=1440, location_id="archive", activity="工作")
    ]
    state = make_state(day=2)
    presence = resolve_npc_presence(world, state.day_index, state.minute_of_day, state.npc_travel)
    presence_by_id = {item.character_id: item for item in presence}
    assert jev_simulation._eligible_npc_interactions(
        world, state, "mira", presence_by_id
    ) == {}



def test_jev_evaluates_directional_npc_relationship_from_shared_interaction(monkeypatch) -> None:
    world = make_world()
    previous = make_state(day=1)
    previous.last_jev_evaluation_day = 1
    next_state = make_state(day=2)
    next_state.turn_index = 5
    next_state.events[0].event_type = "npc_interaction"
    next_state.events[0].participant_character_ids = ["mira", "worker"]
    next_state.events[0].known_by_character_ids = ["mira", "worker"]
    # The earlier snapshot already contained this shared interaction.
    previous.events[0] = next_state.events[0].model_copy(deep=True)

    class FakeJevClient:
        configured = True
        async def evaluate(self, payload, questions):
            relation_key = next(key for key in questions if key.startswith("npc_rel_"))
            assert relation_key == "npc_rel_mira_worker"
            assert payload["entities"]["npc:mira"]["relationship_states"] == []
            assert "信任 0" in questions[relation_key]["instructions"]
            assert len(questions[relation_key]["criteria"]) == 10
            # Real JEV returns all probabilities, not just its selected option.
            probabilities = {key: 0.08 for key in questions[relation_key]["criteria"]}
            probabilities["trust_increase"] = 0.01
            probabilities["unrequested_option"] = 1.0
            return JevResult(
                answers={
                    "faction_guild": {
                        "type": "choice", "choice": "maintain_status_quo", "confidence": 0.9
                    },
                    relation_key: {
                        "type": "choice", "choice": "trust_increase", "confidence": 0.94,
                        "probabilities": probabilities
                    },
                },
                model="typesafe/jev",
                usage={"input_tokens": 220, "output_tokens": 5},
            )

    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    result, warnings = asyncio.run(
        run_jev_social_simulation(world, previous, next_state, turn_index=5)
    )
    assert warnings == []
    assert len(result.npc_relationships) == 1
    relationship = result.npc_relationships[0]
    assert relationship.source_character_id == "mira"
    assert relationship.target_character_id == "worker"
    assert relationship.trust == 3
    assert relationship.last_event_id == "market-dispute"
    decision = next(
        item for item in result.simulation_decisions
        if item.decision_type == "npc_relationship"
    )
    assert decision.selected_option == "trust_increase"
    assert decision.confidence == 0.94
    assert len(decision.probabilities) == 8
    assert decision.probabilities["trust_increase"] == 0.01
    assert "unrequested_option" not in decision.probabilities
    assert all(value in (0.01, 0.08) for value in decision.probabilities.values())
    assert WorldState.model_validate(result.model_dump(mode="json")) == result
    usage = next(item for item in result.model_usage if item.task_type == "social_simulation")
    assert usage.provider == "jev"
    assert usage.model == "typesafe/jev"
    assert usage.input_tokens == 220
    assert usage.output_tokens == 5
    assert usage.total_tokens == 225


def test_jev_does_not_evaluate_npc_relationship_without_mutual_interaction_knowledge() -> None:
    world = make_world()
    state = make_state(day=2)
    state.events[0].event_type = "npc_interaction"
    state.events[0].participant_character_ids = ["mira", "worker"]
    state.events[0].known_by_character_ids = ["mira"]
    _, questions, _ = build_social_decision_batch(world, state)
    assert not any(key.startswith("npc_rel_") for key in questions)



def test_action_router_preserves_jev_usage_when_escalating(monkeypatch) -> None:
    from app.schemas import GameTurnRequest
    from app.services import decision_router

    world = make_world()
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {},
        "actions": {"rest": {"label": "休息", "minutes": 30}},
    }
    request = GameTurnRequest(
        world=world,
        world_state=make_state(day=2),
        player_action="我想休息",
    )

    class FakeJevClient:
        configured = True
        async def evaluate(self, state, questions):
            return JevResult(
                answers={
                    "route": {"type": "choice", "choice": "deepseek", "confidence": 0.95}
                },
                model="typesafe/jev",
                usage={"input_tokens": 35, "output_tokens": 4},
            )

    monkeypatch.setattr(decision_router, "JevClient", FakeJevClient)
    route = asyncio.run(decision_router.route_player_action(request))
    assert route.mode == "deepseek"
    assert route.usage == {"input_tokens": 35, "output_tokens": 4}



def test_action_router_skips_jev_when_jev_price_is_unknown_under_budget(monkeypatch) -> None:
    from app.schemas import GameTurnRequest
    from app.services import decision_router

    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "1")
    monkeypatch.setenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("EDEN_PRIMARY_OUTPUT_USD_PER_MILLION", "2")
    monkeypatch.setenv("EDEN_JEV_INPUT_USD_PER_MILLION", "")
    monkeypatch.setenv("EDEN_JEV_OUTPUT_USD_PER_MILLION", "")
    world = make_world()
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {},
        "actions": {"rest": {"label": "休息", "minutes": 30}},
    }
    state = make_state(day=2)
    state.budget_enabled = True
    state.budget_limit_usd = 1
    state.budget_tracking_started_turn = 1

    class FakeJevClient:
        configured = True
        async def evaluate(self, state, questions):
            raise AssertionError("JEV must not be called without a configured price")

    monkeypatch.setattr(decision_router, "JevClient", FakeJevClient)
    route = asyncio.run(decision_router.route_player_action(GameTurnRequest(
        world=world,
        world_state=state,
        player_action="我想休息",
    )))
    assert route.mode == "deepseek"
    assert route.reason == "budget_skipped_jev"



def test_story_director_uses_local_fallback_when_primary_budget_is_exhausted(monkeypatch) -> None:
    from app.schemas import GameTurnRequest
    from app.services import story_director

    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "0.000001")
    monkeypatch.setenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("EDEN_PRIMARY_OUTPUT_USD_PER_MILLION", "2")
    world = make_world()
    state = make_state(day=2)
    state.budget_enabled = True
    state.budget_limit_usd = 0.000001
    state.budget_tracking_started_turn = 1

    class FakePrimaryClient:
        configured = True
        async def complete(self, messages, **kwargs):
            raise AssertionError("primary model must be blocked before network call")

    monkeypatch.setattr(story_director, "OpenAICompatibleClient", FakePrimaryClient)
    _turn, _delta, model, cache = asyncio.run(story_director.direct_story_turn(
        GameTurnRequest(world=world, world_state=state, player_action="继续调查档案馆")
    ))
    assert model == "budget-fallback"
    assert cache.budget_blocked is True


def test_jev_proposal_boundary_defers_all_world_mutation_until_state_transition(monkeypatch):
    from dataclasses import replace
    from app.compat.legacy_runtime import runtime_metadata_from_legacy_state
    from app.services.state_transition import StateTransitionService, SocialSimulationProposal

    world = make_world()
    previous = make_state(day=1)
    next_state = make_state(day=2)
    next_state.turn_index = 5
    before = next_state.model_dump(mode="json")
    previous_before = previous.model_dump(mode="json")
    runtime = runtime_metadata_from_legacy_state(next_state)
    provider_calls = []

    class FakeJevClient:
        configured = True

        async def evaluate(self, payload, questions):
            provider_calls.append(questions)
            return JevResult(
                answers={"faction_guild": {"type": "choice", "choice": "internal_reform",
                                           "confidence": 0.93}},
                model="mock-jev", usage={"input_tokens": 180, "output_tokens": 5},
            )

    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    real_apply = StateTransitionService.apply_legacy_delta
    accepted_calls = []

    def spy(*args, **kwargs):
        accepted_calls.append((args, kwargs))
        return real_apply(*args, **kwargs)

    monkeypatch.setattr(StateTransitionService, "apply_legacy_delta", staticmethod(spy))
    proposal = asyncio.run(propose_jev_social_simulation(
        world, previous, next_state, 5, runtime_metadata=runtime,
    ))
    assert isinstance(proposal, SocialSimulationProposal)
    assert len(provider_calls) == 1
    assert accepted_calls == []
    assert next_state.model_dump(mode="json") == before
    assert previous.model_dump(mode="json") == previous_before
    assert runtime.total_calls == 1
    assert len(proposal.faction_actions) == 1
    assert proposal.decisions[0].selected_option == "internal_reform"

    # An invalid source stays a proposal; diagnostic decisions are not accepted facts.
    invalid_action = proposal.faction_actions[0].model_copy(update={"source_event_id": "missing"})
    invalid = replace(proposal, faction_actions=(invalid_action,))
    blocked, warnings = StateTransitionService.apply_social_proposal(world, next_state, invalid)
    assert warnings
    assert blocked.faction_states[0].cohesion == 62
    assert not any(e.event_type == "faction_action" for e in blocked.events)
    assert len(blocked.simulation_decisions) == 1
    assert next_state.model_dump(mode="json") == before

    accepted, warnings = StateTransitionService.apply_social_proposal(world, next_state, proposal)
    assert warnings == []
    assert len(accepted_calls) == 2
    assert accepted.turn_index == 5
    assert accepted.minute_of_day == next_state.minute_of_day
    assert accepted.faction_states[0].cohesion == 64
    assert accepted.last_jev_evaluation_day == 2
    assert accepted.last_jev_evaluation_turn == 5
    assert len(accepted.simulation_decisions) == 1
    assert accepted.simulation_decisions[0] == proposal.decisions[0]
    assert accepted.simulation_decisions[0] is not proposal.decisions[0]
    event = next(e for e in accepted.events if e.event_type == "faction_action")
    assert event.caused_by_event_ids == ["market-dispute"]
    assert next_state.model_dump(mode="json") == before
    assert runtime.total_calls == 1

    duplicate, warnings = StateTransitionService.apply_social_proposal(world, accepted, proposal)
    assert duplicate == accepted
    assert duplicate is not accepted
    assert warnings
    stale_state = next_state.model_copy(update={"turn_index": 6}, deep=True)
    stale, warnings = StateTransitionService.apply_social_proposal(world, stale_state, proposal)
    assert stale == stale_state
    assert warnings
    assert len(accepted_calls) == 2


def test_jev_proposal_boundary_budget_skip_does_not_mutate_snapshot(monkeypatch):
    from types import SimpleNamespace
    from app.compat.legacy_runtime import runtime_metadata_from_legacy_state
    from app.services.state_transition import StateTransitionService

    world = make_world()
    previous, next_state = make_state(day=1), make_state(day=2)
    next_state.turn_index = 5
    before = next_state.model_dump(mode="json")
    runtime = runtime_metadata_from_legacy_state(next_state)

    class FakeJevClient:
        configured = True

        async def evaluate(self, *args):
            raise AssertionError("budget blocked JEV must not call provider")

    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    monkeypatch.setattr(jev_simulation, "check_runtime_budget",
                        lambda *args, **kwargs: SimpleNamespace(allowed=False))
    proposal = asyncio.run(propose_jev_social_simulation(
        world, previous, next_state, 5, runtime_metadata=runtime,
    ))
    assert proposal is not None
    assert next_state.model_dump(mode="json") == before
    assert proposal.decisions == ()
    assert proposal.faction_actions == ()
    assert runtime.total_calls == 0
    accepted, warnings = StateTransitionService.apply_social_proposal(world, next_state, proposal)
    assert accepted.last_jev_evaluation_turn == 5
    assert accepted.last_jev_evaluation_day == 2
    assert "预算保护" in warnings[0]
    assert accepted.simulation_decisions == []
    assert accepted.events == next_state.events
    assert next_state.model_dump(mode="json") == before

def test_jev_proposal_boundary_rejects_corrupt_history_and_same_clock_stale_candidate(monkeypatch):
    from dataclasses import replace
    from app.compat.legacy_runtime import runtime_metadata_from_legacy_state
    from app.services.state_transition import StateTransitionService

    world = make_world()
    previous, next_state = make_state(day=1), make_state(day=2)
    next_state.turn_index = 5

    class FakeJevClient:
        configured = True

        async def evaluate(self, payload, questions):
            return JevResult(
                answers={"faction_guild": {"type": "choice", "choice": "internal_reform",
                                          "confidence": 0.93}},
                model="mock-jev", usage={"input_tokens": 10, "output_tokens": 2},
            )

    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    runtime = runtime_metadata_from_legacy_state(next_state)
    proposal = asyncio.run(propose_jev_social_simulation(
        world, previous, next_state, 5, runtime_metadata=runtime,
    ))
    assert proposal is not None
    assert len(proposal.faction_actions) == 1
    stale = next_state.model_copy(deep=True)
    stale.faction_states[0].cohesion += 1
    blocked, warnings = StateTransitionService.apply_social_proposal(world, stale, proposal)
    assert blocked == stale
    assert blocked is not stale
    assert warnings

    corrupt = next_state.model_copy(deep=True)
    corrupt.events.append(corrupt.events[0].model_copy(deep=True))
    corrupt_before = corrupt.model_dump(mode="json")
    # F4-F: a second attempt in the same candidate ledger is prohibited,
    # even if a new dispatcher is constructed against a changed snapshot.
    assert asyncio.run(propose_jev_social_simulation(
        world, previous, corrupt, 5, runtime_metadata=runtime,
    )) is None
    assert runtime.total_calls == 1

    # Independently exercise the F3 acceptance fence with a fresh candidate.
    fresh_runtime = runtime_metadata_from_legacy_state(corrupt)
    corrupt_proposal = asyncio.run(propose_jev_social_simulation(
        world, previous, corrupt, 5, runtime_metadata=fresh_runtime,
    ))
    assert corrupt_proposal is not None
    for candidate in (
        corrupt_proposal,
        replace(corrupt_proposal, faction_actions=(), decisions=()),
    ):
        rejected, warnings = StateTransitionService.apply_social_proposal(
            world, corrupt, candidate,
        )
        assert rejected == corrupt
        assert rejected is not corrupt
        assert any("重复的历史事件 ID" in warning for warning in warnings)
    assert corrupt.model_dump(mode="json") == corrupt_before

def test_jev_proposal_boundary_both_api_paths_keep_background_evidence_distinct(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from app import main as main_module
    from app.repositories.sessions import append_turn, create_session
    from app.schemas import CacheMetrics, StateDelta, StoryTurn
    from app.services.decision_router import ActionRoute

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "jev-proposal-boundary.db"))
    world = make_world()
    summary = "港口商会在米拉的倡议下，开始调整内部制度与分工。"
    draft = StoryTurn(
        chapter=summary, narration=summary, speaker_name="虚构见证者",
        speaker_role="见证者", dialogue="玩家行动成功。",
    )
    created = create_session(world, draft)
    sid = created["session_id"]
    prior = created["world_state"].model_copy(deep=True)
    prior.turn_index = 1
    prior.day_index = 1
    prior.minute_of_day = 1430
    prior.world_time = "第 1 天 23:50"
    prior.events = [WorldEventRecord(
        id="market-dispute", turn_index=1, day_index=1, minute_of_day=1300,
        summary="商会的货物运输受到阻碍。", known_by_character_ids=["mira"],
        importance=3,
    )]
    prior.faction_states = make_state().faction_states
    assert append_turn(sid, "历史行动", draft, ["历史行动"], prior, 0, "prior") == 1

    delta = StateDelta(time_advance_minutes=20, events=[{
        "id": "unaccepted-player-claim", "summary": summary, "location_id": "missing",
    }])

    async def fake_story(_request, *, runtime_metadata=None):
        return draft, delta, "local-fallback", CacheMetrics()

    async def fake_route(_request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="test")

    provider_calls = []

    class FakeJevClient:
        configured = True

        async def evaluate(self, payload, questions):
            provider_calls.append(questions)
            return JevResult(
                answers={"faction_guild": {"type": "choice", "choice": "internal_reform",
                                          "confidence": 0.93}},
                model="mock-jev", usage={"input_tokens": 10, "output_tokens": 2},
            )

    monkeypatch.setattr(main_module, "direct_story_turn", fake_story)
    monkeypatch.setattr(main_module, "route_player_action", fake_route)
    monkeypatch.setattr(jev_simulation, "JevClient", FakeJevClient)
    monkeypatch.setattr(jev_simulation, "check_runtime_budget",
                        lambda *args, **kwargs: SimpleNamespace(allowed=True, estimated_cost_usd=0.001))
    client = TestClient(main_module.app)
    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": prior.model_dump(mode="json"),
        "history": ["历史行动"], "player_action": "调整制度",
    })
    saved = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "调整制度", "request_id": "next",
    })
    assert len(provider_calls) == 2
    for response in (ephemeral, saved):
        assert response.status_code == 200, response.text
        result = response.json()
        state = result["world_state"]
        assert state["turn_index"] == 2
        assert state["day_index"] == 2
        assert state["minute_of_day"] == 10
        assert state["last_jev_evaluation_turn"] == 2
        assert state["faction_states"][0]["cohesion"] == 64
        assert len(state["simulation_decisions"]) == 1
        events = [e for e in state["events"] if e["event_type"] == "faction_action"]
        assert len(events) == 1
        assert events[0]["caused_by_event_ids"] == ["market-dispute"]
        assert events[0]["summary"] == summary
        assert state["faction_states"][0]["last_event_id"] == events[0]["id"]
        assert not any(e["event_type"] == "story_event" and e["summary"] == summary
                       for e in state["events"])
        assert state["model_usage_total_calls"] == 1
        assert state["model_usage"][-1]["task_type"] == "social_simulation"
        # Even an accepted background event with identical text cannot grant
        # a primary proposal a receipt or authorize its unaccepted narration.
        assert result["turn"]["chapter"] == "事件待确认"
        assert "尚未得到确认" in result["turn"]["narration"]
    loaded = client.get(f"/api/sessions/{sid}").json()
    assert loaded["current_turn"] == saved.json()["turn"]
    assert loaded["world_state"] == saved.json()["world_state"]
    assert loaded["turn_count"] == 2

