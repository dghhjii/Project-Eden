"""NPL2-N13 dynamic recipe: real F4-shaped Fake JEV, live N01-N05 binding."""
import asyncio
from copy import deepcopy

import pytest

from app.domain.runtime import SessionRuntimeMetadata
from app.services.budget_manager import BudgetDecision
from app.services.jev_port import JevResult, prepare_jev_batch
from app.services import npl_dynamic_recipe as n13
from app.services import npl_environment_task as n04
from test_npl2_n06_typed_dsl import complete

ACTOR = "character:mira"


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
    capabilities = n13.build_npl_recipe_capabilities(world, state, actor_key=ACTOR)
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


def recipe_payload(world, state, capabilities, *, edges=None):
    dependencies = n13.build_npl_recipe_dependencies(
        world, actor_key=ACTOR, scope=("ephemeral", str(world.id)), capabilities=capabilities,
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
    assert n13.build_npl_recipe_capabilities(world, state, actor_key=ACTOR) == capabilities
    assert state.model_dump_json() == before


def test_fake_jev_admits_novel_three_primitive_graph_and_rebinds_current_snapshot():
    world, state, capabilities = context()
    payload = recipe_payload(world, state, capabilities)
    port = FakeJevPort(payload)
    cache, telemetry = n13.NplRecipeCache(), n13.RecipeTelemetry()
    before = state.model_dump_json()

    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, "设计市场开办流程", port,
        actor_key=ACTOR, scope=("ephemeral", str(world.id)), cache=cache, telemetry=telemetry,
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
    world, state, capabilities = context()
    port = FakeJevPort(recipe_payload(world, state, capabilities))
    cache, telemetry = n13.NplRecipeCache(), n13.RecipeTelemetry()
    first = asyncio.run(n13.request_dynamic_recipe(
        world, state, "安排市场准备步骤", port,
        actor_key=ACTOR, scope=("ephemeral", str(world.id)), cache=cache, telemetry=telemetry,
    ))
    assert first.ok and port.calls == 1

    next_state = state.model_copy(deep=True)
    next_state.turn_index += 1
    second = asyncio.run(n13.request_dynamic_recipe(
        world, next_state, "安排市场准备步骤", port,
        actor_key=ACTOR, scope=("ephemeral", str(world.id)), cache=cache, telemetry=telemetry,
    ))
    assert second.ok and second.used_cache and not second.provider_called
    assert port.calls == 1
    assert second.binding.snapshot_digest != first.binding.snapshot_digest
    assert n13.revalidate_npl_recipe(world, next_state, second.binding) == second.binding
    assert telemetry.counts()["cache_hits"] == 1
    assert telemetry.counts()["provider_calls"] == 1


def test_stale_snapshot_binding_is_refused():
    world, state, capabilities = context()
    port = FakeJevPort(recipe_payload(world, state, capabilities))
    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, "设计一套市场流程", port,
        actor_key=ACTOR, scope=("ephemeral", str(world.id)), cache=n13.NplRecipeCache(),
        telemetry=n13.RecipeTelemetry(),
    ))
    assert result.ok
    changed = state.model_copy(deep=True)
    changed.turn_index += 1
    with pytest.raises(ValueError, match="stale recipe snapshot"):
        n13.revalidate_npl_recipe(world, changed, result.binding)


def test_changed_reviewed_capability_invalidates_cache_and_stale_jev_reply_is_refused():
    world, state, capabilities = context()
    old_payload = recipe_payload(world, state, capabilities)
    port = FakeJevPort(old_payload)
    cache, telemetry = n13.NplRecipeCache(), n13.RecipeTelemetry()
    first = asyncio.run(n13.request_dynamic_recipe(
        world, state, "制定市场开办流程", port,
        actor_key=ACTOR, scope=("ephemeral", str(world.id)), cache=cache, telemetry=telemetry,
    ))
    assert first.ok and len(cache) == 1

    definition = next(e for e in world.world_bible.entities
                      if e.ref.kind == n04.KIND and e.ref.id == "closure")
    definition.components[n04.CONFIG].data["duration_minutes"] += 1
    before_state = state.model_dump_json()
    stale = asyncio.run(n13.request_dynamic_recipe(
        world, state, "制定市场开办流程", port,
        actor_key=ACTOR, scope=("ephemeral", str(world.id)), cache=cache, telemetry=telemetry,
    ))
    assert not stale.ok and stale.status == "refused"
    assert "stale recipe dependency commitment" in stale.reason
    assert len(port.calls) == 2
    assert len(cache) == 0
    assert state.model_dump_json() == before_state


@pytest.mark.parametrize("fault", [
    "unknown_capability", "cycle", "extra_key", "two_primitive_types",
    "duplicate_capability", "disconnected", "too_few_nodes",
])
def test_invalid_fake_jev_graph_is_refused_without_cache(fault):
    world, state, capabilities = context()
    payload = recipe_payload(world, state, capabilities)
    if fault == "unknown_capability":
        payload["nodes"][0]["capability_id"] = "nplc-" + "0" * 32
    elif fault == "cycle":
        payload["edges"] = [["environment", "social"],
                            ["social", "schedule"], ["schedule", "social"]]
    elif fault == "extra_key":
        payload["nodes"][0]["write_set"] = ["character:hero.gold"]
    elif fault == "two_primitive_types":
        from test_npl2_n04_environment_task import contract as add_environment
        add_environment(world, "closure-second", "location_state_change",
                        "closure-second-source", location_id="port", duration_minutes=15)
        capabilities = n13.build_npl_recipe_capabilities(world, state, actor_key=ACTOR)
        payload = recipe_payload(world, state, capabilities)
        first_environment = payload["nodes"][0]["capability_id"]
        second_environment = next(
            value.capability_id for value in capabilities.values()
            if (value.family, value.operation) == ("environment", "location_state_change")
            and value.capability_id != first_environment
        )
        payload["nodes"][2]["capability_id"] = second_environment
    elif fault == "duplicate_capability":
        payload["nodes"].append({
            "node_id": "repeat", "capability_id": payload["nodes"][0]["capability_id"],
        })
        payload["edges"].append(["schedule", "repeat"])
    elif fault == "disconnected":
        from test_npl2_n04_environment_task import contract as add_environment
        add_environment(world, "closure-isolated", "location_state_change",
                        "closure-isolated-source", location_id="port", duration_minutes=15)
        capabilities = n13.build_npl_recipe_capabilities(world, state, actor_key=ACTOR)
        payload = recipe_payload(world, state, capabilities)
        first_environment = payload["nodes"][0]["capability_id"]
        isolated_environment = next(
            value.capability_id for value in capabilities.values()
            if (value.family, value.operation) == ("environment", "location_state_change")
            and value.capability_id != first_environment
        )
        payload["nodes"].append({
            "node_id": "isolated", "capability_id": isolated_environment,
        })
    elif fault == "too_few_nodes":
        payload["nodes"] = payload["nodes"][:2]
        payload["edges"] = payload["edges"][:1]
    port = FakeJevPort(payload)
    cache, telemetry = n13.NplRecipeCache(), n13.RecipeTelemetry()
    before_state = state.model_dump_json()
    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, "创建无效流程测试", port,
        actor_key=ACTOR, scope=("ephemeral", str(world.id)), cache=cache, telemetry=telemetry,
    ))
    assert not result.ok and result.status == "refused"
    assert result.provider_called and len(port.calls) == 1
    assert len(cache) == 0
    assert telemetry.counts()["refused"] == 1
    assert state.model_dump_json() == before_state


def test_budget_denial_does_not_call_provider(monkeypatch):
    world, state, capabilities = context()
    port = FakeJevPort(recipe_payload(world, state, capabilities))
    monkeypatch.setattr(n13, "check_runtime_budget", lambda *a, **k:
                        BudgetDecision(False, 0.001, 0.0, "synthetic budget denial"))
    telemetry = n13.RecipeTelemetry()
    before_state = state.model_dump_json()
    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, "设计预算受限流程", port,
        actor_key=ACTOR, scope=("ephemeral", str(world.id)), cache=n13.NplRecipeCache(),
        telemetry=telemetry,
    ))
    assert not result.ok and result.status == "budget_denied"
    assert port.calls == []
    assert telemetry.counts()["budget_denied"] == 1
    assert telemetry.counts()["provider_calls"] == 0
    assert state.model_dump_json() == before_state


def test_unconfigured_provider_falls_back_without_fabricating_recipe():
    world, state, _ = context()
    port = FakeJevPort({})
    port.configured = False
    telemetry = n13.RecipeTelemetry()
    before_state = state.model_dump_json()
    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, "设计本地无模型流程", port,
        actor_key=ACTOR, scope=("ephemeral", str(world.id)), cache=n13.NplRecipeCache(),
        telemetry=telemetry,
    ))
    assert not result.ok and result.status == "no_provider"
    assert port.calls == []
    assert telemetry.counts()["no_provider"] == 1
    assert state.model_dump_json() == before_state


def test_provider_error_is_recorded_without_fabricating_a_recipe():
    world, state, _ = context()

    class BrokenJevPort:
        configured = True
        model = "fake-npl13-error"

        async def evaluate(self, state_payload, questions):
            raise RuntimeError("synthetic provider failure")

    runtime = SessionRuntimeMetadata()
    telemetry = n13.RecipeTelemetry()
    before_state = state.model_dump_json()
    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, "合成 provider 错误路径", BrokenJevPort(),
        actor_key=ACTOR, scope=("saved", "synthetic-session"),
        runtime_metadata=runtime, cache=n13.NplRecipeCache(), telemetry=telemetry,
    ))
    assert not result.ok and result.status == "provider_error"
    assert result.provider_called and result.binding is None
    assert runtime.total_calls == 1
    assert runtime.usage_ledger[-1].task_type == "recipe_planning"
    assert telemetry.counts()["provider_errors"] == 1
    assert state.model_dump_json() == before_state


def test_recipe_usage_is_recorded_in_existing_runtime_ledger():
    world, state, capabilities = context()
    port = FakeJevPort(recipe_payload(world, state, capabilities))
    runtime = SessionRuntimeMetadata()
    result = asyncio.run(n13.request_dynamic_recipe(
        world, state, "设计并记录流程调用", port,
        actor_key=ACTOR, scope=("saved", "synthetic-session"), runtime_metadata=runtime,
        cache=n13.NplRecipeCache(), telemetry=n13.RecipeTelemetry(),
    ))
    assert result.ok
    assert runtime.total_calls == 1
    assert runtime.usage_ledger[-1].task_type == "recipe_planning"
    assert runtime.usage_ledger[-1].provider == "jev"

    second = asyncio.run(n13.request_dynamic_recipe(
        world, state, "设计另一条合成流程", port,
        actor_key=ACTOR, scope=("saved", "synthetic-session"),
        runtime_metadata=runtime, cache=n13.NplRecipeCache(),
        telemetry=n13.RecipeTelemetry(),
    ))
    assert second.ok and runtime.total_calls == 2
    assert len({entry.id for entry in runtime.usage_ledger}) == 2
    from app.domain.runtime import load_persisted_runtime_metadata
    restored = load_persisted_runtime_metadata(runtime.model_dump_json())
    assert [entry.task_type for entry in restored.usage_ledger] == [
        "recipe_planning", "recipe_planning",
    ]
