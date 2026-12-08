"""URE2-U11 live capability catalog: model-selected IDs, backend-owned semantics."""
from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
import json

from app.schemas import WorldDefinition, WorldState
from app.services.rule_engine import (
    RulePackage, ReviewedProductionActionRule,
    ReviewedAllocationActionRule, ReviewedEvolutionActionRule,
)

_ALLOWED = frozenset({"production", "allocation", "evolution"})


@dataclass(frozen=True)
class RegisteredRecipeCapability:
    capability_id: str
    operation: str
    label: str
    minutes: int
    max_repeat: int
    writes: tuple[str, ...]
    time_mode: str
    fingerprint: str

    def __post_init__(self):
        if type(self.capability_id) is not str or not 1 <= len(self.capability_id) <= 64:
            raise ValueError("invalid recipe capability id")
        if self.operation not in _ALLOWED:
            raise ValueError("unsupported recipe capability operation")
        if type(self.label) is not str or not self.label.strip() or len(self.label) > 100:
            raise ValueError("invalid recipe capability label")
        if type(self.minutes) is not int or not 1 <= self.minutes <= 720:
            raise ValueError("invalid recipe capability duration")
        if type(self.max_repeat) is not int or not 1 <= self.max_repeat <= 16:
            raise ValueError("invalid recipe capability repeat limit")
        if (type(self.writes) is not tuple or not self.writes
                or any(type(x) is not str or not x for x in self.writes)
                or len(set(self.writes)) != len(self.writes)):
            raise ValueError("invalid recipe capability write set")
        if self.time_mode not in {"elapsed", "instant"}:
            raise ValueError("invalid recipe capability time mode")
        if (type(self.fingerprint) is not str or len(self.fingerprint) != 64
                or any(ch not in "0123456789abcdef" for ch in self.fingerprint)):
            raise ValueError("invalid recipe capability fingerprint")

    def prompt_record(self):
        return {
            "capability_id": self.capability_id,
            "operation": self.operation,
            "label": self.label,
            "minutes_per_execution": self.minutes,
            "max_repeat": self.max_repeat,
            "time_mode": self.time_mode,
        }


def _fingerprint(world, actor_key, rule_id, rule, spec, writes, actor_state):
    state_keys = sorted({x.split(".", 1)[1] for x in writes
                         if x.startswith(actor_key + ".")})
    payload = {
        "world_id": getattr(world, "id", ""),
        "actor_key": actor_key,
        "rule_id": rule_id,
        "rule_label": rule.label,
        "rule_minutes": rule.minutes,
        "reviewed_spec": spec.model_dump(mode="json", exclude_unset=True),
        "writes": list(writes),
        "actor_state": {key: actor_state.get(key) for key in state_keys},
    }
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False).encode("utf-8")).hexdigest()


def build_recipe_capabilities(
    world: WorldDefinition, state: WorldState, package: RulePackage | None, *, actor_key: str,
):
    """Expose only currently usable, reviewed U07/U08/U09 capabilities for this actor."""
    if (not isinstance(world, WorldDefinition) or not isinstance(state, WorldState)
            or not isinstance(package, RulePackage)
            or type(actor_key) is not str or not actor_key.strip()):
        return {}
    actor_state = state.entity_attributes.get(actor_key, {})
    if not isinstance(actor_state, dict):
        return {}
    result = {}
    for rule_id, rule in package.actions.items():
        operation, writes, minutes, max_repeat, time_mode = "", (), 0, 1, "elapsed"
        if isinstance(rule, ReviewedProductionActionRule):
            spec = rule.reviewed_production
            total_minutes = spec.minutes_per_batch * spec.requested_batches
            if not 1 <= total_minutes <= 720:
                continue
            if spec.version == 2:
                from app.services.ure_production_adapter import reviewed_plan, production_inventory
                from app.services.ure_production_batches import InventorySlot, ProductionRequest, probe_production
                from app.services.ure_math import Quantity
                try:
                    plan = reviewed_plan(spec, package.attributes)
                    inventory = production_inventory(plan, actor_state)
                    slots = tuple(InventorySlot(k, Quantity(inventory[k], 1, unit),
                                                Quantity(dict(plan.capacities)[k], 1, unit))
                                  for k, unit in sorted(plan.multi.resources().items()))
                    probe = probe_production(ProductionRequest(actor_key, plan.recipe(), slots,
                        spec.requested_batches, spec.requested_batches, total_minutes, True))
                    if probe.status != "ready":
                        continue
                    keys = plan.world_keys()
                except (ValueError, KeyError, TypeError):
                    continue
            else:
                source = actor_state.get(spec.input_attribute)
                target = actor_state.get(spec.output_attribute)
                if (type(source) is not int or type(target) is not int
                        or source < spec.input_per_batch):
                    continue
                keys = (spec.input_attribute, spec.output_attribute)
            operation = "production"
            minutes = total_minutes
            max_repeat = 1
            writes = tuple(sorted({f"{actor_key}.{key}" for key in keys}))
        elif isinstance(rule, ReviewedAllocationActionRule):
            spec = rule.reviewed_allocation
            claimants = tuple(x for x in spec.claimants if x.eligible)
            stock = actor_state.get(spec.resource_attribute)
            if (not claimants or type(stock) is not int or stock <= 0
                    or spec.stock_ticks <= 0 or spec.capacity_ticks <= 0):
                continue
            operation = "allocation"
            minutes = max(1, rule.minutes)
            max_repeat = 1
            time_mode = "instant"
            writes = tuple(sorted({
                f"{x.claimant_key}.{spec.resource_attribute}" for x in claimants
            } | {f"{actor_key}.{spec.resource_attribute}"}))
        elif isinstance(rule, ReviewedEvolutionActionRule):
            spec = rule.reviewed_evolution
            current = actor_state.get(spec.attribute)
            if (spec.owner_key != actor_key or type(current) is not int
                    or not spec.lower_ticks <= current <= spec.upper_ticks
                    or (spec.direction == "increase" and current >= spec.upper_ticks)
                    or (spec.direction == "decrease" and current <= spec.lower_ticks)):
                continue
            operation = "evolution"
            minutes = rule.minutes
            writes = (f"{actor_key}.{spec.attribute}",)
        else:
            continue
        if not writes or not 1 <= minutes <= 720:
            continue
        fingerprint = _fingerprint(world, actor_key, rule_id, rule, spec, writes, actor_state)
        try:
            result[rule_id] = RegisteredRecipeCapability(
                rule_id, operation, rule.label, minutes, max_repeat, writes,
                time_mode, fingerprint,
            )
        except ValueError:
            continue
    return dict(sorted(result.items()))
