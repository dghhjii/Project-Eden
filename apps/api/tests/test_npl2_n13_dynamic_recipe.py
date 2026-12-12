"""NPL2-N13 dynamic recipe: real F4-shaped Fake JEV, live N01-N05 binding."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace

import pytest

from app.domain.runtime import SessionRuntimeMetadata
from app.schemas import CacheMetrics, GameTurnRequest, StateDelta, StoryTurn
from app.services.budget_manager import BudgetDecision
from app.services.decision_router import ActionRoute
from app.services import turn_coordinator as f4
from app.services import npl_dsl_compiler as n06
from app.services import npl_constraints_scheduling as n05
from app.services.jev_port import JevResult, prepare_jev_batch
from app.services import npl_dynamic_recipe as n13
from app.services import npl_environment_task as n04
from test_npl2_n06_typed_dsl import complete


class FakeJevPort:
    configured = True
    model = "fake-npl13"

    def __init__(self, payload):
        self.payload = deepcopy(payload)
        self.calls = []

    async def evaluate(self, state, questions):
        request = prepare_jev_batch(state, questions)
        self.calls.append(request)
        return JevResult(
            answers={n13.QUESTION_KEY: deepcopy(self.payload)},
            model=self.model,
            usage={"input_tokens": 180, "output_tokens": 90},
        )


def context():
    world, state, _ = complete()
    capabilities = n13.build_npl_recipe_capabilities(world, state)
    assert ("environment", "location_state_change") in {
        (x.family, x.operation) for x in capabilities.values()
    }
    assert ("social", "relationship_change") in {
        (x.family, x.operation) for x in capabilities.values()
    }
    assert ("scheduling", "schedule") in {
        (x.family, x.operation) for x in capabilities.values()
    }
    return world, state, capabilities


def executable_context():
    """N13's three live primitive owners plus accepted synthetic source evidence."""
    from app.services.npl_composition_executor import DirectorContext
    from test_npl2_n04_environment_task import (
        accepted_actor_event, initial_stage,
    )
    from test_npl2_n03_social_information import interaction

    world, previous, _ = complete()
    state = initial_stage(world, previous)
    state.events.extend((
        interaction(state, "social-source"),
        accepted_actor_event(state, "closure-source"),
        accepted_actor_event(state, "start-source"),
    ))
    capabilities = n13.build_npl_recipe_capabilities(world, state)
    required = {
        ("environment", "location_state_change"),
        ("social", "relationship_change"),
        ("scheduling", "schedule"),
    }
    assert required <= {
        (value.family, value.operation) for value in capabilities.values()
    }
    director = DirectorContext(
        previous, (), frozenset(), None, (), style="balanced",
    )
    return world, state, capabilities, director


def recipe_payload(world, state, capabilities, *, edges=None, scope=None):
    scope = scope or ("ephemeral", str(world.id))
    dependencies = n13.build_npl_recipe_dependencies(
        world, actor_key=n13._protagonist_key(world),
        scope=scope, capabilities=capabilities,
    )
    selected = []
    for primitive in (
        ("environment", "location_state_change"),
        ("social", "relationship_change"),
        ("scheduling", "schedule"),
    ):
        selected.append(next(
            value for value in capabilities.values()
            if (value.family, value.operation) == primitive
        ))
    nodes = [
        {"node_id": "environment", "capability_id": selected[0].capability_id},
        {"node_id": "social", "capability_id": selected[1].capability_id},
        {"node_id": "schedule", "capability_id": selected[2].capability_id},
    ]
    return {
        "version": n13.RECIPE_VERSION,
        "recipe_id": "market-preparation",
        "dependency_commitment": dependencies.commitment(),
        "nodes": nodes,
        "edges": edges if edges is not None else [
            ["environment", "social"], ["social", "schedule"],
        ],
    }


def test_live_catalog_uses_exact_n01_to_n05_n06_bindings():
    world, state, capabilities = context()
    assert len(capabilities) >= 3
    for capability_id, capability in capabilities.items():
        assert capability_id.startswith("nplc-")
        assert capability.binding.source_key
        assert capability.binding.source_digest
        assert capability.binding.scope_keys
        assert n13.CAPABILITIES[(capability.family, capability.operation)].enabled
    before = state.model_dump_json()
    assert n13.build_npl_recipe_capabilities(world, state) == capabilities
    assert state.model_dump_json() == before


def test_catalog_binds_npc_owned_system_capabilities_for_player_request():
    world, state, _ = complete()
    assert n13._protagonist_key(world) == "character:hero"

    capabilities = n13.build_npl_recipe_capabilities(world, state)
    expected = {
        ("environment", "location_state_change"),
        ("social", "relationship_change"),
        ("scheduling", "schedule"),
    }
    by_operation = {(value.family, value.operation): value
                    for value in capabilities.values()}
    assert expected <= set(by_operation)
    for operation in expected:
        binding = by_operation[operation].binding
        assert binding.authority == "reviewed_system"
        assert "character:mira" in binding.scope_keys


def test_catalog_still_rejects_non_protagonist_recipe_requester():
    world, state, _ = complete()
    with pytest.raises(ValueError, match="reviewed protagonist"):
        n13.build_npl_recipe_capabilities(
            world, state, actor_key="character:mira",
        )


def test_fake_jev_admits_novel_three_primitive_graph_and_rebinds_current_snapshot():
    world, state, capabilities = context()
    payload = recipe_payload(world, state, capabilities)
    port = FakeJevPort(payload)
    cache, telemetry = n13.NplRecipeCache(), n13.RecipeTelemetry()
    before = state.model_dump_json()

    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, "设计市场开办流程", port,
        scope=("ephemeral", str(world.id)), cache=cache, telemetry=telemetry,
    ))

    assert result.ok
    assert result.binding.admitted.topological_order == ("environment", "social", "schedule")
    assert len({(x.family, x.operation) for _, x in result.binding.admitted.bindings}) == 3
    assert result.provider_called and port.calls and len(port.calls) == 1
    assert port.calls[0].questions[n13.QUESTION_KEY]["type"] == "recipe"
    assert state.model_dump_json() == before
    assert telemetry.counts()["admitted"] == 1
    assert telemetry.counts()["provider_calls"] == 1
    assert n13.revalidate_npl_recipe(world, state, result.binding) == result.binding


def test_verified_recipe_is_reused_locally_without_second_jev_call():
    from app.services import npl_composition_executor as n08

    world, state, capabilities, director = executable_context()
    port = FakeJevPort(recipe_payload(world, state, capabilities))
    cache, telemetry = n13.NplRecipeCache(), n13.RecipeTelemetry()
    intent = "安排市场准备步骤"
    first = asyncio.run(n13.request_dynamic_recipe(
        world, state, intent, port,
        scope=("ephemeral", str(world.id)), cache=cache, telemetry=telemetry,
    ))
    assert first.ok and len(port.calls) == 1
    assert len(cache) == 0  # N06 admission alone is not execution verification

    execution = n08.execute_dynamic_recipe(
        world, state, first.binding, "hero", director=director,
    )
    assert execution.status == "accepted", execution
    assert len(execution.receipt_ids) == 3
    n13.remember_verified_recipe(intent, first.binding, cache)
    assert len(cache) == 1

    # A later turn reuses only the structure; N06 rebinds it to this snapshot.
    next_state = execution.state.model_copy(deep=True)
    next_state.turn_index += 1
    second = asyncio.run(n13.request_dynamic_recipe(
        world, next_state, intent, port,
        scope=("ephemeral", str(world.id)), cache=cache, telemetry=telemetry,
    ))
    assert second.ok and second.used_cache and not second.provider_called
    assert len(port.calls) == 1
    assert second.binding.snapshot_digest != first.binding.snapshot_digest
    assert n13.revalidate_npl_recipe(world, next_state, second.binding) == second.binding
    assert telemetry.counts()["cache_hits"] == 1
    assert telemetry.counts()["provider_calls"] == 1


def test_dynamic_recipe_compiles_as_transient_n06_program():
    world, state, capabilities = context()
    port = FakeJevPort(recipe_payload(world, state, capabilities))
    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, "编译三原语配方", port,
        scope=("ephemeral", str(world.id)), cache=n13.NplRecipeCache(),
        telemetry=n13.RecipeTelemetry(),
    ))
    assert result.ok
    binding = n13.compile_dynamic_program(world, state, result.binding)
    assert binding.dynamic
    assert binding.compiled.program_id.startswith("n13-")
    assert len(binding.compiled.dependencies) == 3
    assert {row.family for row in binding.compiled.dependencies} == {
        "environment", "social", "scheduling",
    }


def test_dynamic_recipe_executes_three_real_npl_owners_atomically():
    from app.services import npl_composition_executor as n08
    from app.services.director_policy import director_cooldown_active

    world, state, capabilities, director = executable_context()
    port = FakeJevPort(recipe_payload(world, state, capabilities))
    cache, telemetry = n13.NplRecipeCache(), n13.RecipeTelemetry()
    outcome = asyncio.run(n13.request_dynamic_recipe(
        world, state, "执行市场准备组合", port,
        scope=("ephemeral", str(world.id)), cache=cache, telemetry=telemetry,
    ))
    assert outcome.ok and outcome.provider_called
    result = n08.execute_dynamic_recipe(
        world, state, outcome.binding, "hero", director=director,
    )
    assert result.status == "accepted", result
    assert len(result.receipt_ids) == 3
    assert len(set(result.receipt_ids)) == 3
    assert result.state != state
    assert director_cooldown_active(result.state)
    assert result.state.director_last_intervention_turn == state.turn_index
    assert len(result.director_steps) == 1
    assert {event.id for event in result.director_steps[0].events} == set(result.receipt_ids)
    n13.remember_verified_recipe("执行市场准备组合", outcome.binding, cache)
    assert len(cache) == 1


def test_recipe_catalog_never_exposes_player_or_dedicated_authority():
    world, state, capabilities = context()
    assert all(value.binding.authority == "reviewed_system"
               for value in capabilities.values())
    assert all(value.family != "resource" for value in capabilities.values())
    assert all((value.family, value.operation) != (
        "opportunity_task", "opportunity_open",
    ) for value in capabilities.values())
    scope = ("ephemeral", str(world.id))
    payload = recipe_payload(world, state, capabilities, scope=scope)
    payload["nodes"][0]["capability_id"] = "nplc-" + "f" * 32
    dependencies = n13.build_npl_recipe_dependencies(
        world, actor_key=n13._protagonist_key(world),
        scope=scope, capabilities=capabilities,
    )
    with pytest.raises(ValueError, match="unknown or unregistered capability"):
        n13._admit(
            payload, capabilities=capabilities, dependencies=dependencies,
        )


def test_dynamic_recipe_late_owner_failure_leaves_no_partial_effects(monkeypatch):
    from app.services import npl_composition_executor as n08

    world, state, capabilities, director = executable_context()
    payload = recipe_payload(world, state, capabilities)
    port = FakeJevPort(payload)
    outcome = asyncio.run(n13.request_dynamic_recipe(
        world, state, "原子失败回滚", port,
        scope=("ephemeral", str(world.id)), cache=n13.NplRecipeCache(),
        telemetry=n13.RecipeTelemetry(),
    ))
    assert outcome.ok
    before = state.model_dump_json()
    monkeypatch.setattr(n05, "proposals_for", lambda *_args, **_kwargs: ())
    result = n08.execute_dynamic_recipe(
        world, state, outcome.binding, "hero", director=director,
    )
    assert result.status == "blocked"
    assert result.state == state
    assert result.state.model_dump_json() == before


def test_f4_dynamic_recipe_is_shared_by_saved_and_ephemeral_turn_paths(monkeypatch):
    from app.domain.runtime import SessionRuntimeMetadata
    from app.services import director_policy, npl_social_information as n03
    from test_npl2_n03_social_information import interaction
    from test_npl2_n04_environment_task import accepted_actor_event

    world, state, _, _ = executable_context()
    # The N03-N05 owners intentionally require source evidence accepted in
    # the exact execution turn. The helper's original events seed the standalone
    # N08 tests; F4 advances one turn, so bind this integration fixture to fresh
    # synthetic occurrences produced by its mocked social adapter.
    source_ids = {
        n03.CONFIG: f"turn-{state.turn_index + 1}-social-source",
        n04.CONFIG: f"turn-{state.turn_index + 1}-environment-source",
        n05.CONFIG: f"turn-{state.turn_index + 1}-schedule-source",
    }
    updated_definitions = {key: 0 for key in source_ids}
    for entity in world.world_bible.entities:
        for config_key, source_id in source_ids.items():
            component = entity.components.get(config_key)
            if component is not None:
                component.data["source_event_id"] = source_id
                updated_definitions[config_key] += 1
    assert updated_definitions == {key: 1 for key in source_ids}

    # The fixture's reviewed parent program embeds the child fingerprint.
    # Updating the reviewed N05 source contract legitimately changes that
    # fingerprint. Recompile the child with the production compiler first,
    # then refresh the parent's exact nested pin and normalize the full graph.
    # Do not weaken or bypass N06's stale-nested guard.
    child_only_world = world.model_copy(deep=True)
    child_only_world.world_bible.entities = [
        entity for entity in child_only_world.world_bible.entities
        if not (entity.ref.kind == n06.KIND and entity.ref.id == "parent")
    ]
    child_programs = n06.compile_world_programs(child_only_world)
    child = next(program for program in child_programs if program.program_id == "child")
    parent_definition = next(
        entity for entity in world.world_bible.entities
        if entity.ref.kind == n06.KIND and entity.ref.id == "parent"
    )
    nested_nodes = [
        node for node in parent_definition.components[n06.CONFIG].data["nodes"]
        if node.get("kind") == "nested" and node.get("program_id") == "child"
    ]
    assert len(nested_nodes) == 1
    nested_nodes[0]["dependency_digest"] = child.fingerprint
    normalized = n06.normalize_reviewed_definitions(world)
    parent = next(program for program in normalized if program.program_id == "parent")
    assert parent.nested_dependencies == (("child", child.fingerprint),)

    monkeypatch.setattr(n06, "activation_plans", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(f4, "match_opportunity_rule", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(f4, "detect_story_patterns", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(f4, "ranked_opportunity_candidates", lambda *_args, **_kwargs: ())
    monkeypatch.setattr(director_policy, "director_policy_context", lambda *_args, **_kwargs: {
        "strategy": "advance_existing_story", "category": "story",
        "evidence_family": "accepted_event",
    })

    async def direct_story(_request, *, runtime_metadata=None):
        turn = StoryTurn(
            chapter="市场准备", narration="市场准备工作继续推进。",
            speaker_name=world.protagonist_name, speaker_role=world.protagonist_role,
            dialogue="我会继续观察。", choices=[],
        )
        return turn, StateDelta(time_advance_minutes=0), "fake-story", CacheMetrics()

    async def run_social(_world, _previous, candidate, _turn_index,
                         *, runtime_metadata=None, dispatcher=None, **_kwargs):
        candidate.events.extend((
            interaction(candidate, source_ids[n03.CONFIG]),
            accepted_actor_event(candidate, source_ids[n04.CONFIG]),
            accepted_actor_event(candidate, source_ids[n05.CONFIG]),
        ))
        return candidate, []

    async def saved_route(_request, *, runtime_metadata):
        return ActionRoute(mode="deepseek", reason="no_unambiguous_local_rule", disposition="display")

    async def run_once(saved):
        scope = ("saved", "n13-api-parity") if saved else ("ephemeral", "ephemeral")
        capabilities = n13.build_npl_recipe_capabilities(world, state)
        port = FakeJevPort(recipe_payload(world, state, capabilities, scope=scope))
        monkeypatch.setattr(n13, "RECIPE_CACHE", n13.NplRecipeCache())
        monkeypatch.setattr(n13, "RECIPE_TELEMETRY", n13.RecipeTelemetry())
        request = GameTurnRequest(
            world=world, world_state=state.model_copy(deep=True),
            player_action="观察市场准备情况",
        )
        kwargs = {
            "direct_story": direct_story,
            "run_social": run_social,
            "director_port": port,
            "replay_scope": scope,
        }
        if saved:
            kwargs["route_player"] = saved_route
            kwargs["runtime_metadata"] = SessionRuntimeMetadata()
        candidate = await f4.coordinate_turn(request, **kwargs)
        assert len(port.calls) == 1
        assert candidate.world_state.model_usage[-1].task_type == "recipe_planning"
        assert candidate.world_state.model_usage_total_calls >= 1
        return candidate

    ephemeral = asyncio.run(run_once(False))
    saved = asyncio.run(run_once(True))
    assert ephemeral.world_state.model_dump(mode="json") == saved.world_state.model_dump(mode="json")
    assert ephemeral.world_state.director_last_intervention_turn == state.turn_index + 1
    assert saved.runtime_metadata.total_calls == saved.world_state.model_usage_total_calls


def test_stale_snapshot_binding_is_refused():
    world, state, capabilities = context()
    port = FakeJevPort(recipe_payload(world, state, capabilities))
    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, "设计一套市场流程", port,
        scope=("ephemeral", str(world.id)), cache=n13.NplRecipeCache(),
        telemetry=n13.RecipeTelemetry(),
    ))
    assert result.ok
    changed = state.model_copy(deep=True)
    changed.turn_index += 1
    with pytest.raises(ValueError, match="stale recipe snapshot"):
        n13.revalidate_npl_recipe(world, changed, result.binding)


def test_changed_reviewed_capability_invalidates_cache_and_stale_jev_reply_is_refused():
    from app.services import npl_composition_executor as n08

    world, state, capabilities, director = executable_context()
    old_payload = recipe_payload(world, state, capabilities)
    port = FakeJevPort(old_payload)
    cache, telemetry = n13.NplRecipeCache(), n13.RecipeTelemetry()
    intent = "制定市场开办流程"
    first = asyncio.run(n13.request_dynamic_recipe(
        world, state, intent, port,
        scope=("ephemeral", str(world.id)), cache=cache, telemetry=telemetry,
    ))
    assert first.ok and len(cache) == 0

    execution = n08.execute_dynamic_recipe(
        world, state, first.binding, "hero", director=director,
    )
    assert execution.status == "accepted", execution
    assert len(execution.receipt_ids) == 3
    n13.remember_verified_recipe(intent, first.binding, cache)
    assert len(cache) == 1

    definition = next(e for e in world.world_bible.entities
                      if e.ref.kind == n04.KIND and e.ref.id == "closure")
    definition.components[n04.CONFIG].data["duration_minutes"] += 1
    stale = asyncio.run(n13.request_dynamic_recipe(
        world, execution.state, intent, port,
        scope=("ephemeral", str(world.id)), cache=cache, telemetry=telemetry,
    ))
    assert not stale.ok and stale.status == "refused"
    assert "stale recipe dependency commitment" in stale.reason
    assert len(port.calls) == 2
    assert len(cache) == 0


@pytest.mark.parametrize("fault", [
    "unknown_capability", "cycle", "extra_key", "two_primitive_types",
    "unsupported_version", "duplicate_edge", "disconnected", "too_many_nodes",
])
def test_invalid_fake_jev_graph_is_refused_without_cache(fault):
    world, state, capabilities = context()
    payload = recipe_payload(world, state, capabilities)
    if fault == "unknown_capability":
        payload["nodes"][0]["capability_id"] = "nplc-" + "0" * 32
    elif fault == "unsupported_version":
        payload["version"] = n13.RECIPE_VERSION + 1
    elif fault == "duplicate_edge":
        payload["edges"].append(list(payload["edges"][0]))
    elif fault == "disconnected":
        payload["edges"] = [["environment", "social"], ["schedule", "schedule"]]
    elif fault == "too_many_nodes":
        payload["nodes"] = [
            {"node_id": f"node-{index}", "capability_id": payload["nodes"][index % 3]["capability_id"]}
            for index in range(n13.MAX_RECIPE_NODES + 1)
        ]
    elif fault == "cycle":
        payload["edges"] = [["environment", "social"],
                            ["social", "schedule"], ["schedule", "social"]]
    elif fault == "extra_key":
        payload["nodes"][0]["write_set"] = ["character:hero.gold"]
    elif fault == "two_primitive_types":
        from test_npl2_n04_environment_task import contract as add_environment
        add_environment(world, "closure-second", "location_state_change",
                        "closure-second-source", location_id="port", duration_minutes=15)
        capabilities = n13.build_npl_recipe_capabilities(world, state)
        payload = recipe_payload(world, state, capabilities)
        first_environment = payload["nodes"][0]["capability_id"]
        second_environment = next(
            value.capability_id for value in capabilities.values()
            if (value.family, value.operation) == ("environment", "location_state_change")
            and value.capability_id != first_environment
        )
        payload["nodes"][2]["capability_id"] = second_environment
    port = FakeJevPort(payload)
    cache, telemetry = n13.NplRecipeCache(), n13.RecipeTelemetry()
    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, "创建无效流程测试", port,
        scope=("ephemeral", str(world.id)), cache=cache, telemetry=telemetry,
    ))
    assert not result.ok and result.status == "refused"
    assert result.provider_called and len(port.calls) == 1
    assert len(cache) == 0
    assert telemetry.counts()["refused"] == 1


def test_budget_denial_does_not_call_provider(monkeypatch):
    world, state, capabilities = context()
    port = FakeJevPort(recipe_payload(world, state, capabilities))
    monkeypatch.setattr(n13, "check_runtime_budget", lambda *a, **k:
                        BudgetDecision(False, 0.001, 0.0, "synthetic budget denial"))
    telemetry = n13.RecipeTelemetry()
    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, "设计预算受限流程", port,
        scope=("ephemeral", str(world.id)), cache=n13.NplRecipeCache(),
        telemetry=telemetry,
    ))
    assert not result.ok and result.status == "budget_denied"
    assert port.calls == []
    assert telemetry.counts()["budget_denied"] == 1
    assert telemetry.counts()["provider_calls"] == 0


def test_unconfigured_provider_falls_back_without_fabricating_recipe():
    world, state, _ = context()
    port = FakeJevPort({})
    port.configured = False
    telemetry = n13.RecipeTelemetry()
    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, "设计本地无模型流程", port,
        scope=("ephemeral", str(world.id)), cache=n13.NplRecipeCache(),
        telemetry=telemetry,
    ))
    assert not result.ok and result.status == "no_provider"
    assert port.calls == []
    assert telemetry.counts()["no_provider"] == 1


def test_recipe_usage_is_recorded_in_existing_runtime_ledger():
    world, state, capabilities = context()
    scope = ("saved", "synthetic-session")
    port = FakeJevPort(recipe_payload(world, state, capabilities, scope=scope))
    runtime = SessionRuntimeMetadata()
    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, "设计并记录流程调用", port,
        scope=scope, runtime_metadata=runtime,
        cache=n13.NplRecipeCache(), telemetry=n13.RecipeTelemetry(),
    ))
    assert result.ok
    assert runtime.total_calls == 1
    assert runtime.usage_ledger[-1].task_type == "recipe_planning"
    assert runtime.usage_ledger[-1].provider == "jev"
