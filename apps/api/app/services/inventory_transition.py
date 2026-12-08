"""Narrow F3-C adapter for atomic, event-owned legacy player inventory effects.

Model fields only declare the candidate item operations. A complete group is
validated against the detached authoritative inventory before the source event
or any item change is accepted. This is not a generic action executor.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from app.schemas import (
    InventoryAddition, InventoryEffectRecord, InventoryItem, InventoryRemoval,
    StateDelta, WorldEventProposal,
)


@dataclass(frozen=True)
class BoundInventoryEffect:
    kind: Literal["inventory_addition", "inventory_removal"]
    proposal_index: int
    item_id: str
    proposal: InventoryAddition | InventoryRemoval | str

    @property
    def operation(self) -> Literal["add", "remove"]:
        return "add" if self.kind == "inventory_addition" else "remove"

    @property
    def source(self) -> str | None:
        return None if isinstance(self.proposal, str) else self.proposal.source_event_id

    @property
    def quantity(self) -> int | None:
        return self.proposal.quantity if isinstance(self.proposal, InventoryAddition) else None


def inventory_proposal_json(proposal: InventoryAddition | InventoryRemoval | str) -> str:
    return json.dumps(proposal, ensure_ascii=False) if isinstance(proposal, str) else proposal.model_dump_json()


def bind_inventory_groups(
    delta: StateDelta, turn_index: int, normalize_id: Callable[[str], str],
) -> tuple[dict[int, list[BoundInventoryEffect]], set[int], list[str]]:
    """Bind explicit aliases or uniquely matching legacy operations; never infer from prose."""
    groups = {i: [] for i, event in enumerate(delta.events) if event.inventory_effects}
    invalid: set[int] = set()
    warnings: list[str] = []
    effects = [
        BoundInventoryEffect(
            "inventory_addition", i,
            normalize_id(item.item_id) or (f"item-{turn_index}-{i + 1}" if not item.item_id.strip() else ""),
            item,
        )
        for i, item in enumerate(delta.inventory_additions)
    ] + [
        BoundInventoryEffect(
            "inventory_removal", i,
            normalize_id(item if isinstance(item, str) else item.item_id),
            item,
        )
        for i, item in enumerate(delta.inventory_removals)
    ]
    for effect in effects:
        if effect.source is not None:
            key = effect.source.strip()
            matches = [i for i, event in enumerate(delta.events) if key and event.id.strip() == key]
            if len(matches) != 1 or matches[0] not in groups:
                # An explicitly claimed shared action cannot keep its flags
                # while an undeclared inventory effect is dropped.
                invalid.update(matches)
                invalid.update(
                    i for i in groups
                    if any(normalize_id(link.item_id) == effect.item_id and link.operation == effect.operation
                           for link in delta.events[i].inventory_effects)
                )
                warnings.append("物品变化缺少唯一的本轮来源行动声明。")
                continue
        else:
            matches = [
                i for i in groups
                if any(normalize_id(link.item_id) == effect.item_id and link.operation == effect.operation
                       for link in delta.events[i].inventory_effects)
            ]
            if len(matches) != 1:
                # An unmatched legacy effect could belong to any declared group.
                # Do not accept a partial action by silently dropping that effect.
                invalid.update(matches or groups.keys())
                warnings.append("旧式物品变化缺少唯一匹配的物品来源声明。")
                continue
        groups[matches[0]].append(effect)
    return groups, invalid, warnings


@dataclass(frozen=True)
class SettledInventoryEffect:
    bound: BoundInventoryEffect
    record: InventoryEffectRecord
    after_item_json: str | None


def settle_inventory_group(
    proposal: WorldEventProposal, effects: list[BoundInventoryEffect],
    inventory: list[InventoryItem], *, owner_id: str, turn_index: int,
    normalize_id: Callable[[str], str], maximum_items: int,
) -> tuple[list[InventoryItem], list[SettledInventoryEffect]] | None:
    """Prepare an all-or-nothing candidate; reject unknown, conflicting or overflowing effects."""
    declared = [(normalize_id(link.item_id), link.operation, link.quantity)
                for link in proposal.inventory_effects]
    supplied = [(effect.item_id, effect.operation, effect.quantity) for effect in effects]
    if (
        not declared or len(declared) != len(supplied)
        or any(not item_id or item_id.startswith("npl3asset-") for item_id, _, _ in declared)
        or len({item_id for item_id, _, _ in declared}) != len(declared)
        or set(declared) != set(supplied)
        or any((operation == "add") != (quantity is not None)
               for _, operation, quantity in declared)
    ):
        return None
    candidate = [item.model_copy(deep=True) for item in inventory]
    normalized_ids = [normalize_id(item.item_id) for item in candidate]
    if len(set(normalized_ids)) != len(normalized_ids):
        return None
    by_id = {item.item_id: item for item in candidate}
    settled: list[SettledInventoryEffect] = []
    # Proposal declaration order is authoritative within this group. Capacity is
    # checked on the final candidate so a full-inventory exchange remains valid.
    for item_id, operation, quantity in declared:
        effect = next(e for e in effects if e.item_id == item_id)
        existing = by_id.get(item_id)
        if existing is None and item_id in normalized_ids:
            return None
        before = existing.quantity if existing else 0
        if operation == "add":
            if not isinstance(effect.proposal, InventoryAddition):
                return None
            name = effect.proposal.name.strip()
            if not name or (existing is not None and existing.name != name):
                return None
            assert quantity is not None
            after = before + quantity
            if after > 99:
                return None
            if existing is None:
                existing = InventoryItem(item_id=item_id, name=name,
                                         description=effect.proposal.description.strip(),
                                         quantity=after, acquired_turn=turn_index)
                candidate.append(existing)
                by_id[item_id] = existing
            else:
                existing.quantity = after
                if effect.proposal.description.strip():
                    existing.description = effect.proposal.description.strip()
            after_json = existing.model_dump_json()
        else:
            if existing is None or not existing.name.strip() or len(existing.name) > 80:
                return None
            name = existing.name
            after = 0
            after_json = None
            candidate = [item for item in candidate if item.item_id != item_id]
            by_id.pop(item_id)
        settled.append(SettledInventoryEffect(
            effect, InventoryEffectRecord(
                item_id=item_id, operation=operation, owner_character_id=owner_id,
                name=name, before_quantity=before, after_quantity=after,
            ), after_json,
        ))
    if len(candidate) > maximum_items:
        return None
    return candidate, settled
