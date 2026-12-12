"""NPL2 N13: bounded JEV-proposed recipes over live N01-N05 capabilities.

The model selects topology and opaque capability IDs only. Every ID is rebound
through the N06 compiler's exact authority binder; this module creates no
execution token, review receipt, world effect, or persistent permission.
"""
from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field
from hashlib import sha256
import json
import re
from typing import Any

from app.domain import narrative_dsl as dsl
from app.domain.entities import EntityRef
from app.domain.runtime import SessionRuntimeMetadata
from app.schemas import WorldDefinition, WorldState
from app.services.budget_manager import check_runtime_budget
from app.services.jev_port import JevDecisionPort, prepare_jev_batch
from app.services.usage_tracking import append_runtime_usage
from app.compat.legacy_entities import build_legacy_entity_catalog
from app.services import (
    external_resource_grant as grant,
    npl_constraints_scheduling as schedule,
    npl_entity_capabilities as item,
    npl_environment_task as environment,
    npl_social_information as social,
    npl_resource_capabilities as resource,
    opportunity_rules as opportunity,
)
from app.services.npl_capability_registry import CAPABILITIES, require_enabled
from app.services import npl_dsl_compiler as compiler

RECIPE_VERSION = 1
QUESTION_KEY = "npl_dynamic_recipe"
MAX_RECIPE_NODES = 12
MAX_RECIPE_EDGES = 24
MAX_CATALOG_CAPABILITIES = 64
MAX_RECIPE_INTENT = 240
MAX_TELEMETRY_ENTRIES = 256
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")


def _digest(value: Any) -> str:
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False,
                             default=str).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class NplRecipeCapability:
    capability_id: str
    family: str
    operation: str
    version: int
    label: str
    reference: dsl.CapabilityRef
    binding: compiler.BoundReference

    def prompt_record(self) -> dict[str, Any]:
        return {
            "capability_id": self.capability_id,
            "family": self.family,
            "operation": self.operation,
            "version": self.version,
            "label": self.label[:100],
        }


@dataclass(frozen=True)
class NplRecipeDependencies:
    schema_digest: str
    formula_digest: str
    world_digest: str
    permission_digest: str

    def commitment(self) -> str:
        return _digest({
            "schema": self.schema_digest,
            "formula": self.formula_digest,
            "world": self.world_digest,
            "permission": self.permission_digest,
        })


@dataclass(frozen=True)
class AdmittedNplRecipe:
    payload_json: str
    structure_digest: str
    topological_order: tuple[str, ...]
    bindings: tuple[tuple[str, NplRecipeCapability], ...]

    def payload(self) -> dict[str, Any]:
        return json.loads(self.payload_json)


@dataclass(frozen=True)
class NplRecipeBinding:
    admitted: AdmittedNplRecipe
    dependencies: NplRecipeDependencies
    snapshot_digest: str
    actor_key: str
    scope: tuple[str, str]


@dataclass(frozen=True)
class NplRecipeOutcome:
    status: str
    reason: str
    binding: NplRecipeBinding | None = None
    used_cache: bool = False
    provider_called: bool = False

    @property
    def ok(self) -> bool:
        return self.status == "admitted" and self.binding is not None


@dataclass(frozen=True)
class RecipeAttempt:
    outcome: str
    used_cache: bool
    provider_called: bool
    structure_digest: str | None


@dataclass
class RecipeTelemetry:
    entries: list[RecipeAttempt] = field(default_factory=list)

    def record(self, attempt: RecipeAttempt) -> None:
        if type(attempt) is not RecipeAttempt:
            raise ValueError("typed NPL recipe telemetry required")
        if len(self.entries) >= MAX_TELEMETRY_ENTRIES:
            self.entries.pop(0)
        self.entries.append(attempt)

    def counts(self) -> dict[str, int]:
        return {
            "total": len(self.entries),
            "admitted": sum(x.outcome == "admitted" for x in self.entries),
            "refused": sum(x.outcome == "refused" for x in self.entries),
            "no_provider": sum(x.outcome == "no_provider" for x in self.entries),
            "budget_denied": sum(x.outcome == "budget_denied" for x in self.entries),
            "provider_error": sum(x.outcome == "provider_error" for x in self.entries),
            "cache_hits": sum(x.used_cache for x in self.entries),
            "provider_calls": sum(x.provider_called for x in self.entries),
        }


@dataclass(frozen=True)
class _CachedRecipe:
    payload_json: str
    structure_digest: str
    dependencies: NplRecipeDependencies


class NplRecipeCache:
    """Bounded structure-only cache. It never stores bindings or authorization."""

    def __init__(self, limit: int = 32):
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("invalid NPL recipe cache limit")
        self._limit = limit
        self._entries: OrderedDict[str, _CachedRecipe] = OrderedDict()

    def get(self, intent_key: str, live: NplRecipeDependencies) -> _CachedRecipe | None:
        if type(intent_key) is not str or type(live) is not NplRecipeDependencies:
            raise ValueError("typed NPL recipe cache lookup required")
        cached = self._entries.get(intent_key)
        if cached is None:
            return None
        if cached.dependencies != live:
            self._entries.pop(intent_key, None)
            return None
        self._entries.move_to_end(intent_key)
        return cached

    def put(self, intent_key: str, admitted: AdmittedNplRecipe,
            dependencies: NplRecipeDependencies) -> None:
        if (type(intent_key) is not str or type(admitted) is not AdmittedNplRecipe
                or type(dependencies) is not NplRecipeDependencies):
            raise ValueError("typed NPL recipe cache entry required")
        if intent_key not in self._entries and len(self._entries) >= self._limit:
            self._entries.popitem(last=False)
        self._entries[intent_key] = _CachedRecipe(
            admitted.payload_json, admitted.structure_digest, dependencies,
        )
        self._entries.move_to_end(intent_key)

    def invalidate(self, intent_key: str) -> None:
        self._entries.pop(intent_key, None)

    def __len__(self) -> int:
        return len(self._entries)


def _protagonist_key(world: WorldDefinition) -> str:
    matches = [c for c in world.world_bible.characters
               if c.name == world.protagonist_name]
    if len(matches) != 1 or sum(c.id == matches[0].id for c in world.world_bible.characters) != 1:
        raise ValueError("N13 requires one reviewed protagonist")
    return EntityRef(kind="character", id=matches[0].id).storage_key


def _reference_id(reference: dsl.CapabilityRef) -> str:
    return "nplc-" + _digest(reference.model_dump(mode="json"))[:32]


def build_npl_recipe_capabilities(
    world: WorldDefinition, state: WorldState, *, actor_key: str | None = None,
) -> dict[str, NplRecipeCapability]:
    """Build only currently registered, reviewed, N06-bindable capability refs."""
    if not isinstance(world, WorldDefinition) or not isinstance(state, WorldState):
        raise ValueError("typed NPL recipe world and state required")
    protagonist = _protagonist_key(world)
    requester_key = protagonist if actor_key is None else actor_key
    if requester_key != protagonist:
        raise ValueError("N13 player recipe actor must be the reviewed protagonist")

    # Run each owning module's cross-definition checks before exposing any IDs.
    item.validate_lifecycle_definitions(world)
    social.validate_definitions(world)
    environment.validate_definitions(world)
    schedule.validate_definitions(world)
    grant.validate_debit_definitions(world)
    compiler.compile_world_programs(world)

    entity_catalog = build_legacy_entity_catalog(world)
    all_scope = {row.ref.storage_key for row in entity_catalog.definitions}
    candidates: list[tuple[dsl.CapabilityRef, str]] = []

    for entity in item.definitions(world):
        version = entity.components[item.CONFIG].schema_version
        for operation in item.OPERATIONS:
            candidates.append((dsl.CapabilityRef(
                family="entity", operation=operation, version=version,
                definition=entity.ref,
            ), entity.name))

    # The requester is the protagonist, but reviewed N03-N05 definitions may
    # describe NPC-owned system effects. Their owners are validated by each
    # module and rebound (including actor/scope) by N06; requester identity
    # must not be reused as a filter on the reviewed definition owner.
    for entity in social.definitions(world):
        spec = social.SocialInformationConfig.model_validate(entity.components[social.CONFIG].data)
        candidates.append((dsl.CapabilityRef(
            family=spec.family, operation=spec.operation,
            version=entity.components[social.CONFIG].schema_version,
            definition=entity.ref,
        ), entity.name))

    for entity in environment.definitions(world):
        spec = environment.EnvironmentTaskConfig.model_validate(
            entity.components[environment.CONFIG].data)
        family = ("environment" if spec.operation in environment.OPERATIONS[:3]
                  else "opportunity_task")
        candidates.append((dsl.CapabilityRef(
            family=family, operation=spec.operation,
            version=entity.components[environment.CONFIG].schema_version,
            definition=entity.ref,
        ), entity.name))

    for entity in schedule.definitions(world):
        spec = schedule.Config.model_validate(entity.components[schedule.CONFIG].data)
        family = "constraint" if spec.operation in {"apply", "remove"} else "scheduling"
        candidates.append((dsl.CapabilityRef(
            family=family, operation=spec.operation,
            version=entity.components[schedule.CONFIG].schema_version,
            definition=entity.ref,
        ), entity.name))

    for entity in grant.definitions(world):
        version = entity.components[grant.CONFIG].schema_version
        if grant.pair_only(world, entity.ref.id):
            # Pair-only resource legs are only valid inside N06's exact atomic
            # two-leg group; this N13 flat proposal format cannot express that.
            continue
        operation = "debit" if version in {4, 5} else "grant"
        candidates.append((dsl.CapabilityRef(
            family="resource", operation=operation, version=version,
            definition=entity.ref,
        ), entity.name))

    paired = grant.paired_keys(world)
    for entity in opportunity.definitions(world):
        if entity.ref.id in paired:
            continue
        candidates.append((dsl.CapabilityRef(
            family="opportunity_task", operation="opportunity_open",
            version=entity.components[opportunity.CONFIG].schema_version,
            definition=entity.ref,
        ), entity.name))

    package = __import__(
        "app.services.world_profile", fromlist=["resolve_world_profile"]
    ).resolve_world_profile(world.world_bible).rule_package
    if package is not None:
        targets = [
            *(EntityRef(kind="character", id=c.id) for c in world.world_bible.characters
              if c.id and EntityRef(kind="character", id=c.id).storage_key != requester_key),
            *(EntityRef(kind="faction", id=f.id) for f in world.world_bible.factions if f.id),
        ]
        for rule_id, rule in package.actions.items():
            if not resource.is_registered_transfer(world, package, rule_id, rule):
                continue
            for target in targets:
                candidates.append((dsl.CapabilityRef(
                    family="resource", operation="transfer", version=1,
                    rule_id=rule_id, target=target,
                ), f"{rule.label} → {target.storage_key}"))

    result: dict[str, NplRecipeCapability] = {}
    for index, (reference, label) in enumerate(candidates):
        try:
            require_enabled(reference.family, reference.operation, reference.version)
            bound = compiler.bind_dynamic_capability_reference(
                world, entity_catalog, all_scope, reference, f"n13probe{index}",
            )
            # N13 v1 composes system-owned N02-N05 effects. Resource grants,
            # opportunity openings and player transfers retain their dedicated
            # F8 presentation/consent paths and are not recipe graph nodes.
            if (bound.authority != "reviewed_system"
                    or reference.family == "resource"
                    or (reference.family, reference.operation) == (
                        "opportunity_task", "opportunity_open")):
                continue
            capability_id = _reference_id(reference)
            if capability_id in result:
                raise ValueError("duplicate NPL capability identity")
            result[capability_id] = NplRecipeCapability(
                capability_id, reference.family, reference.operation,
                reference.version, str(label)[:100], reference, bound,
            )
        except (ValueError, TypeError, KeyError, AttributeError):
            # Invalid or currently unsupported authored definitions are absent,
            # never converted into a model-visible capability.
            continue
    if len(result) > MAX_CATALOG_CAPABILITIES:
        raise ValueError("N13 live capability catalog capacity exceeded")
    return dict(sorted(result.items()))


def build_npl_recipe_dependencies(
    world: WorldDefinition, *, actor_key: str, scope: tuple[str, str],
    capabilities: dict[str, NplRecipeCapability],
) -> NplRecipeDependencies:
    if (type(actor_key) is not str or actor_key != _protagonist_key(world)
            or type(scope) is not tuple or len(scope) != 2
            or scope[0] not in {"saved", "ephemeral"}
            or any(type(x) is not str or not x for x in scope)
            or type(capabilities) is not dict
            or any(type(x) is not NplRecipeCapability or key != x.capability_id
                   for key, x in capabilities.items())):
        raise ValueError("live NPL recipe dependency context required")
    from app.services.urc_catalogue import CATALOGUE_VERSION
    schema = _digest({
        "urc_catalogue_version": CATALOGUE_VERSION,
        "recipe_version": RECIPE_VERSION,
        "node_keys": ["node_id", "capability_id"],
        "required_keys": ["version", "recipe_id", "dependency_commitment", "nodes", "edges"],
        "max_nodes": MAX_RECIPE_NODES,
        "max_edges": MAX_RECIPE_EDGES,
        "minimum_distinct_primitives": 3,
        "npl_dsl_max_nodes": dsl.MAX_NODES,
        "npl_dsl_max_depth": dsl.MAX_DEPTH,
    })
    formula = _digest({
        "capability_registry": [
            (family, operation, definition.enabled, definition.versions)
            for (family, operation), definition in sorted(CAPABILITIES.items())
        ],
        "compiler": "npl-dsl-compiler-v2",
        "owners": ["N01", "N02", "N03", "N04", "N05"],
    })
    world_digest = _digest({
        "world_id": world.id,
        "world_bible": world.world_bible.model_dump(mode="json"),
        "capability_bindings": [
            (key, value.binding.source_digest, value.binding.authority,
             value.binding.scope_keys)
            for key, value in sorted(capabilities.items())
        ],
    })
    permission = _digest({
        "actor": actor_key,
        "scope": list(scope),
        "capabilities": [
            (key, value.binding.authority, value.binding.scope_keys,
             value.binding.source_key)
            for key, value in sorted(capabilities.items())
        ],
    })
    return NplRecipeDependencies(schema, formula, world_digest, permission)


def recipe_question_payload(capabilities: dict[str, NplRecipeCapability]) -> dict[str, dict]:
    if (type(capabilities) is not dict
            or any(type(x) is not NplRecipeCapability or key != x.capability_id
                   for key, x in capabilities.items())):
        raise ValueError("typed live NPL recipe catalog required")
    return {
        QUESTION_KEY: {
            "type": "recipe",
            "instructions": (
                "Return a version-1 NPL recipe graph. Use at least three different "
                "family/operation primitive types and only capability_id values listed "
                "in state.recipe_capabilities. Each node has exactly node_id and "
                "capability_id; edges are directed dependencies. Echo the exact "
                "state.dependency_commitment. Do not invent IDs, operations, parameters, "
                "write sets, authority, conditions, outcomes, or state changes. "
                "The graph is a proposal only and must not be executed."
            ),
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["version", "recipe_id", "dependency_commitment", "nodes", "edges"],
                "properties": {
                    "version": {"type": "integer", "const": RECIPE_VERSION},
                    "recipe_id": {"type": "string", "minLength": 1, "maxLength": 48,
                                  "pattern": "^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$"},
                    "dependency_commitment": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
                    "nodes": {
                        "type": "array", "minItems": 3, "maxItems": MAX_RECIPE_NODES,
                        "items": {
                            "type": "object", "additionalProperties": False,
                            "required": ["node_id", "capability_id"],
                            "properties": {
                                "node_id": {"type": "string", "minLength": 1, "maxLength": 48,
                                            "pattern": "^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$"},
                                "capability_id": {"type": "string", "minLength": 1, "maxLength": 64,
                                                  "pattern": "^nplc-[a-f0-9]{32}$"},
                            },
                        },
                    },
                    "edges": {
                        "type": "array", "minItems": 2, "maxItems": MAX_RECIPE_EDGES,
                        "items": {
                            "type": "array", "minItems": 2, "maxItems": 2,
                            "items": {"type": "string", "minLength": 1, "maxLength": 48},
                        },
                    },
                },
            },
        },
    }


def _admit(payload: object, *, capabilities: dict[str, NplRecipeCapability],
           dependencies: NplRecipeDependencies) -> AdmittedNplRecipe:
    if type(payload) is not dict or set(payload) != {
        "version", "recipe_id", "dependency_commitment", "nodes", "edges"
    }:
        raise ValueError("N13 recipe payload has unsupported or missing keys")
    if type(payload["version"]) is not int or payload["version"] != RECIPE_VERSION:
        raise ValueError("N13 unsupported recipe version")
    recipe_id = payload["recipe_id"]
    if type(recipe_id) is not str or not _ID.fullmatch(recipe_id):
        raise ValueError("N13 invalid recipe identity")
    if payload["dependency_commitment"] != dependencies.commitment():
        raise ValueError("N13 stale recipe dependency commitment")
    raw_nodes = payload["nodes"]
    raw_edges = payload["edges"]
    if (type(raw_nodes) is not list or not 3 <= len(raw_nodes) <= MAX_RECIPE_NODES
            or type(raw_edges) is not list or not 2 <= len(raw_edges) <= MAX_RECIPE_EDGES):
        raise ValueError("N13 recipe graph bounds exceeded")

    nodes: dict[str, NplRecipeCapability] = {}
    for row in raw_nodes:
        if type(row) is not dict or set(row) != {"node_id", "capability_id"}:
            raise ValueError("N13 recipe node has unsupported keys")
        node_id, capability_id = row["node_id"], row["capability_id"]
        if type(node_id) is not str or not _ID.fullmatch(node_id) or node_id in nodes:
            raise ValueError("N13 duplicate or invalid recipe node")
        capability = capabilities.get(capability_id) if type(capability_id) is str else None
        if capability is None:
            raise ValueError("N13 unknown or unregistered capability")
        nodes[node_id] = capability

    primitive_types = {(cap.family, cap.operation) for cap in nodes.values()}
    if len(primitive_types) < 3:
        raise ValueError("N13 recipe requires three distinct primitive types")
    if len({cap.binding.source_key for cap in nodes.values()}) != len(nodes):
        raise ValueError("N13 recipe repeats a capability owner")

    edges: list[tuple[str, str]] = []
    outgoing = {key: set() for key in nodes}
    indegree = {key: 0 for key in nodes}
    for edge in raw_edges:
        if (type(edge) is not list or len(edge) != 2
                or any(type(x) is not str or x not in nodes for x in edge)):
            raise ValueError("N13 invalid recipe edge reference")
        source, target = edge
        if source == target or target in outgoing[source]:
            raise ValueError("N13 duplicate or self recipe edge")
        outgoing[source].add(target)
        indegree[target] += 1
        edges.append((source, target))
    roots = sorted(key for key, degree in indegree.items() if degree == 0)
    if len(roots) != 1:
        raise ValueError("N13 recipe must have one connected root")
    ready = list(roots)
    order: list[str] = []
    while ready:
        key = ready.pop(0)
        order.append(key)
        for target in sorted(outgoing[key]):
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
                ready.sort()
    if len(order) != len(nodes):
        raise ValueError("N13 recipe graph contains a cycle")
    reachable = set()
    stack = [roots[0]]
    while stack:
        key = stack.pop()
        if key in reachable:
            continue
        reachable.add(key)
        stack.extend(sorted(outgoing[key], reverse=True))
    if reachable != set(nodes):
        raise ValueError("N13 recipe graph contains unreachable nodes")

    normalized = {
        "version": RECIPE_VERSION,
        "recipe_id": recipe_id,
        "dependency_commitment": dependencies.commitment(),
        "nodes": [
            {"node_id": key, "capability_id": nodes[key].capability_id}
            for key in sorted(nodes)
        ],
        "edges": [list(edge) for edge in sorted(edges)],
    }
    structure_digest = _digest({
        "payload": normalized,
        "bindings": [
            (key, nodes[key].binding.source_digest, nodes[key].binding.authority,
             nodes[key].binding.scope_keys)
            for key in sorted(nodes)
        ],
    })
    return AdmittedNplRecipe(
        json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        structure_digest, tuple(order),
        tuple((key, nodes[key]) for key in sorted(nodes)),
    )


def revalidate_npl_recipe(
    world: WorldDefinition, state: WorldState, binding: NplRecipeBinding,
) -> NplRecipeBinding:
    if type(binding) is not NplRecipeBinding:
        raise ValueError("N13 typed recipe binding required")
    if _snapshot_digest(state) != binding.snapshot_digest:
        raise ValueError("N13 stale recipe snapshot")
    live_catalog = build_npl_recipe_capabilities(world, state, actor_key=binding.actor_key)
    live_dependencies = build_npl_recipe_dependencies(
        world, actor_key=binding.actor_key, scope=binding.scope,
        capabilities=live_catalog,
    )
    if live_dependencies != binding.dependencies:
        raise ValueError("N13 stale recipe dependencies")
    admitted = _admit(binding.admitted.payload(), capabilities=live_catalog,
                      dependencies=live_dependencies)
    if admitted.structure_digest != binding.admitted.structure_digest:
        raise ValueError("N13 stale recipe structure")
    return NplRecipeBinding(admitted, live_dependencies, binding.snapshot_digest,
                            binding.actor_key, binding.scope)


def _snapshot_digest(state: WorldState) -> str:
    from app.services.opportunity_rules import snapshot_digest
    return snapshot_digest(state)


def _intent_key(intent: str) -> str:
    normalized = " ".join(intent.strip().casefold().split())
    return _digest(normalized)


def _outcome(status: str, reason: str, telemetry: RecipeTelemetry, *,
             binding: NplRecipeBinding | None = None, used_cache: bool = False,
             provider_called: bool = False) -> NplRecipeOutcome:
    telemetry.record(RecipeAttempt(status, used_cache, provider_called,
                                    binding.admitted.structure_digest if binding else None))
    return NplRecipeOutcome(status, reason, binding, used_cache, provider_called)


async def request_dynamic_recipe(
    world: WorldDefinition,
    state: WorldState,
    intent: str,
    port: JevDecisionPort | None,
    *,
    scope: tuple[str, str],
    runtime_metadata: SessionRuntimeMetadata | None = None,
    cache: NplRecipeCache | None = None,
    telemetry: RecipeTelemetry | None = None,
) -> NplRecipeOutcome:
    """Reuse a verified local structure first; otherwise ask one budgeted F4 JEV port."""
    cache = cache if cache is not None else RECIPE_CACHE
    telemetry = telemetry if telemetry is not None else RECIPE_TELEMETRY
    if (type(intent) is not str or not intent.strip() or len(intent) > MAX_RECIPE_INTENT
            or type(scope) is not tuple or len(scope) != 2
            or scope[0] not in {"saved", "ephemeral"}
            or any(type(x) is not str or not x for x in scope)
            or (runtime_metadata is not None
                and type(runtime_metadata) is not SessionRuntimeMetadata)):
        return _outcome("refused", "invalid N13 recipe request context", telemetry)

    try:
        actor = _protagonist_key(world)
        capabilities = build_npl_recipe_capabilities(world, state, actor_key=actor)
        if len(capabilities) < 3:
            return _outcome("refused", "fewer than three live NPL primitive types", telemetry)
        dependencies = build_npl_recipe_dependencies(
            world, actor_key=actor, scope=scope, capabilities=capabilities,
        )
        key = _intent_key(intent)
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        return _outcome("refused", f"invalid live NPL recipe context: {error}", telemetry)

    cached = cache.get(key, dependencies)
    if cached is not None:
        try:
            admitted = _admit(json.loads(cached.payload_json),
                              capabilities=capabilities, dependencies=dependencies)
            if admitted.structure_digest != cached.structure_digest:
                raise ValueError("cached N13 structure changed")
            binding = NplRecipeBinding(admitted, dependencies, _snapshot_digest(state),
                                       actor, scope)
            return _outcome("admitted", "verified local recipe reuse", telemetry,
                            binding=binding, used_cache=True)
        except (ValueError, TypeError, KeyError):
            cache.invalidate(key)

    if port is None or not getattr(port, "configured", False):
        return _outcome("no_provider", "JEV unavailable; no dynamic recipe invented", telemetry)

    state_payload = {
        "world_id": world.id,
        "turn_index": state.turn_index,
        "current_location_id": state.current_location_id,
        "actor_key": actor,
        "intent": intent.strip()[:MAX_RECIPE_INTENT],
        "dependency_commitment": dependencies.commitment(),
        "recipe_capabilities": [
            capabilities[key].prompt_record() for key in sorted(capabilities)
        ],
        "policy": [
            "A recipe is a read-only proposal, not an action or authorization.",
            "Use only listed capability IDs; backend validates every node.",
            "No invented parameters, write sets, targets, permissions, outcomes or state changes.",
            "Use at least three distinct family/operation primitive types.",
        ],
    }
    questions = recipe_question_payload(capabilities)
    try:
        request = prepare_jev_batch(state_payload, questions)
    except ValueError as error:
        return _outcome("refused", f"invalid N13 JEV request: {error}", telemetry)

    from app.compat.legacy_runtime import budget_metadata_from_legacy_state
    budget = runtime_metadata.budget if runtime_metadata is not None else budget_metadata_from_legacy_state(state)
    budget_decision = check_runtime_budget(
        budget, "jev",
        json.dumps({"state": state_payload, "questions": questions},
                   ensure_ascii=False, separators=(",", ":")),
        2400, purpose="recipe_planning",
    )
    if not budget_decision.allowed:
        return _outcome("budget_denied", budget_decision.reason or "JEV budget denied", telemetry)

    snapshot_before = _snapshot_digest(state)
    try:
        result = await port.evaluate(request.state, request.questions)
    except Exception as error:
        from app.services.model_attempts import AttemptAdmissionError
        if isinstance(error, AttemptAdmissionError):
            return _outcome("provider_error", "Durable budget admission refused; no request sent", telemetry, provider_called=False)
        if runtime_metadata is not None:
            append_runtime_usage(
                runtime_metadata, turn_index=state.turn_index, provider="jev",
                task_type="recipe_planning", model=getattr(port, "model", "unknown"),
                usage=getattr(error, "eden_attempt_usage", {}), estimated_cost_usd=budget_decision.estimated_cost_usd,
            )
        return _outcome("provider_error", f"JEV recipe request failed: {type(error).__name__}",
                        telemetry, provider_called=True)

    if runtime_metadata is not None:
        append_runtime_usage(
            runtime_metadata, turn_index=state.turn_index, provider="jev",
            task_type="recipe_planning", model=result.model, usage=result.usage,
            estimated_cost_usd=budget_decision.estimated_cost_usd,
        )
    answers = getattr(result, "answers", None)
    payload = answers.get(QUESTION_KEY) if type(answers) is dict else None
    try:
        live_catalog = build_npl_recipe_capabilities(world,state,actor_key=actor)
        if (_snapshot_digest(state)!=snapshot_before or build_npl_recipe_dependencies(world,actor_key=actor,scope=scope,capabilities=live_catalog)!=dependencies):
            raise ValueError("N13 recipe context changed during provider request")
        admitted = _admit(payload, capabilities=live_catalog, dependencies=dependencies)
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        return _outcome("refused", str(error), telemetry, provider_called=True)

    # Cache insertion is deferred until N08/F3 confirms an actual accepted
    # stage. An admitted proposal alone is not a verified reusable recipe.
    binding = NplRecipeBinding(admitted, dependencies, _snapshot_digest(state), actor, scope)
    return _outcome("admitted", "new NPL recipe admitted", telemetry,
                    binding=binding, provider_called=True)



@dataclass(frozen=True)
class NplRecipeActionPayload:
    kind: str
    recipe_id: str
    structure_digest: str


@dataclass(frozen=True)
class NplRecipeAction:
    payload: NplRecipeActionPayload


def compile_dynamic_program(
    world: WorldDefinition, state: WorldState, binding: NplRecipeBinding,
) -> compiler.ProgramBinding:
    """Compile an admitted topology into a transient N06 AST and exact binding."""
    live = revalidate_npl_recipe(world, state, binding)
    admitted = live.admitted
    catalog = build_legacy_entity_catalog(world)
    refs = {row.ref.storage_key: row.ref for row in catalog.definitions}
    scope_keys = {
        key
        for _, capability in admitted.bindings
        for key in capability.binding.scope_keys
    }
    if not scope_keys or len(scope_keys) > 16 or not scope_keys.issubset(refs):
        raise ValueError("N13 dynamic recipe scope is invalid or exceeds N06 bounds")
    actor_id = live.actor_key.split(":", 1)[1]
    ordered = dict(admitted.bindings)
    effect_nodes = [
        {"kind": "effect", "id": node_id,
         "capability": ordered[node_id].reference.model_dump(mode="json")}
        for node_id in admitted.topological_order
    ]
    # N06 Sequence is bounded to eight children. Build a deterministic
    # balanced sequence tree that preserves the admitted DAG's topological
    # order without changing any declared dependency.
    sequence_nodes = []
    current = list(admitted.topological_order)
    level = 0
    while len(current) > 8:
        parents = []
        for offset in range(0, len(current), 8):
            sequence_id = f"n{level}_{offset // 8}"
            sequence_nodes.append({
                "kind": "sequence", "id": sequence_id,
                "children": current[offset:offset + 8],
            })
            parents.append(sequence_id)
        current = parents
        level += 1
    root = {"kind": "sequence", "id": "root", "children": current}
    program = dsl.ProgramDefinition.model_validate({
        "schema_version": 2,
        "program_id": "n13-" + admitted.structure_digest[:24],
        "root": "root",
        "nodes": [root, *sequence_nodes, *effect_nodes],
        "conditions": [],
        "scope": [refs[key].model_dump(mode="json") for key in sorted(scope_keys)],
        "audience": [{"kind": "character", "id": actor_id}],
        "budget": {"effects": len(effect_nodes), "horizon_minutes": 10080},
        "provenance": "N13 validated dynamic recipe " + admitted.payload()["recipe_id"],
    })
    return compiler.bind_dynamic_program(world, state, program)


def invalidate_recipe(intent: str, cache: NplRecipeCache | None = None) -> None:
    if type(intent) is not str or not intent.strip():
        return
    (cache if cache is not None else RECIPE_CACHE).invalidate(_intent_key(intent))


def remember_verified_recipe(
    intent: str, binding: NplRecipeBinding, cache: NplRecipeCache | None = None,
) -> None:
    """Cache structure only after its first actual N08/F3 stage was accepted."""
    if type(intent) is not str or not intent.strip() or type(binding) is not NplRecipeBinding:
        raise ValueError("N13 verified recipe intent and binding required")
    cache = cache if cache is not None else RECIPE_CACHE
    cache.put(_intent_key(intent), binding.admitted, binding.dependencies)


RECIPE_CACHE = NplRecipeCache()
RECIPE_TELEMETRY = RecipeTelemetry()
