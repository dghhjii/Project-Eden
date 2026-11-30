import pytest

from app.compat.legacy_resources import build_legacy_resource_catalog
from app.domain.entities import EntityRef
from app.schemas import (
    CharacterProfile,
    FactionStateRecord,
    InventoryItem,
    WorldDefinition,
    WorldFaction,
    WorldState,
)


def make_world(genre: str = "奇幻", resource_name: str = "灵力") -> WorldDefinition:
    return WorldDefinition(
        id=f"legacy-resource-{genre}",
        title=f"{genre}资源测试",
        tagline="测试",
        premise="验证跨题材资源兼容。",
        setting=genre,
        protagonist_name="主角",
        protagonist_role="探索者",
        opening_narration="开始。",
        opening_line="你好。",
        world_bible={
            "genre": genre,
            "characters": [CharacterProfile(id="hero", name="主角")],
            "factions": [
                WorldFaction(
                    id="guild-a",
                    name="组织甲",
                    goal="完成目标。",
                    resources=[resource_name, "credits"],
                ),
                WorldFaction(
                    id="guild-b",
                    name="组织乙",
                    goal="维护秩序。",
                    resources=["credits"],
                ),
            ],
        },
    )


def test_legacy_inventory_and_faction_resources_project_to_owner_balances() -> None:
    world = make_world()
    state = WorldState(
        inventory=[
            InventoryItem(
                item_id="mana-crystal",
                name="魔力水晶",
                description="储存魔力的水晶。",
                quantity=2,
            )
        ],
        faction_states=[
            FactionStateRecord(
                faction_id="guild-a",
                resource_levels={"灵力": 80, "credits": 120},
            ),
            FactionStateRecord(
                faction_id="guild-b",
                resource_levels={"credits": 25},
            ),
        ],
    )
    original = state.model_dump(mode="json")

    catalog = build_legacy_resource_catalog(world, state)
    resources = {item.name: item for item in catalog.resources}
    balances = {
        (item.owner_ref.storage_key, item.resource_ref.storage_key): item
        for item in catalog.balances
    }

    item_ref = EntityRef(kind="item", id="mana-crystal")
    assert resources["魔力水晶"].ref == item_ref
    assert balances[("character:hero", item_ref.storage_key)].amount == 2
    assert balances[("character:hero", item_ref.storage_key)].available_amount == 2
    assert resources["灵力"].unit == "level"
    assert resources["灵力"].transferable is None
    assert resources["credits"].ref.kind == "resource"
    assert balances[("faction:guild-a", resources["credits"].ref.storage_key)].amount == 120
    assert balances[("faction:guild-b", resources["credits"].ref.storage_key)].amount == 25
    assert state.model_dump(mode="json") == original


@pytest.mark.parametrize(
    ("genre", "resource_name"),
    [
        ("奇幻 / 修仙", "灵力"),
        ("科幻 / 太空", "反应堆燃料"),
        ("现代都市", "项目预算"),
        ("校园 / 恋爱", "社团经费"),
        ("生存 / 冒险", "净水储备"),
    ],
)
def test_legacy_resource_adapter_uses_the_same_contract_across_genres(
    genre: str, resource_name: str
) -> None:
    world = make_world(genre, resource_name)
    state = WorldState(
        faction_states=[
            FactionStateRecord(
                faction_id="guild-a",
                resource_levels={resource_name: 60, "credits": 20},
            ),
            FactionStateRecord(
                faction_id="guild-b",
                resource_levels={"credits": 30},
            ),
        ]
    )

    catalog = build_legacy_resource_catalog(world, state)
    resource = next(item for item in catalog.resources if item.name == resource_name)
    balance = next(
        item for item in catalog.balances
        if item.owner_ref == EntityRef(kind="faction", id="guild-a")
        and item.resource_ref == resource.ref
    )
    assert resource.ref.kind == "resource"
    assert resource.unit == "level"
    assert balance.amount == 60


def test_legacy_resource_adapter_requires_a_protagonist_for_player_inventory() -> None:
    world = make_world()
    world.protagonist_name = "不存在的主角"
    state = WorldState(inventory=[InventoryItem(item_id="key", name="钥匙")])

    with pytest.raises(ValueError, match="without a protagonist"):
        build_legacy_resource_catalog(world, state)
