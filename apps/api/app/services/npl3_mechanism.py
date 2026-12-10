"""Reviewed repeatable mechanisms over the existing entity and F3 state contracts.

First vertical slice: no second ledger, clock, scheduler, model port or database.
Definitions are explicitly authored/reviewed world entities; runtime instance
creation and additional effect adapters follow within NPL3-01/02.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import re
from typing import Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from app.domain.entities import ComponentInstance, DomainModel, EntityRef, EntityState, EntityDefinition, EntityProvenance
from app.schemas import WorldEventRecord
from app.services.npl_resource_capabilities import _protected
from app.services.rule_engine import checked_integer_add
from app.services.world_profile import resolve_world_profile
from app.services.oae_organization import permitted
from app.services.opportunity_rules import clock
from app.services.npl3_presentation import Presentation

KIND = "custom_mechanism"
CONFIG = "eden_npl3_mechanism"
STATE = "eden_npl3_mechanism_state"
RUNTIME = "eden_npl3_runtime_definition"
MAX_MECHANISMS = 16
MAX_INT = 10**12


class ScopeSelector(DomainModel):
    """Shared typed read-side binding for later effect consumers. It grants
    neither write authority nor knowledge outside the chosen actor's scope.
    """
    kind: Literal["self", "organization", "organization_members", "co_present", "known_event_participants", "owned_assets", "children", "descendants"]
    id: StrictStr | None = Field(default=None, min_length=1, max_length=96)


class Expression(DomainModel):
    op: Literal["const", "attribute", "member_count", "add", "sub", "mul", "div",
                "mod", "min", "max", "gte", "lte", "eq", "and", "or", "not", "if",
                "pow", "clamp", "member_stat", "faction_resource", "event_delta", "descendant_delta", "member_delta",
                "known_event_count", "inventory_quantity", "relationship", "task_progress", "abs", "select", "market_metric", "right_metric", "organization_metric", "system_event_value"]
    value: StrictInt | None = None
    key: StrictStr | None = Field(default=None, max_length=64)
    scope: StrictStr | None = Field(default=None, max_length=64)
    selector: ScopeSelector | None = None
    aggregate: Literal["sum", "avg", "min", "max", "count"] | None = None
    filter_key: StrictStr | None = Field(default=None, max_length=64)
    filter_minimum: StrictInt | None = None
    unit: StrictStr | None = Field(default=None, max_length=24)
    args: list[Expression] = Field(default_factory=list, max_length=3)


class Trigger(DomainModel):
    kind: Literal["manual", "period", "delay", "event", "condition"]
    delay_minutes: StrictInt | None = Field(default=None, ge=1, le=5256000)
    period_minutes: StrictInt | None = Field(default=None, ge=1, le=525600)
    catch_up: StrictBool = False
    phase_minute: StrictInt = Field(default=0, ge=0, le=525599)
    event_type: Literal["rule_action", "npc_action", "descendant_growth", "member_growth",
                        "organization_lifecycle", "governance_resolution", "rights_settlement", "market_trade",
                        "authority_change", "organization_achievement", "rights_distribution", "political_campaign_result"] | None = None
    event_rule_id: StrictStr | None = Field(default=None, max_length=64)
    event_scope: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    event_outcome: Literal["success", "partial", "failure"] | None = None
    condition: Expression | None = None
    cooldown_minutes: StrictInt = Field(default=0, ge=0, le=525600)


class EffectStep(DomainModel):
    kind: Literal["credit", "debit", "set", "copy_attribute", "transfer", "create_asset", "consume_asset",
                  "copy_asset", "lease_ability", "transfer_asset", "consume_inventory", "reviewed_capability",
                  "teleport", "inspect_actor", "inspect_event", "forecast_rule", "snapshot_attribute", "restore_attribute", "order_open", "order_deliver", "order_cancel", "space_enter", "space_exit", "space_store", "space_take", "life_restore", "life_extend", "life_protect", "life_revive", "inspect_mind", "lineage_recognize", "space_produce", "spawn_group"]
    attribute: StrictStr | None = Field(default=None, max_length=64)
    amount: Expression | None = None
    random_max: Expression | None = None
    quantity: Expression | None = None
    multiplier_min_bp: Expression | None = None
    multiplier_max_bp: Expression | None = None
    duration_minutes: StrictInt | None = Field(default=None, ge=1, le=5256000)
    capability: Literal["social_information", "environment_task", "constraint_schedule", "item_lifecycle", "opportunity_open"] | None = None
    operation: StrictStr | None = Field(default=None, max_length=64)
    source_attribute: StrictStr | None = Field(default=None, max_length=64)
    target_id: StrictStr | None = Field(default=None, max_length=64)
    template_id: StrictStr | None = Field(default=None, max_length=64)
    minimum_level: StrictInt = Field(default=1, ge=1, le=20)
    checkpoint_id: StrictStr | None = Field(default=None, min_length=1, max_length=48, pattern=r"^[A-Za-z0-9_-]+$")
    checkpoint_source_id: StrictStr | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class RewardOption(DomainModel):
    id: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,48}$")
    weight: Expression
    eligibility: Expression | None = None
    minimum_level: StrictInt = Field(default=1, ge=1, le=20)
    effects: list[EffectStep] = Field(min_length=1, max_length=8)


class RewardPool(DomainModel):
    options: list[RewardOption] = Field(min_length=1, max_length=8)
    pity_after: StrictInt | None = Field(default=None, ge=1, le=1000)
    pity_id: StrictStr | None = None


class Growth(DomainModel):
    experience: Expression
    thresholds: list[StrictInt] = Field(default_factory=list, max_length=19)
    required_task_id: StrictStr | None = Field(default=None, max_length=64)
    required_progress: StrictInt = Field(default=100, ge=0, le=100)


class EffectBundle(DomainModel):
    costs: list[EffectStep] = Field(default_factory=list, max_length=8)
    effects: list[EffectStep] = Field(default_factory=list, max_length=8)
    rewards: RewardPool | None = None
    growth: Growth | None = None


class ParameterModifier(DomainModel):
    rule_id: StrictStr = Field(min_length=1, max_length=64)
    slot: StrictStr = Field(min_length=1, max_length=100)
    mode: Literal["add", "percent_bp", "multiply_bp", "override", "min", "max"]
    amount: Expression
    priority: StrictInt = Field(default=0, ge=-100, le=100)
    exclusive_group: StrictStr | None = Field(default=None, max_length=64)


class SystemAction(DomainModel):
    family: Literal["rights", "governance", "authority", "organization"]
    command: StrictStr = Field(min_length=3, max_length=256)


class Mechanism(DomainModel):
    owner_id: StrictStr = Field(min_length=1, max_length=64)
    attribute_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    authority: Literal["external_grant", "external_debit", "bundle", "modifier", "automation", "system_action"]
    max_delta: StrictInt = Field(default=1, ge=1, le=10**9)
    amount: Expression = Field(default_factory=lambda: Expression(op="const", value=1))
    bundle: EffectBundle | None = None
    modifiers: list[ParameterModifier] | None = Field(default=None, min_length=1, max_length=8)
    auto_rule_ids: list[StrictStr] | None = Field(default=None,min_length=1,max_length=8)
    system_action: SystemAction | None = None
    presentation: Presentation | None = None
    # Explicit authored read authority; player-created simple mechanisms do not acquire it.
    member_reads: list[StrictStr] = Field(default_factory=list, max_length=8)
    trigger: Trigger
    max_executions: StrictInt = Field(default=10000, ge=1, le=100000)
    lifetime_minutes: StrictInt | None = Field(default=None, ge=1, le=5256000)
    acquire_event_id: StrictStr | None = Field(default=None, min_length=1, max_length=96)
    transferable: StrictBool = False


class Cursor(DomainModel):
    fingerprint: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    enabled: StrictBool = True
    retired: StrictBool = False
    count: StrictInt = Field(default=0, ge=0, le=100000)
    experience: StrictInt = Field(default=0, ge=0, le=10**9)
    pity: StrictInt = Field(default=0, ge=0, le=100000)
    last_reward: StrictStr | None = Field(default=None, max_length=48)
    rewarded_tasks: list[StrictStr] = Field(default_factory=list, max_length=32)
    last_turn: StrictInt = Field(default=0, ge=0)
    last_minute: StrictInt = Field(default=0, ge=0)
    last_period: StrictInt = Field(default=-1, ge=-1)
    period_observed: StrictBool = False
    last_event_id: StrictStr = Field(default="", max_length=96)
    created_minute: StrictInt = Field(default=0, ge=0)
    acquired_turn: StrictInt | None = Field(default=None, ge=1)
    acquired_minute: StrictInt | None = Field(default=None, ge=0)
    holder_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    transfer_turn: StrictInt | None = Field(default=None, ge=1)
    transfer_event_id: StrictStr | None = Field(default=None, min_length=1, max_length=96)


@dataclass(frozen=True)
class Occurrence:
    mechanism_id: str
    turn: int
    minute: int
    period: int
    source: str
    identity: str
    delta: int
    executions: int = 1
    bundle_digest: str | None = None


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                             separators=(",", ":")).encode("ascii")).hexdigest()


class RuntimeDefinition(DomainModel):
    version: StrictInt = Field(ge=1, le=100000)
    spec: Mechanism


def runtime_definitions(world, state):
    """Resolve only explicitly typed runtime mechanism instances in the existing
    entity state store. This is a derived catalog, not a second registry.
    """
    if state is None:
        return ()
    result = []
    for row in state.entity_states:
        if RUNTIME not in row.components:
            continue
        component = row.components[RUNTIME]
        if (row.ref.kind != KIND or not re.fullmatch(r"live-[A-Za-z0-9_-]{1,48}", row.ref.id)
                or component.schema_version != 1
                or set(row.components) != {RUNTIME, STATE} or row.attributes or row.location_ref is not None):
            raise ValueError("invalid runtime mechanism entity")
        record = RuntimeDefinition.model_validate(component.data)
        # Initial dynamic admission is restricted to the player himself.
        # Later NPC/organization producers must supply their own reviewed
        # authorization, not borrow this player path.
        if record.spec.owner_id != player(world):
            raise ValueError("invalid runtime mechanism owner")
        result.append(EntityDefinition(ref=row.ref, name=row.ref.id[5:],
            provenance=EntityProvenance(note="Explicit player mechanism authorization"),
            tags=[f"runtime-v{record.version}"],
            components={CONFIG: ComponentInstance(type_id=CONFIG, data=canonical_spec(record.spec))}))
    return tuple(result)


def canonical_spec(spec):
    data = spec.model_dump(mode="json")
    # Preserve the exact 01 configuration fingerprint for old simple saves.
    for key in ("bundle", "modifiers", "auto_rule_ids", "presentation", "system_action"):
        if data[key] is None:
            data.pop(key)
    # Keep historical fingerprints byte-for-byte stable: absent optional
    # checkpoint fields were not present in pre-NPL3-03 EffectStep payloads.
    def strip_absent_checkpoint_fields(value):
        if isinstance(value, dict):
            for name in ("checkpoint_id", "checkpoint_source_id"):
                if value.get(name) is None:
                    value.pop(name, None)
            for child in value.values():
                strip_absent_checkpoint_fields(child)
        elif isinstance(value, list):
            for child in value:
                strip_absent_checkpoint_fields(child)
    strip_absent_checkpoint_fields(data)
    if data["trigger"].get("event_scope") is None:
        data["trigger"].pop("event_scope",None)
    return data


def definitions(world, state=None):
    return tuple(e for e in world.world_bible.entities
                 if e.ref.kind == KIND or CONFIG in e.components or STATE in e.components or RUNTIME in e.components
                 ) + runtime_definitions(world, state)


def number(value):
    if type(value) is not int or abs(value) > MAX_INT:
        raise ValueError("mechanism integer bound exceeded")
    return value


def validate_expr(expr, package, world, *, member_reads=(), depth=0, nodes=None):
    nodes = [0] if nodes is None else nodes
    nodes[0] += 1
    if depth > 6 or nodes[0] > 32:
        raise ValueError("mechanism expression budget exceeded")
    arity = {"const": 0, "attribute": 0, "member_count": 0, "member_stat": 0, "faction_resource": 0,
             "event_delta": 0, "descendant_delta": 0, "member_delta": 0, "known_event_count": 0, "inventory_quantity": 0, "relationship": 0,
             "task_progress": 0, "select": 0, "market_metric": 0, "right_metric": 0, "organization_metric": 0, "system_event_value": 0, "abs": 1, "not": 1, "if": 3, "clamp": 3}.get(expr.op, 2)
    if len(expr.args) != arity:
        raise ValueError("invalid expression arity")
    if expr.op == "const":
        number(expr.value)
    elif expr.value is not None:
        raise ValueError("unexpected expression literal")
    if expr.op in {"attribute", "event_delta"}:
        attr = package.attributes.get(expr.key)
        if attr is None or attr.kind != "integer":
            raise ValueError("unknown integer attribute")
    elif expr.op in {"descendant_delta","member_delta"}:
        attr=package.attributes.get(expr.key)
        allowed={"children","descendants"} if expr.op=="descendant_delta" else {"organization_members"}
        if (attr is None or attr.kind!="integer" or expr.key not in member_reads
                or expr.key in _protected(package) or expr.selector is None
                or expr.selector.kind not in allowed):
            raise ValueError("growth feedback requires reviewed attribute and scope")
        validate_selector(expr.selector,world)
    elif expr.op == "member_count":
        if sum(f.id == expr.key for f in world.world_bible.factions) != 1:
            raise ValueError("unknown organization")
    elif expr.op in {"member_stat", "faction_resource"}:
        factions = [f for f in world.world_bible.factions if f.id == expr.scope]
        if len(factions) != 1:
            raise ValueError("unknown organization scope")
        if expr.op == "member_stat":
            attr = package.attributes.get(expr.key)
            if expr.key not in member_reads or attr is None or attr.kind != "integer" or expr.aggregate is None:
                raise ValueError("member attribute requires explicit reviewed read grant")
        elif expr.key not in factions[0].resources or expr.aggregate is not None:
            raise ValueError("unknown organization resource")
    elif expr.op == "select":
        if expr.selector is None or expr.aggregate is None:
            raise ValueError("typed selector and aggregate required")
        validate_selector(expr.selector, world)
        if expr.aggregate != "count":
            attr = package.attributes.get(expr.key)
            if attr is None or attr.kind != "integer":
                raise ValueError("selector requires actual integer attribute")
            if expr.selector.kind not in {"self", "organization", "organization_members", "children", "descendants"}:
                raise ValueError("presence or event knowledge is not private attribute authority")
            if expr.selector.kind in {"organization_members", "children", "descendants"} and expr.key not in member_reads:
                raise ValueError("member attribute requires explicit read grant")
        elif expr.key is not None:
            raise ValueError("count selector does not need an attribute")
    elif expr.op == "known_event_count":
        if expr.key not in {"opening_scene", "npc_schedule", "npc_interaction", "npc_action",
                            "npc_arrival", "faction_action", "story_event", "rule_action"}:
            raise ValueError("unknown event kind")
        if expr.scope is not None and sum(l.id == expr.scope for l in world.world_bible.locations) != 1:
            raise ValueError("unknown event location")
    elif expr.op == "system_event_value":
        from app.services.npl31_bridge import VALUE_KEYS
        if expr.key not in VALUE_KEYS:
            raise ValueError("unknown accepted system event value")
    elif expr.op == "organization_metric":
        from app.services.npl31_bridge import validate_organization_metric
        validate_organization_metric(world, expr.scope, expr.key)
    elif expr.op == "right_metric":
        from app.services.npl31_bridge import validate_right_metric
        validate_right_metric(world, expr.scope, expr.key)
    elif expr.op == "market_metric":
        from app.services.ame_market import METRICS,configurations as markets
        from app.services.uwe_evolution import knowledge_definition
        entry=markets(world).get(expr.scope)
        project=expr.key.removeprefix("knowledge:") if expr.key and expr.key.startswith("knowledge:") else None
        if entry is None or expr.key not in METRICS and (project is None or knowledge_definition(entry[1].society,project) is None):
            raise ValueError("unknown reviewed market metric")
    elif expr.op == "relationship":
        if sum(c.id == expr.key for c in world.world_bible.characters) != 1:
            raise ValueError("unknown relation target")
    elif expr.op in {"inventory_quantity", "task_progress"}:
        if not expr.key:
            raise ValueError("missing query reference")
    elif expr.key is not None:
        raise ValueError("unexpected expression reference")
    if expr.op not in {"member_stat", "faction_resource", "known_event_count", "market_metric", "right_metric", "organization_metric"} and expr.scope is not None:
        raise ValueError("unexpected expression scope")
    if expr.op not in {"member_stat", "select"} and expr.aggregate is not None:
        raise ValueError("unexpected expression aggregate")
    if expr.op not in {"select","descendant_delta","member_delta"} and expr.selector is not None:
        raise ValueError("unexpected selector")
    if (expr.filter_key is None) != (expr.filter_minimum is None):
        raise ValueError("incomplete member filter")
    if expr.filter_key is not None:
        attr = package.attributes.get(expr.filter_key)
        member_filter = expr.op == "member_stat" or (expr.op == "select" and expr.selector.kind in {"organization_members", "children", "descendants"})
        own_filter = expr.op == "select" and expr.selector.kind in {"self", "organization"}
        if (not (member_filter or own_filter) or (member_filter and expr.filter_key not in member_reads)
                or attr is None or attr.kind != "integer"):
            raise ValueError("member filter requires explicit read grant")
        number(expr.filter_minimum)
    if expr.unit is not None and (expr.op != "const" or expr.unit not in
            {a.unit for a in package.attributes.values() if a.unit is not None}):
        raise ValueError("explicit constant unit not registered")
    for arg in expr.args:
        validate_expr(arg, package, world, member_reads=member_reads, depth=depth+1, nodes=nodes)


def validate_selector(selector, world):
    if selector.kind == "self":
        if selector.id is not None:
            raise ValueError("self selector cannot name another actor")
    elif selector.kind in {"organization", "organization_members"}:
        if sum(f.id == selector.id for f in world.world_bible.factions) != 1:
            raise ValueError("unknown organization selector")
    elif selector.kind == "co_present":
        if selector.id is not None and sum(l.id == selector.id for l in world.world_bible.locations) != 1:
            raise ValueError("unknown location selector")
    elif selector.kind in {"children", "descendants"}:
        if selector.id is not None:
            raise ValueError("kinship scope is bound to the mechanism holder")
        from app.services.npl3_lineage import reviewed_edges
        reviewed_edges(world)
    elif selector.kind == "owned_assets":
        from app.services.npl3_effects import templates
        if selector.id is not None and selector.id not in templates(world):
            raise ValueError("unknown owned asset template")
    elif not selector.id:
        raise ValueError("known event selector requires explicit occurrence")


def select_refs(world, state, owner, selector):
    """Resolve a bounded dynamic scope from the existing authority at call time.
    Future OAE2/effect consumers must separately prove write permissions.
    """
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    validate_selector(selector, world)
    characters = {c.id for c in world.world_bible.characters}
    if owner not in characters:
        raise ValueError("unknown selector owner")
    if selector.kind == "self":
        return (EntityRef(kind="character", id=owner),)
    if selector.kind in {"children", "descendants"}:
        from app.services.npl3_lineage import descendant_permissions
        selected = descendant_permissions(world, owner, depth=1 if selector.kind == "children" else 4,state=state)
        return tuple(EntityRef(kind="character", id=key) for key in sorted(selected))
    if selector.kind == "owned_assets":
        from app.services.npl3_effects import owned_assets
        return tuple(row.ref for row, _ in owned_assets(world,state,owner,selector.id))
    if selector.kind in {"organization", "organization_members"}:
        row = next(r for r in state.faction_states if r.faction_id == selector.id)
        if owner not in row.member_character_ids or not permitted(world, state, selector.id, owner, "internal_reform"):
            raise ValueError("organization scope not authorized")
        if selector.kind == "organization":
            return (EntityRef(kind="faction", id=selector.id),)
        ids = set(row.member_character_ids)
    elif selector.kind == "co_present":
        locations = {p.character_id:p.location_id for p in state.npc_presence}
        if player(world) is not None:
            locations[player(world)] = state.current_location_id
        location = locations.get(owner)
        if not location or selector.id is not None and location != selector.id:
            raise ValueError("location is not visible to actor")
        ids = {key for key, value in locations.items() if value == location}
    else:
        from app.services.actor_evidence import actor_known_events
        event = next(e for e in actor_known_events(state, owner) if e.id == selector.id)
        ids = set(event.participant_character_ids)
    if len(ids) > 100 or not ids.issubset(characters):
        raise ValueError("scope capacity or unknown identity")
    return tuple(EntityRef(kind="character", id=key) for key in sorted(ids))


def _scope_values(world, state, owner, selector, *, attribute=None, filter_key=None, filter_minimum=None):
    refs = select_refs(world, state, owner, selector)
    if (attribute is not None or filter_key is not None) and selector.kind in {"children", "descendants"}:
        from app.services.npl3_lineage import descendant_permissions
        grants = descendant_permissions(world, owner, depth=1 if selector.kind == "children" else 4,state=state)
        required = {key for key in (attribute, filter_key) if key is not None}
        if any(not required.issubset(grants[ref.id]) for ref in refs):
            raise ValueError("kinship does not itself grant private attribute reads")
    elif (attribute is not None or filter_key is not None) and selector.kind != "self":
        from app.services.oae_organization import policies
        if selector.kind not in {"organization", "organization_members"} or selector.id not in policies(world) or not permitted(
                world, state, selector.id, owner, "internal_reform"):
            raise ValueError("scope attribute read permission missing")
    if filter_key is not None:
        refs = tuple(ref for ref in refs if number(state.entity_attributes[ref.storage_key][filter_key]) >= filter_minimum)
    return [number(state.entity_attributes[ref.storage_key][attribute]) for ref in refs] if attribute else [1]*len(refs)


def aggregate_values(values, aggregate):
    if aggregate == "count":
        return len(values)
    if aggregate == "sum":
        return number(sum(values))
    if not values:
        raise ValueError("empty aggregate")
    return number({"avg": lambda: sum(values)//len(values), "min": lambda: min(values),
                   "max": lambda: max(values)}[aggregate]())


def expression_ops(expr):
    yield expr.op
    for child in expr.args:
        yield from expression_ops(child)


def expression_unit(expr, package):
    """Integer ticks; a bare literal is context-polymorphic. Prevent mixing
    explicitly distinct registered units, without inventing conversions.
    """
    if expr.op == "const":
        return expr.unit
    if expr.op in {"attribute", "event_delta", "descendant_delta", "member_delta", "member_stat", "select"}:
        return None if expr.aggregate == "count" else package.attributes[expr.key].unit
    if not expr.args:
        return None
    units = [expression_unit(a, package) for a in expr.args]
    op = expr.op
    if op in {"and", "or", "not"}:
        if any(units):
            raise ValueError("boolean operands must be dimensionless")
        return None
    if op == "if":
        if units[0]:
            raise ValueError("conditional predicate must be dimensionless")
        units = units[1:]
    if op in {"add", "sub", "min", "max", "clamp", "gte", "lte", "eq", "mod", "if"}:
        known = set(filter(None, units))
        if len(known) > 1:
            raise ValueError("incompatible expression units")
        return None if op in {"gte", "lte", "eq"} else next(iter(known), None)
    if op == "mul" and all(units):
        raise ValueError("compound units require a reviewed conversion adapter")
    if op == "div" and units[1]:
        if units[0] != units[1]:
            raise ValueError("incompatible divisor unit")
        return None
    if op == "pow" and any(units):
        raise ValueError("power requires dimensionless operands")
    return next((u for u in units if u), None)


def configs(world, state=None):
    if state is not None:
        from app.services.npl3_spawn import project_world
        world=project_world(world,state)
    entries = definitions(world, state)
    if not entries:
        return {}
    if len(entries) > MAX_MECHANISMS or len({e.ref.id for e in entries}) != len(entries):
        raise ValueError("mechanism definition capacity/identity")
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        raise ValueError("mechanism requires an existing rule package")
    result = {}
    package_payload = package.model_dump(mode="json")
    runtime_keys = {row.ref.storage_key for row in state.entity_states if RUNTIME in row.components} if state is not None else set()
    authored_reads = {}
    if runtime_keys:
        for authored in definitions(world):
            if CONFIG in authored.components:
                spec = Mechanism.model_validate(authored.components[CONFIG].data)
                authored_reads.setdefault(spec.owner_id, set()).update(spec.member_reads)
    for e in entries:
        if (e.ref.kind != KIND or e.attribute_schema or set(e.components) != {CONFIG}
                or e.components[CONFIG].schema_version != 1
                or e.provenance.source_kind != "creative_addition" or not e.provenance.note.strip()):
            raise ValueError("mechanism requires reviewed definition")
        spec = Mechanism.model_validate(e.components[CONFIG].data)
        from app.services.npl3_presentation import validate_spec as validate_presentation
        validate_presentation(world,spec)
        if e.ref.storage_key in runtime_keys and (spec.acquire_event_id is not None or
                not set(spec.member_reads).issubset(authored_reads.get(spec.owner_id, set()))):
            raise ValueError("runtime definition has unauthorized reviewed read or acquisition grant")
        attr = package.attributes.get(spec.attribute_id)
        if (spec.authority=="system_action") != (spec.system_action is not None):
            raise ValueError("system action requires its dedicated authority")
        if spec.authority!="automation" and spec.auto_rule_ids is not None:
            raise ValueError("automatic rule candidates require automation authority")
        if sum(c.id == spec.owner_id for c in world.world_bible.characters) != 1:
            raise ValueError("unknown mechanism owner")
        if spec.authority in {"external_grant", "external_debit"}:
            if (attr is None or attr.kind != "integer" or attr.minimum is None or attr.maximum is None
                    or spec.attribute_id in _protected(package) or spec.bundle is not None or spec.modifiers is not None):
                raise ValueError("mechanism target is not an authorized bounded integer account")
        elif spec.authority=="automation":
            from app.services.npl3_automation import validate_spec
            validate_spec(world,package,spec)
        elif spec.authority=="system_action":
            from app.services.npl31_actions import validate_spec
            validate_spec(world,spec)
        else:
            from app.services.npl3_effects import validate_extended_spec
            validate_extended_spec(world, package, spec)
        tr = spec.trigger
        from app.services.npl31_bridge import EVENT_TYPES, validate_event_scope, VALUE_EVENTS
        validate_event_scope(world,tr)
        if "system_event_value" in expression_ops(spec.amount) and tr.event_type not in VALUE_EVENTS:
            raise ValueError("system event value requires matching accepted event type")
        if tr.condition is not None and "system_event_value" in expression_ops(tr.condition):
            raise ValueError("system event value cannot be a condition")
        if tr.event_type in EVENT_TYPES and spec.authority not in {"external_grant", "external_debit"}:
            raise ValueError("system event listeners currently require bounded resource effects")
        if ((tr.kind == "delay") != (tr.delay_minutes is not None)
                or (tr.kind == "period") != (tr.period_minutes is not None)
                or (tr.kind == "event") != (tr.event_type is not None)
                or (tr.kind == "condition") != (tr.condition is not None)
                or (tr.period_minutes is not None and tr.phase_minute >= tr.period_minutes)
                or (tr.period_minutes is None and tr.phase_minute != 0)
                or ((tr.event_rule_id is not None or tr.event_outcome is not None) and
                    (tr.kind != "event" or tr.event_type != "rule_action"))
                or (tr.event_rule_id is not None and tr.event_rule_id not in package.actions)
                or (tr.catch_up and (tr.kind != "period" or spec.amount.op != "const" or tr.cooldown_minutes))
                or (tr.period_minutes is not None and tr.period_minutes < 720 and not tr.catch_up)):
            raise ValueError("invalid mechanism trigger")
        if len(set(spec.member_reads)) != len(spec.member_reads):
            raise ValueError("duplicate member read grant")
        validate_expr(spec.amount, package, world, member_reads=spec.member_reads)
        if tr.condition is not None:
            validate_expr(tr.condition, package, world, member_reads=spec.member_reads)
            if expression_unit(tr.condition, package) is not None or "event_delta" in expression_ops(tr.condition):
                raise ValueError("condition must be dimensionless and independent of event receipts")
        from app.services.npl3_growth import FEEDBACK_OPS
        growth_ops=set(expression_ops(spec.amount))&FEEDBACK_OPS
        expected={"descendant_growth":{"descendant_delta"},"member_growth":{"member_delta"}}.get(tr.event_type,set())
        if growth_ops!=expected or (growth_ops and spec.authority!="external_grant"):
            raise ValueError("growth feedback requires a dedicated positive feedback grant")
        if tr.condition is not None and set(expression_ops(tr.condition))&FEEDBACK_OPS:
            raise ValueError("condition cannot consume growth receipts")
        if "event_delta" in expression_ops(spec.amount) and (tr.kind != "event" or tr.event_type != "rule_action"):
            raise ValueError("event delta requires an accepted rule receipt")
        unit = expression_unit(spec.amount, package)
        if unit is not None and (attr is None or unit != attr.unit):
            raise ValueError("effect unit does not match account")
        if spec.transferable and (spec.authority != "external_grant" or spec.member_reads or
                any(op not in {"const", "add", "sub", "mul", "div", "mod", "min", "max", "pow", "clamp", "abs"}
                    for op in expression_ops(spec.amount)) or tr.kind != "period"):
            raise ValueError("transferable mechanism must be an independently beneficial bounded periodic grant")
        fingerprint = digest([e.model_dump(mode="json"), package_payload])
        result[e.ref.id] = (e, spec, attr, fingerprint)
    return result


def validate_definitions(world):
    from app.services.npl3_effects import templates
    templates(world)
    from app.services.npl3_lineage import reviewed_edges
    reviewed_edges(world)
    from app.services.npl3_orders import contracts
    contracts(world)
    from app.services.ame_market import configurations as markets
    markets(world)
    from app.services.urs_rights import configurations as rights
    rights(world)
    from app.services.npl3_spaces import spaces
    spaces(world)
    from app.services.npl3_life import policy
    policy(world)
    from app.services.npl3_insight import grants
    grants(world)
    from app.services.npl3_spawn import templates as spawn_templates
    spawn_templates(world)
    from app.services.npl3_spawn import project_world
    project_world(world,None)
    from app.repositories.npl3_checkpoints import policies as checkpoint_policies
    checkpoint_policies(world)
    configs(world)


def cursor_for(state, entity, fingerprint):
    rows = [r for r in state.entity_states if r.ref == entity.ref]
    if not rows:
        return Cursor(fingerprint=fingerprint, created_minute=min(480, clock(state)))
    if (len(rows) != 1 or rows[0].attributes or rows[0].location_ref is not None
            or set(rows[0].components) not in ({STATE}, {STATE, RUNTIME})):
        raise ValueError("invalid mechanism cursor")
    component = rows[0].components[STATE]
    if component.schema_version != 1:
        raise ValueError("unknown mechanism cursor version")
    cursor = Cursor.model_validate(component.data)
    if (cursor.fingerprint != fingerprint or cursor.last_turn > state.turn_index or cursor.last_minute > clock(state)
            or cursor.created_minute > clock(state) or (cursor.acquired_turn or 0) > state.turn_index
            or (cursor.acquired_minute or 0) > clock(state)
            or (cursor.acquired_turn is None) != (cursor.acquired_minute is None)
            or (cursor.transfer_turn or 0) > state.turn_index
            or (cursor.holder_id is None) != (cursor.transfer_turn is None)
            or (cursor.holder_id is None) != (cursor.transfer_event_id is None)):
        raise ValueError("stale or future mechanism cursor")
    if (cursor.retired and cursor.enabled or (cursor.count == 0) != (cursor.last_turn == 0)
            or bool(cursor.last_event_id) != bool(cursor.count)):
        raise ValueError("invalid mechanism execution count")
    return cursor


def validate_snapshot(world, state):
    from app.services.npl3_loop_memory import validate_snapshot as validate_loop_memory
    validate_loop_memory(world,state)
    from app.services.npl3_spawn import validate_snapshot as validate_spawn,project_world
    validate_spawn(world,state)
    world=project_world(world,state)
    from app.services.npl3_lineage import validate_snapshot as validate_lineage
    validate_lineage(world,state)
    from app.services.npl3_effects import validate_assets
    validate_assets(world, state)
    from app.services.npl3_orders import validate_snapshot as validate_orders
    validate_orders(world, state)
    from app.services.npl3_spaces import validate_snapshot as validate_spaces
    validate_spaces(world, state)
    from app.services.npl3_life import validate_snapshot as validate_life
    validate_life(world,state)
    conf = configs(world, state)
    from app.services.npl3_presentation import validate_snapshot as validate_disclosure
    validate_disclosure(world,state,conf)
    from app.services.npl3_effects import validate_attribute_checkpoints
    validate_attribute_checkpoints(world, state, conf)
    for row in state.entity_states:
        if row.ref.kind == KIND or STATE in row.components or RUNTIME in row.components:
            if row.ref.kind != KIND or row.ref.id not in conf:
                raise ValueError("unknown mechanism state")
    for key, (entity, spec, _, fingerprint) in conf.items():
        cursor = cursor_for(state, entity, fingerprint)
        if cursor.count > spec.max_executions:
            raise ValueError("mechanism execution cap exceeded")
        if (cursor.experience > 10**9 or len(set(cursor.rewarded_tasks)) != len(cursor.rewarded_tasks)
                or (cursor.count == 0 and (cursor.experience or cursor.pity or cursor.last_reward or cursor.rewarded_tasks))):
            raise ValueError("invalid growth cursor")
        related = [e for e in state.events if e.actor_ref == entity.ref and re.fullmatch(r"npl3-[0-9a-f]{48}", e.id)]
        if len(related) > cursor.count:
            raise ValueError("mechanism receipt without execution")
        if related and related[-1].id != cursor.last_event_id:
            raise ValueError("mechanism latest receipt mismatch")
        if cursor.count and not related and (len(state.events) < 200 or cursor.last_turn >= state.turn_index):
            raise ValueError("missing accepted mechanism receipt")
        if spec.acquire_event_id is not None and cursor.count and cursor.acquired_turn is None:
            raise ValueError("unacquired mechanism executed")
        if cursor.acquired_turn is not None:
            if spec.acquire_event_id is None:
                raise ValueError("unexpected acquisition record")
            acquisition = [e for e in state.events if e.id == acquisition_id(world, key, spec, cursor.acquired_turn)]
            if not acquisition and (len(state.events) < 200 or cursor.acquired_turn >= state.turn_index):
                raise ValueError("missing acquisition receipt")
            if acquisition and (len(acquisition) != 1 or acquisition[0].actor_ref != entity.ref
                    or acquisition[0].turn_index != cursor.acquired_turn
                    or acquisition[0].known_by_character_ids != [spec.owner_id]):
                raise ValueError("invalid acquisition receipt")
        if cursor.holder_id is not None:
            if not spec.transferable or cursor.holder_id == spec.owner_id or sum(c.id == cursor.holder_id for c in world.world_bible.characters) != 1:
                raise ValueError("invalid transferred holder")
            if cursor.transfer_event_id != transfer_id(world, key, spec.owner_id, cursor.holder_id, cursor.transfer_turn):
                raise ValueError("invalid transferred identity")
            transfer = [e for e in state.events if e.id == cursor.transfer_event_id]
            if not transfer and (len(state.events) < 200 or cursor.transfer_turn >= state.turn_index):
                raise ValueError("missing transfer receipt")
            if transfer and (len(transfer) != 1 or transfer[0].actor_ref != entity.ref
                    or transfer[0].turn_index != cursor.transfer_turn
                    or transfer[0].target_refs != [EntityRef(kind="character", id=cursor.holder_id)]
                    or set(transfer[0].known_by_character_ids) != {spec.owner_id, cursor.holder_id}):
                raise ValueError("invalid transfer receipt")
        for event in related:
            owner = cursor.holder_id if cursor.transfer_turn is not None and event.turn_index > cursor.transfer_turn else spec.owner_id
            if (event.source_action_id != event.id or event.known_by_character_ids != [owner]
                    or not event.target_refs or event.target_refs[0] != EntityRef(kind="character", id=owner)
                    or any(not (ref.id.startswith("npl3asset-") or ref.id.startswith("npl3checkpoint-")) for ref in event.target_refs[1:])
                    or event.turn_index > cursor.last_turn):
                raise ValueError("invalid mechanism receipt")


def evaluate(expr, world, state, owner, *, receipt=None, market_before=False):
    op = expr.op
    if op == "const":
        return number(expr.value)
    if op == "attribute":
        return number(state.entity_attributes["character:" + owner][expr.key])
    if op == "system_event_value":
        from app.services.npl31_bridge import EventValue
        if not isinstance(receipt,EventValue) or receipt.owner!=owner or expr.key not in receipt.values:
            raise ValueError("accepted own system event value required")
        return number(receipt.values[expr.key])
    if op == "organization_metric":
        from app.services.npl31_bridge import organization_metric
        return number(organization_metric(world,state,owner,expr.scope,expr.key))
    if op == "right_metric":
        from app.services.npl31_bridge import right_metric
        return number(right_metric(world,state,owner,expr.scope,expr.key))
    if op == "market_metric":
        from app.services.ame_market import metric
        return number(metric(world,state,owner,expr.scope,expr.key,before=market_before))
    if op in {"descendant_delta","member_delta"}:
        from app.services.npl3_growth import FeedbackReceipt,feedback_key
        if not isinstance(receipt,FeedbackReceipt) or receipt.owner!=owner:
            raise ValueError("accepted growth receipt required")
        return number(dict(receipt.deltas).get(feedback_key(expr),0))
    if op == "event_delta":
        if receipt is None or receipt.actor_key != "character:"+owner:
            raise ValueError("accepted actor receipt required")
        return number(dict(receipt.attribute_deltas).get(expr.key, 0))
    if op == "known_event_count":
        from app.services.actor_evidence import actor_known_events
        return sum(e.event_type == expr.key and (expr.scope is None or expr.scope == e.location_id)
                   for e in actor_known_events(state, owner))
    if op == "inventory_quantity":
        if owner != player(world):
            raise ValueError("no NPC inventory authority")
        return sum(i.quantity for i in state.inventory if i.item_id == expr.key)
    if op == "relationship":
        if owner == player(world):
            row = next((r for r in state.relationships if r.character_id == expr.key), None)
            return number(row.score if row is not None else 0)
        row = next((r for r in state.npc_relationships if r.source_character_id == owner
                    and r.target_character_id == expr.key), None)
        return number(row.affinity if row is not None else 0)
    if op == "task_progress":
        row = next(t for t in state.tasks if t.id == expr.key and owner in t.owner_character_ids)
        return number(row.progress)
    if op == "select":
        values = _scope_values(world, state, owner, expr.selector,
            attribute=expr.key, filter_key=expr.filter_key, filter_minimum=expr.filter_minimum)
        return aggregate_values(values, expr.aggregate)
    if op == "member_count":
        return len(select_refs(world, state, owner, ScopeSelector(kind="organization_members", id=expr.key)))
    if op in {"member_stat", "faction_resource"}:
        from app.services.oae_organization import policies
        # Legacy permissive group-action fallback is not a private read grant.
        if expr.scope not in policies(world) or not permitted(world, state, expr.scope, owner, "internal_reform"):
            raise ValueError("organization read permission missing")
        row = next(r for r in state.faction_states if r.faction_id == expr.scope)
        if op == "faction_resource":
            return number(row.resource_levels[expr.key])
        values = _scope_values(world, state, owner, ScopeSelector(kind="organization_members", id=expr.scope),
            attribute=expr.key, filter_key=expr.filter_key, filter_minimum=expr.filter_minimum)
        return aggregate_values(values, expr.aggregate)
    if op == "if":
        return evaluate(expr.args[1 if evaluate(expr.args[0], world, state, owner, receipt=receipt, market_before=market_before) else 2], world, state, owner, receipt=receipt, market_before=market_before)
    a = evaluate(expr.args[0], world, state, owner, receipt=receipt, market_before=market_before)
    if op == "not":
        return int(not a)
    if op == "abs":
        return abs(a)
    if op == "and" and not a:
        return 0
    if op == "or" and a:
        return 1
    b = evaluate(expr.args[1], world, state, owner, receipt=receipt, market_before=market_before)
    if op in {"div", "mod"} and b == 0:
        raise ValueError("division by zero")
    if op == "pow":
        if not 0 <= b <= 8:
            raise ValueError("exponent bound")
        return number(a**b)
    if op == "clamp":
        high = evaluate(expr.args[2], world, state, owner, receipt=receipt, market_before=market_before)
        if b > high:
            raise ValueError("inverted clamp")
        return min(high, max(b, a))
    operations = {"add": lambda: a+b, "sub": lambda: a-b, "mul": lambda: a*b,
                  "div": lambda: a//b, "mod": lambda: a%b, "min": lambda: min(a,b),
                  "max": lambda: max(a,b), "gte": lambda: int(a>=b), "lte": lambda: int(a<=b),
                  "eq": lambda: int(a==b), "and": lambda: int(bool(b)), "or": lambda: int(bool(b))}
    return number(operations[op]())


def player(world):
    players = [c.id for c in world.world_bible.characters if c.name == world.protagonist_name]
    return players[0] if len(players) == 1 else None


def effective_owner(spec, cursor):
    return cursor.holder_id or spec.owner_id


def expires(spec, cursor, state):
    if spec.acquire_event_id is not None and cursor.acquired_turn is None:
        return False
    start = cursor.acquired_minute if cursor.acquired_minute is not None else cursor.created_minute
    return spec.lifetime_minutes is not None and clock(state) >= start + spec.lifetime_minutes


def _proposal(world, previous, state, key, config, *, manual=None, receipts=(), scope=("ephemeral","ephemeral")):
    entity, spec, attr, fingerprint = config
    if state.turn_index != previous.turn_index + 1 or not 0 <= clock(state)-clock(previous) <= 720:
        return None
    cursor = cursor_for(state, entity, fingerprint)
    owner = effective_owner(spec, cursor)
    from app.services.npl3_life import dead, revival_spec
    if dead(world,state,owner) and not (manual==key and revival_spec(spec,owner)):
        return None
    if (not cursor.enabled or cursor.retired or expires(spec, cursor, state)
            or (spec.acquire_event_id is not None and cursor.acquired_turn is None)
            or cursor.count >= spec.max_executions or cursor.last_turn >= state.turn_index
            or cursor.count and clock(state)-cursor.last_minute < spec.trigger.cooldown_minutes):
        return None
    if spec.authority in {"modifier","automation","system_action"}:
        return None
    tr = spec.trigger
    period = -1
    source = ""
    executions = 1
    receipt = None
    if tr.kind == "manual":
        if manual != key or owner != player(world):
            return None
    elif manual is not None:
        return None
    elif tr.kind == "delay":
        start = cursor.acquired_minute if cursor.acquired_minute is not None else cursor.created_minute
        if cursor.count or clock(state) < start + tr.delay_minutes or clock(previous) == clock(state):
            return None
    elif tr.kind == "period":
        period = (clock(state)-tr.phase_minute)//tr.period_minutes
        previous_period = (clock(previous)-tr.phase_minute)//tr.period_minutes
        if period < 0 or clock(state) == clock(previous):
            return None
        if tr.catch_up:
            # Fixed monotone effects only. Use the durable settled watermark
            # for an existing cursor, and the actual starting interval for a
            # previously unobserved static mechanism. Backlog is bounded to
            # 64 periods; process at most 8 per accepted time advance.
            observed = cursor.last_period if cursor.period_observed or cursor.count or cursor.last_period >= 0 else max(-1, previous_period)
            batch_base = max(observed, period-64)
            executions = min(8, period-batch_base, spec.max_executions-cursor.count)
            if executions < 1:
                return None
        elif period <= cursor.last_period or previous_period >= period:
            return None
    elif tr.kind == "condition":
        # AME settles after ordinary NPL consumers. Preserve the exact edge
        # through zero-time commands, bounded by the same game minute and
        # this mechanism's acquisition/last-settlement cursor.
        has_market="market_metric" in expression_ops(tr.condition)
        market_edge=(max(cursor.last_turn,cursor.acquired_turn or 0,cursor.transfer_turn or 0),
                     cursor.created_minute) if has_market else False
        if evaluate(tr.condition, world, previous, owner, market_before=market_edge) or not evaluate(tr.condition, world, state, owner):
            return None
    elif tr.event_type in {"descendant_growth","member_growth"}:
        from app.services.npl3_growth import feedback_receipt
        receipt=feedback_receipt(world,previous,state,owner,spec,receipts)
        if receipt is None:
            return None
        source=receipt.sources[0]
    elif tr.event_type in {"organization_lifecycle", "governance_resolution", "rights_settlement", "market_trade",
                          "authority_change", "organization_achievement", "rights_distribution", "political_campaign_result"}:
        from app.services.npl31_bridge import accepted_source, event_value
        source=accepted_source(world,previous,state,owner,tr.event_type,cursor,scope=tr.event_scope)
        if source is None:
            return None
        if "system_event_value" in expression_ops(spec.amount):
            receipt=event_value(world,previous,state,owner,tr.event_type,source)
    else:
        old = {e.id for e in previous.events}
        fresh = [e for e in state.events if e.id not in old
                 and e.turn_index == state.turn_index and e.event_type == tr.event_type
                 and e.actor_ref == EntityRef(kind="character", id=owner)
                 and owner in e.known_by_character_ids and e.source_action_id]
        if tr.event_type == "rule_action":
            from app.services.state_transition import RuleActionAcceptance
            exact = {r.event_id: r for r in receipts if isinstance(r, RuleActionAcceptance)
                     and r.actor_key == "character:"+owner
                     and (tr.event_rule_id is None or r.rule_id == tr.event_rule_id)
                     and (tr.event_outcome is None or r.outcome == tr.event_outcome)}
            fresh = [e for e in fresh if e.id in exact and e.model_dump_json() == exact[e.id].event_json]
        if not fresh:
            return None
        source = min(e.id for e in fresh)
        if tr.event_type == "rule_action":
            receipt = exact[source]
    if spec.authority == "bundle":
        from app.services.npl3_effects import preview_bundle
        identity = "npl3-" + digest([world.id, key, fingerprint, state.turn_index, period, source, 1])[:48]
        if any(e.id == identity for e in state.events):
            return None
        _, _, _, commitment = preview_bundle(world, state, spec, cursor, owner, identity, fingerprint, mechanism_id=key, receipt=receipt, scope=scope)
        return Occurrence(key, state.turn_index, clock(state), period, source, identity, 0, 1, commitment)
    delta = evaluate(spec.amount, world, state, owner, receipt=receipt)
    if not 1 <= delta <= spec.max_delta:
        return None
    if spec.authority == "external_debit":
        delta = -delta
    balance = state.entity_attributes["character:"+owner][spec.attribute_id]
    if tr.catch_up:
        # Monotone fixed adds/debits: cap to the number of individually legal
        # steps, never claim successful occurrences beyond actual bounds.
        capacity = (attr.maximum-balance)//delta if delta > 0 else (balance-attr.minimum)//(-delta)
        executions = min(executions, capacity)
        if executions < 1:
            return None
        period = batch_base + executions
    delta = number(delta*executions)
    checked_integer_add(attr, balance, delta)
    identity = "npl3-" + digest([world.id, key, fingerprint, state.turn_index, period, source, executions])[:48]
    if any(e.id == identity for e in state.events):
        return None
    return Occurrence(key, state.turn_index, clock(state), period, source, identity, delta, executions)


def proposals_for(world, previous, state, *, manual=None, receipts=(), scope=("ephemeral","ephemeral"), phase=None, feedback=False):
    result = []
    for key, config in sorted(configs(world, state).items()):
        if (config[1].trigger.event_type in {"descendant_growth","member_growth"})!=feedback:
            continue
        if phase is not None:
            from app.services.npl3_effects import has_early_reviewed_consumer
            early = has_early_reviewed_consumer(config[1])
            if (phase=="reviewed" and not early) or (phase=="regular" and early):
                continue
        try:
            proposal = _proposal(world, previous, state, key, config, manual=manual, receipts=receipts, scope=scope)
            if proposal is not None:
                result.append(proposal)
        except (ValueError, KeyError, TypeError, StopIteration):
            continue
    return tuple(result)


def _put_cursor(state, entity, cursor):
    existing = next((r for r in state.entity_states if r.ref == entity.ref), None)
    components = {STATE: ComponentInstance(type_id=STATE, schema_version=1, data=cursor.model_dump(mode="json"))}
    if existing is not None and RUNTIME in existing.components:
        components[RUNTIME] = existing.components[RUNTIME]
    row = EntityState(ref=entity.ref, components=components)
    state.entity_states = [r for r in state.entity_states if r.ref != entity.ref] + [row]
    if len(state.entity_states) > 2000:
        raise ValueError("mechanism state capacity")


def candidate_state(world, previous, state, proposal, *, manual=None, receipts=(), scope=("ephemeral","ephemeral")):
    config = configs(world, state)[proposal.mechanism_id]
    if proposal != _proposal(world, previous, state, proposal.mechanism_id, config, manual=manual, receipts=receipts, scope=scope):
        raise ValueError("mechanism proposal not independently authorized")
    entity, spec, attr, fingerprint = config
    cursor = cursor_for(state, entity, fingerprint)
    expected = state.model_copy(deep=True)
    owner = effective_owner(spec, cursor)
    extra = {}
    if spec.authority == "bundle":
        from app.services.npl3_effects import preview_bundle
        receipt = next((r for r in receipts if getattr(r, "event_id", None) == proposal.source), None)
        expected, summary, extra, commitment = preview_bundle(world, state, spec, cursor, owner,
            proposal.identity, fingerprint, mechanism_id=entity.ref.id, receipt=receipt, scope=scope)
        if commitment != proposal.bundle_digest:
            raise ValueError("bundle commitment mismatch")
    else:
        values = expected.entity_attributes["character:"+owner]
        values[spec.attribute_id] = checked_integer_add(attr, values[spec.attribute_id], proposal.delta)
        summary = f"{attr.label}{proposal.delta:+d}。" + (f"（合计{proposal.executions}次）" if proposal.executions > 1 else "")
    from app.services.npl3_life import reconcile_presence
    reconcile_presence(world,expected)
    updated = cursor.model_copy(update={"count": cursor.count+proposal.executions, "last_turn": proposal.turn,
        "last_minute": proposal.minute, "last_period": proposal.period, "last_event_id": proposal.identity,
        "period_observed": spec.trigger.kind == "period", **extra})
    _put_cursor(expected, entity, updated)
    from app.services.npl3_effects import asset_receipt_fields
    targets, inventory_effects = asset_receipt_fields(state, expected, owner, proposal.identity)
    causes=[proposal.source] if proposal.source else []
    if spec.trigger.event_type in {"descendant_growth","member_growth"}:
        from app.services.npl3_growth import feedback_receipt
        growth=feedback_receipt(world,previous,state,owner,spec,receipts)
        if growth is None:
            raise ValueError("missing accepted growth sources")
        causes=list(growth.sources)
    from app.services.npl3_presentation import render,append_disclosure
    event = WorldEventRecord(id=proposal.identity, turn_index=state.turn_index,
        event_type="story_event", summary=render(entity,spec,summary),
        actor_ref=entity.ref, target_refs=targets, inventory_effects=inventory_effects,
        source_action_id=proposal.identity, known_by_character_ids=[owner],
        caused_by_event_ids=causes,
        day_index=state.day_index, minute_of_day=state.minute_of_day,
        world_time=state.world_time, importance=2)
    from app.services.oae_operations import append_receipt
    append_receipt(expected, event)
    append_disclosure(world,expected,entity,spec,owner,event)
    validate_snapshot(world, expected)
    return expected, event


def observe_periods(world, previous, state):
    """Initialize a durable period watermark even if a first grant is blocked.
    Does not settle an effect or advance the clock; F3 validates the result.
    """
    if state.turn_index != previous.turn_index+1 or not 0 < clock(state)-clock(previous) <= 720:
        return state
    updates = []
    for key, (entity, spec, _, fp) in sorted(configs(world, state).items()):
        trigger = spec.trigger
        if trigger.kind != "period" or not trigger.catch_up:
            continue
        cursor = cursor_for(state, entity, fp)
        if (cursor.period_observed or cursor.count or cursor.last_period >= 0 or
                not cursor.enabled or cursor.retired or expires(spec, cursor, state) or
                (spec.acquire_event_id is not None and cursor.acquired_turn is None)):
            continue
        period = max(-1, (clock(previous)-trigger.phase_minute)//trigger.period_minutes)
        updates.append((entity, cursor.model_copy(update={"last_period": period, "period_observed": True})))
    if not updates:
        return state
    result = state.model_copy(deep=True)
    for entity, cursor in updates:
        _put_cursor(result, entity, cursor)
    validate_snapshot(world, result)
    return result


def apply_due(world, previous, state, *, manual=None, receipts=(), scope=("ephemeral","ephemeral"), phase=None):
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    from app.services.state_transition import StateTransitionService
    if manual is None and phase != "reviewed":
        resolved=StateTransitionService.apply_npl3_family_resolutions(world,previous,state)
        if resolved is not state:
            state=resolved
            world=project_world(world,state)
        state = StateTransitionService.apply_npl3_period_observations(world, previous, state)
    # Stable order; recompute each candidate after earlier accepted effects.
    # Only conditions already eligible in the original accepted snapshot may run.
    from app.services.npl3_growth import capture_growth
    accepted_growth=list(receipts)
    initial = proposals_for(world, previous, state, manual=manual, receipts=receipts, scope=scope,phase=phase)
    for original in initial:
        key = original.mechanism_id
        try:
            proposal = _proposal(world, previous, state, key, configs(world, state)[key],
                                 manual=manual, receipts=receipts, scope=scope)
        except (ValueError, KeyError, TypeError, StopIteration):
            continue
        if proposal is None:
            continue
        updated, event = StateTransitionService.apply_npl3_occurrence(
            world, previous, state, proposal, manual=manual, receipts=receipts, scope=scope)
        if event is not None:
            entity,spec,_,fp=configs(world,state)[key]
            if spec.authority=="external_grant" and spec.trigger.event_type not in {"descendant_growth","member_growth"}:
                owner=effective_owner(spec,cursor_for(state,entity,fp))
                accepted_growth.extend(capture_growth(state,updated,event,"character:"+owner))
            state = updated
    # Feedback is a final one-pass consumer, never a producer of more feedback.
    if manual is None and phase!="reviewed" and accepted_growth:
        for proposal in proposals_for(world,previous,state,receipts=tuple(accepted_growth),scope=scope,feedback=True):
            updated,event=StateTransitionService.apply_npl3_occurrence(world,previous,state,proposal,
                receipts=tuple(accepted_growth),scope=scope)
            if event is not None:
                state=updated
    return state


def parse_command(text):
    match = re.fullmatch(r"机制 ([A-Za-z0-9_-]{1,64}) (使用|暂停|恢复|查看|删除|领取)", text.strip())
    return match.groups() if match else None


def parse_edit(text):
    # A compact, explicit player command, not natural-language/AI admission.
    # It fits the existing 180-character turn input contract.
    match = re.fullmatch(r"机制 (创建|修改) ([A-Za-z0-9_-]{1,48}) ([A-Za-z0-9_-]{1,64}) ([+-][0-9]{1,9}) (主动|每天|每月)", text.strip())
    if not match:
        return None
    action, key, attribute, amount, mode = match.groups()
    return action, "live-" + key, attribute, int(amount), mode


class ConfigurationCommand(DomainModel):
    action: Literal["create", "edit"]
    key: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,48}$")
    spec: Mechanism


def is_configuration_command(text):
    return text.strip().startswith("机制 配置 ")


def parse_configuration(text):
    if not is_configuration_command(text):
        return None
    if len(text) > 8192:
        raise ValueError("mechanism configuration budget")
    return ConfigurationCommand.model_validate_json(text.strip()[len("机制 配置 "):])


def upsert(world, state, command):
    """Trusted player intent. Copy/validate the definition and retain historical
    execution count, never reset the accepted ledger on edit or reuse a deleted ID.
    """
    if isinstance(command, ConfigurationCommand):
        action, key, spec = ("创建" if command.action == "create" else "修改"), "live-"+command.key, command.spec
        # Runtime player may authorize effects on self, not arbitrary private
        # reads, another actor's state, or a story-earned authority.
        if spec.owner_id != player(world) or spec.acquire_event_id is not None:
            raise ValueError("player mechanism authorization mismatch")
        reviewed = set()
        for _, authored, _, _ in configs(world).values():
            if authored.owner_id == spec.owner_id:
                reviewed.update(authored.member_reads)
        if not set(spec.member_reads).issubset(reviewed):
            raise ValueError("runtime cannot create private member read authority")
    else:
        action, key, attribute, amount, mode = command
        if not amount or player(world) is None:
            raise ValueError("explicit nonzero effect and player required")
        trigger = Trigger(kind="manual") if mode == "主动" else Trigger(
            kind="period", period_minutes=1440 if mode == "每天" else 43200, phase_minute=480)
        spec = Mechanism(owner_id=player(world), attribute_id=attribute,
            authority="external_grant" if amount > 0 else "external_debit",
            max_delta=abs(amount), amount=Expression(op="const", value=abs(amount)), trigger=trigger)
    existing = configs(world, state)
    old = existing.get(key)
    if (action == "创建") != (old is None):
        raise ValueError("mechanism create/edit identity conflict")
    if old is None and len(existing) >= MAX_MECHANISMS:
        raise ValueError("mechanism capacity")
    previous_row = next((r for r in state.entity_states if r.ref == EntityRef(kind=KIND, id=key)), None)
    version = 1
    cursor = None
    if old is not None:
        if previous_row is None or RUNTIME not in previous_row.components:
            raise ValueError("reviewed static definitions cannot be replaced")
        cursor = cursor_for(state, old[0], old[3])
        if cursor.retired or cursor.holder_id is not None or expires(old[1], cursor, state):
            raise ValueError("retired, transferred or expired mechanism cannot be edited")
        version = RuntimeDefinition.model_validate(previous_row.components[RUNTIME].data).version + 1
    trigger = spec.trigger
    record = RuntimeDefinition(version=version, spec=spec)
    expected = state.model_copy(deep=True)
    row = EntityState(ref=EntityRef(kind=KIND, id=key), components={
        RUNTIME: ComponentInstance(type_id=RUNTIME, data=record.model_dump(mode="json")),
        STATE: ComponentInstance(type_id=STATE, data=Cursor(fingerprint="0"*64).model_dump(mode="json")),
    })
    expected.entity_states = [r for r in expected.entity_states if r.ref != row.ref] + [row]
    entity, _, _, fingerprint = configs(world, expected)[key]
    cursor = cursor or Cursor(fingerprint=fingerprint, created_minute=clock(state))
    # New/edited periodic mechanisms start with the current period already
    # observed: no catch-up for time before player authorization.
    period = (clock(state)-trigger.phase_minute)//trigger.period_minutes if trigger.kind == "period" else -1
    cursor = cursor.model_copy(update={"fingerprint": fingerprint, "last_period": max(-1, period),
        "period_observed": trigger.kind == "period"})
    _put_cursor(expected, entity, cursor)
    validate_snapshot(world, expected)
    return expected, f"{entity.name}｜配置版本 {version}｜已结算 {cursor.count} 次"


def control(world, state, key, action):
    entity, spec, _, fingerprint = configs(world, state)[key]
    cursor = cursor_for(state, entity, fingerprint)
    if effective_owner(spec, cursor) != player(world):
        raise ValueError("mechanism owner authorization required")
    if (cursor.retired or expires(spec, cursor, state)) and action != "查看":
        raise ValueError("mechanism retired or expired")
    if action == "领取":
        from app.services.actor_evidence import actor_known_events
        if spec.acquire_event_id is None or cursor.acquired_turn is not None or not any(
                e.id == spec.acquire_event_id for e in actor_known_events(state, spec.owner_id)):
            raise ValueError("mechanism acquisition not authorized")
        state = state.model_copy(deep=True)
        cursor = cursor.model_copy(update={"acquired_turn": state.turn_index, "acquired_minute": clock(state)})
        if spec.trigger.kind == "period":
            cursor = cursor.model_copy(update={"last_period": max(-1, (clock(state)-spec.trigger.phase_minute)//spec.trigger.period_minutes),
                "period_observed": True})
        _put_cursor(state, entity, cursor)
        event_id = acquisition_id(world, key, spec, state.turn_index)
        from app.services.oae_operations import append_receipt
        append_receipt(state, WorldEventRecord(id=event_id, turn_index=state.turn_index,
            event_type="story_event", summary=f"已领取机制：{entity.name}。",
            actor_ref=entity.ref, target_refs=[EntityRef(kind="character", id=spec.owner_id)],
            source_action_id=event_id, known_by_character_ids=[spec.owner_id],
            caused_by_event_ids=[spec.acquire_event_id], world_time=state.world_time,
            day_index=state.day_index, minute_of_day=state.minute_of_day))
    if action in {"暂停", "恢复", "删除"}:
        if action == "删除" and not any(r.ref == entity.ref and RUNTIME in r.components for r in state.entity_states):
            raise ValueError("reviewed static definition cannot be deleted")
        state = state.model_copy(deep=True)
        changes = {"enabled": action == "恢复", "retired": action == "删除"}
        if action == "恢复" and not cursor.enabled and spec.trigger.kind == "period":
            # No retroactive payments for a paused interval or old backlog.
            changes["last_period"] = max(-1, (clock(state)-spec.trigger.phase_minute)//spec.trigger.period_minutes)
            changes["period_observed"] = True
        cursor = cursor.model_copy(update=changes)
        _put_cursor(state, entity, cursor)
    status = ("已删除" if cursor.retired else "已过期" if expires(spec, cursor, state)
              else "待领取" if spec.acquire_event_id and cursor.acquired_turn is None
              else "次数已用尽" if cursor.count >= spec.max_executions or (spec.trigger.kind == "delay" and cursor.count)
              else "启用" if cursor.enabled else "暂停")
    from app.services.npl3_presentation import name
    details = f"{name(entity,spec)}｜{status}｜已结算 {cursor.count} 次（上限{spec.max_executions}）"
    if spec.authority=="automation":
        details+="｜按优先顺序自动选择合法普通行动（每次一个）"
    if spec.authority=="system_action":
        details+="｜主动确认执行："+spec.system_action.command
    if spec.bundle and spec.bundle.growth:
        from app.services.npl3_effects import level_for
        details += f"｜等级{level_for(spec.bundle.growth, cursor.experience)}｜经验{cursor.experience}"
    if spec.bundle and spec.bundle.rewards:
        details += f"｜连续未获保底奖励{cursor.pity}次"
    if spec.trigger.kind == "period" and status == "启用":
        period = max(cursor.last_period, (clock(state)-spec.trigger.phase_minute)//spec.trigger.period_minutes)
        details += f"｜下个周期边界{(period+1)*spec.trigger.period_minutes+spec.trigger.phase_minute}游戏分钟"
    if spec.trigger.kind == "delay" and status == "启用":
        origin = cursor.acquired_minute if cursor.acquired_minute is not None else cursor.created_minute
        details += f"｜延迟边界{origin+spec.trigger.delay_minutes}游戏分钟"
    if spec.lifetime_minutes is not None and (spec.acquire_event_id is None or cursor.acquired_minute is not None):
        origin = cursor.acquired_minute if cursor.acquired_minute is not None else cursor.created_minute
        details += f"｜剩余{max(0, origin+spec.lifetime_minutes-clock(state))}游戏分钟"
    return state, details


def acquisition_id(world, key, spec, turn):
    return "npl3-acquire-" + digest([world.id, key, spec.acquire_event_id, turn])[:40]


def transfer_id(world, key, giver, target, turn):
    return "npl3-transfer-" + digest([world.id, key, giver, target, turn])[:40]


def parse_transfer(text):
    match = re.fullmatch(r"机制 ([A-Za-z0-9_-]{1,64}) 赠予 ([A-Za-z0-9_-]{1,64})", text.strip())
    return match.groups() if match else None


def parse_copy(text):
    match = re.fullmatch(r"机制 ([A-Za-z0-9_-]{1,64}) 复制 ([A-Za-z0-9_-]{1,48})", text.strip())
    return match.groups() if match else None


def copy_definition(world, state, source, new_key):
    entity, spec, _, fp = configs(world, state)[source]
    cursor = cursor_for(state, entity, fp)
    if (effective_owner(spec, cursor) != player(world) or cursor.retired
            or expires(spec, cursor, state) or spec.acquire_event_id is not None
            or not any(r.ref == entity.ref and RUNTIME in r.components for r in state.entity_states)):
        raise ValueError("definition cannot be copied")
    return upsert(world, state, ConfigurationCommand(action="create", key=new_key, spec=spec))


def transfer(world, state, key, target):
    """One voluntary transfer of an explicitly transferable, positive grant.
    Independent recipient utility uses existing personality/relationship and
    actual available accounts, rather than a model's asserted consent.
    """
    entity, spec, attr, fp = configs(world, state)[key]
    cursor = cursor_for(state, entity, fp)
    giver = effective_owner(spec, cursor)
    if (giver != player(world) or not spec.transferable or cursor.holder_id is not None
            or cursor.retired or not cursor.enabled or expires(spec, cursor, state)
            or cursor.count >= spec.max_executions or target == giver
            or spec.acquire_event_id is not None and cursor.acquired_turn is None
            or spec.trigger.kind != "period"):
        raise ValueError("mechanism transfer not authorized")
    actor = next(c for c in world.world_bible.characters if c.id == target)
    if actor.simulation_tier == "background" or not state.current_location_id or not any(
            p.character_id == target and p.location_id == state.current_location_id for p in state.npc_presence):
        raise ValueError("recipient unavailable")
    benefit = evaluate(spec.amount, world, state, target)
    if not 1 <= benefit <= spec.max_delta:
        raise ValueError("recipient benefit not established")
    checked_integer_add(attr, state.entity_attributes["character:"+target][spec.attribute_id], benefit)
    from app.services.oae_local_decision import _personal
    relation = next((r for r in state.npc_relationships if r.source_character_id == target
                     and r.target_character_id == giver), None)
    trust = (relation.trust - relation.tension)//10 if relation is not None else 0
    score = min(10, benefit) + _personal(actor, state, "trade") + trust
    if score <= 0:
        raise ValueError("recipient independently declined")
    expected = state.model_copy(deep=True)
    event_id = transfer_id(world, key, giver, target, state.turn_index)
    event = WorldEventRecord(id=event_id, turn_index=state.turn_index, event_type="story_event",
        summary=f"{actor.name}权衡自身利益后接受机制：{entity.name}。", actor_ref=entity.ref,
        target_refs=[EntityRef(kind="character", id=target)], source_action_id=event_id,
        participant_character_ids=[giver, target], known_by_character_ids=[giver, target],
        location_id=state.current_location_id, world_time=state.world_time,
        day_index=state.day_index, minute_of_day=state.minute_of_day)
    cursor = cursor.model_copy(update={"holder_id": target, "transfer_turn": state.turn_index,
        "transfer_event_id": event_id, "last_period": max(-1, (clock(state)-spec.trigger.phase_minute)//spec.trigger.period_minutes),
        "period_observed": True})
    _put_cursor(expected, entity, cursor)
    from app.services.oae_operations import append_receipt
    append_receipt(expected, event)
    validate_snapshot(world, expected)
    return expected, event.summary


def notices(world, state):
    owner = player(world)
    return [e.summary for e in state.events if e.actor_ref is not None and e.actor_ref.kind == KIND and e.id.startswith("npl3-")
            and e.turn_index == state.turn_index and owner in e.known_by_character_ids]
