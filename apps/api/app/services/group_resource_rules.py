"""Deterministic legacy group-resource validation, without state mutation."""
from collections.abc import Collection, Mapping


class GroupResourceError(ValueError):
    """A rejected group resource proposal; message preserves legacy feedback."""


def _validated_deltas(
    changes: Mapping[str, int],
    resources: Collection[str],
    balances: Mapping[str, int],
    error: str,
) -> dict[str, int]:
    result: dict[str, int] = {}
    for name, amount in changes.items():
        resource = name.strip()
        if (
            resource not in resources
            or resource not in balances
            or not isinstance(amount, int)
            or isinstance(amount, bool)
            or abs(amount) > 20
            or not 0 <= balances[resource] + amount <= 100
        ):
            raise GroupResourceError(error)
        result[resource] = amount
    return result


def validate_group_resource_deltas(
    *,
    action_type: str,
    changes: Mapping[str, int],
    resources: Collection[str],
    balances: Mapping[str, int],
    target_changes: Mapping[str, int],
    target_present: bool,
    target_resources: Collection[str] | None,
    target_balances: Mapping[str, int] | None,
) -> tuple[dict[str, int], dict[str, int]]:
    """Return detached, validated deltas for both sides; never apply them.

    Membership, evidence, action deduplication and event creation remain with
    their existing owners. A caller may apply both maps only after all other
    action conditions have passed.
    """
    actor_error = "势力行动的资源名称或变化幅度无效，已拒绝整个行动。"
    target_error = "目标势力的资源名称或变化幅度无效，已拒绝整个行动。"
    actor = _validated_deltas(changes, resources, balances, actor_error)
    if target_changes and (target_resources is None or target_balances is None):
        raise GroupResourceError(target_error)
    target = _validated_deltas(
        target_changes, target_resources or (), target_balances or {}, target_error
    )
    if action_type == "trade":
        if (
            not target_present
            or len(actor) < 2
            or len(target) < 2
            or set(actor) != set(target)
            or sum(actor.values()) != 0
            or sum(target.values()) != 0
            or any(actor[key] + target[key] != 0 for key in actor)
        ):
            raise GroupResourceError(
                "贸易必须是双方真实可承受的双向资源交换，并保持逐项数量守恒。"
            )
    elif target:
        raise GroupResourceError("只有贸易行动可以改变目标势力的资源。")
    return actor, target
