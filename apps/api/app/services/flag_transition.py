"""F3-C world flag candidate settlement. No direct WorldState writes."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

from app.schemas import StateDelta, WorldEventProposal, WorldFlagEffectRecord, WorldFlagRemoval, WorldFlagUpdate


@dataclass(frozen=True)
class BoundFlagEffect:
    kind: Literal["flag_set", "flag_remove"]
    proposal_index: int
    key: str
    proposal: WorldFlagUpdate | WorldFlagRemoval | str

    @property
    def operation(self) -> Literal["set", "remove"]:
        return "set" if self.kind == "flag_set" else "remove"

    @property
    def source(self) -> str | None:
        return None if isinstance(self.proposal, str) else self.proposal.source_event_id

    @property
    def value(self) -> str | None:
        return self.proposal.value.strip() if isinstance(self.proposal, WorldFlagUpdate) else None


def flag_proposal_json(proposal: WorldFlagUpdate | WorldFlagRemoval | str) -> str:
    return json.dumps(proposal, ensure_ascii=False) if isinstance(proposal, str) else proposal.model_dump_json()


def bind_flag_groups(delta: StateDelta) -> tuple[dict[int, list[BoundFlagEffect]], set[int], list[str]]:
    """Only bind an exact declared alias, or a unique legacy key/operation."""
    groups = {i: [] for i, event in enumerate(delta.events) if event.flag_effects}
    invalid: set[int] = set()
    warnings: list[str] = []
    effects = [
        BoundFlagEffect("flag_set", i, item.key.strip(), item)
        for i, item in enumerate(delta.flags_set)
    ] + [
        BoundFlagEffect("flag_remove", i, item if isinstance(item, str) else item.key, item)
        for i, item in enumerate(delta.flags_remove)
    ]
    for effect in effects:
        candidates = [
            i for i in groups
            if any(link.key.strip() == effect.key and link.operation == effect.operation
                   for link in delta.events[i].flag_effects)
        ]
        if effect.source is not None:
            source = effect.source.strip()
            matches = [i for i, event in enumerate(delta.events)
                       if source and event.id.strip() == source]
            if len(matches) != 1 or matches[0] not in groups:
                invalid.update(i for i in matches if i in groups)
                invalid.update(candidates)
                # An explicitly referenced inventory-only event must not commit
                # while its claimed flag effect is discarded.
                invalid.update(matches)
                warnings.append("世界标记变化缺少唯一的本轮来源行动声明。")
                continue
        else:
            matches = candidates
            if len(matches) != 1:
                invalid.update(matches or groups.keys())
                warnings.append("旧式世界标记变化缺少唯一的匹配声明。")
                continue
        groups[matches[0]].append(effect)
    return groups, invalid, warnings


@dataclass(frozen=True)
class SettledFlagEffect:
    bound: BoundFlagEffect
    record: WorldFlagEffectRecord


def settle_flag_group(
    proposal: WorldEventProposal, effects: list[BoundFlagEffect],
    flags: dict[str, str], *, maximum_flags: int,
) -> tuple[dict[str, str], list[SettledFlagEffect]] | None:
    declared = [(link.key.strip(), link.operation, link.value.strip() if link.value is not None else None)
                for link in proposal.flag_effects]
    supplied = [(effect.key, effect.operation, effect.value) for effect in effects]
    if (
        not declared or len(declared) != len(supplied)
        or len({key for key, _, _ in declared}) != len(declared)
        or set(declared) != set(supplied)
        or any(not re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", key) for key, _, _ in declared)
        # OAE management flags belong exclusively to the typed local player route.
        or any(key.startswith("eden.oae.pause.") for key, _, _ in declared)
        or any((operation == "set") != (value is not None) for _, operation, value in declared)
    ):
        return None
    candidate = dict(flags)
    settled: list[SettledFlagEffect] = []
    for key, operation, value in declared:
        effect = next(item for item in effects if item.key == key)
        before = candidate.get(key)
        if operation == "set":
            assert value is not None
            candidate[key] = value
        else:
            if key not in candidate:
                return None
            del candidate[key]
        settled.append(SettledFlagEffect(effect, WorldFlagEffectRecord(
            key=key, operation=operation, before_value=before, after_value=value,
        )))
    # Legacy over-capacity snapshots remain intact. Explicit removals can bring
    # them toward the limit; no new keys while still over the limit.
    if len(candidate) > maximum_flags and (
        len(candidate) > len(flags) or set(candidate) - set(flags)
    ):
        return None
    return candidate, settled
