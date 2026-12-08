"""OAE-01: opt-in organization policy over canonical FactionState.

No parallel roster, inferred authority, resource ledger or mutable cache.
Unconfigured factions retain legacy behavior. Configured factions require
explicit reviewed roles and actual membership for each group action.
"""
from collections import Counter
from typing import Literal

from pydantic import Field, StrictStr

from app.domain.entities import DomainModel

CONFIG = "eden_oae_organizations"
Action = Literal["diplomacy", "trade", "intelligence", "sabotage",
                 "mobilization", "conflict", "internal_reform", "other"]


class Office(DomainModel):
    title: StrictStr = Field(min_length=1, max_length=80)
    actions: list[Action] = Field(default_factory=list, max_length=8)


class OrganizationPolicy(DomainModel):
    kind: Literal["organization", "department", "faction", "alliance"] = "organization"
    parent_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    offices: dict[StrictStr, Office] = Field(default_factory=dict, max_length=16)
    assignments: dict[StrictStr, StrictStr] = Field(default_factory=dict, max_length=100)


class OrganizationPolicies(DomainModel):
    version: Literal[1] = 1
    organizations: dict[StrictStr, OrganizationPolicy] = Field(max_length=50)


def policies(world):
    mechanics = world.world_bible.mechanics
    if CONFIG not in mechanics:
        return {}
    configured = OrganizationPolicies.model_validate(mechanics[CONFIG]).organizations
    factions = Counter(f.id for f in world.world_bible.factions)
    characters = Counter(c.id for c in world.world_bible.characters)
    static = {c.id: c.faction_ids for c in world.world_bible.characters}
    for faction_id, policy in configured.items():
        if factions[faction_id] != 1 or not 1 <= len(faction_id) <= 64:
            raise ValueError("OAE organization must reference a unique faction")
        if policy.parent_id is not None and policy.parent_id not in configured:
            raise ValueError("OAE parent must be a configured organization")
        for office_id, office in policy.offices.items():
            if not 1 <= len(office_id) <= 64 or len(set(office.actions)) != len(office.actions):
                raise ValueError("OAE invalid office identity or duplicate permission")
        for actor_id, office_id in policy.assignments.items():
            if (characters[actor_id] != 1 or not 1 <= len(actor_id) <= 64
                    or faction_id not in static[actor_id]
                    or office_id not in policy.offices):
                raise ValueError("OAE initial office requires unique authored membership")
        seen = {faction_id}
        parent = policy.parent_id
        while parent is not None:
            if parent not in configured or parent in seen or len(seen) >= 8:
                raise ValueError("OAE invalid hierarchy, cycle or depth limit")
            seen.add(parent)
            parent = configured[parent].parent_id
    return configured


def permitted(world, state, faction_id, actor_id, action):
    """Explicit office authority; neither parent membership nor strength grants it."""
    try:
        configured = policies(world)
        if faction_id not in configured:
            return True
        policy = configured[faction_id]
        rows = [r for r in state.faction_states if r.faction_id == faction_id]
        if len(rows) != 1 or rows[0].member_character_ids.count(actor_id) != 1:
            return False
        office = policy.offices.get(policy.assignments.get(actor_id, ""))
        return office is not None and action in office.actions
    except (ValueError, TypeError, KeyError):
        return False
