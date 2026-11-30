from __future__ import annotations

from hashlib import sha256

from app.compat.legacy_entities import build_legacy_entity_catalog
from app.domain.entities import EntityRef
from app.domain.resources import Resource, ResourceBalance, ResourceCatalog
from app.schemas import WorldDefinition, WorldState


def _legacy_resource_ref(name: str) -> EntityRef:
    """Build a deterministic ID for a legacy display-name resource."""
    digest = sha256(name.encode("utf-8")).hexdigest()[:24]
    return EntityRef(kind="resource", id=f"legacy-{digest}")


def build_legacy_resource_catalog(
    world: WorldDefinition,
    state: WorldState,
) -> ResourceCatalog:
    """Project player inventory and faction resource levels as generic balances.

    Legacy records do not describe transfer permissions or reservations. The
    adapter therefore marks transferability as unknown and projects zero reserved
    quantity; it never grants transfer authority or mutates WorldState.
    """
    entities = build_legacy_entity_catalog(world)
    protagonist_id = next(
        (
            character.id
            for character in world.world_bible.characters
            if character.name == world.protagonist_name
        ),
        None,
    )
    if state.inventory and not protagonist_id:
        raise ValueError(
            "cannot project legacy inventory without a protagonist entity"
        )

    resources_by_key: dict[str, Resource] = {}
    balances: list[ResourceBalance] = []

    for item in state.inventory:
        resource_ref = EntityRef(kind="item", id=item.item_id)
        resource = Resource(
            ref=resource_ref,
            name=item.name,
            description=item.description,
            unit="item",
            transferable=None,
            maximum_amount=99,
        )
        existing = resources_by_key.get(resource_ref.storage_key)
        if existing is not None and existing != resource:
            raise ValueError(
                f"legacy inventory contains conflicting item definitions: {resource_ref.storage_key}"
            )
        resources_by_key[resource_ref.storage_key] = resource
        balances.append(
            ResourceBalance(
                owner_ref=EntityRef(kind="character", id=protagonist_id),
                resource_ref=resource_ref,
                amount=item.quantity,
                reserved_amount=0,
            )
        )

    factions_by_id = {
        faction.id: faction for faction in world.world_bible.factions if faction.id
    }
    for faction_state in state.faction_states:
        faction = factions_by_id.get(faction_state.faction_id)
        if faction is None:
            continue

        for raw_name in dict.fromkeys(faction.resources):
            name = raw_name.strip()
            if not name or name not in faction_state.resource_levels:
                continue

            resource_ref = _legacy_resource_ref(name)
            resource = Resource(
                ref=resource_ref,
                name=name,
                unit="level",
                transferable=None,
                maximum_amount=100,
            )
            resources_by_key.setdefault(resource_ref.storage_key, resource)
            balances.append(
                ResourceBalance(
                    owner_ref=EntityRef(kind="faction", id=faction.id),
                    resource_ref=resource_ref,
                    amount=faction_state.resource_levels[name],
                    reserved_amount=0,
                )
            )

    return ResourceCatalog(
        resources=list(resources_by_key.values()),
        balances=balances,
    ).validate_entity_references(entities)
