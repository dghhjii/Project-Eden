"""Pure numeric settlement for legacy group operations.

The caller owns resource validation, event evidence, acceptance, and mutation.
This calculation deliberately preserves the legacy validation order and bounds.
"""


class GroupSocialError(ValueError):
    """A rejected group social change with its original legacy warning."""


def calculate_group_social_values(
    *,
    influence: int,
    cohesion: int,
    influence_delta: int,
    cohesion_delta: int,
    target_present: bool,
    relation_score: int,
    relation_delta: int,
) -> tuple[int, int, int]:
    """Return proposed influence, cohesion and relation values, without applying them.

    A missing relation record uses zero as its starting score. With no target,
    the relation result is zero and must not cause a relation record to be made.
    The typed legacy proposal already bounds each individual delta.
    """
    new_influence = influence + influence_delta
    new_cohesion = cohesion + cohesion_delta
    if not (0 <= new_influence <= 100 and 0 <= new_cohesion <= 100):
        raise GroupSocialError("势力影响力或凝聚力变化超出有效范围。")
    if target_present:
        new_relation_score = relation_score + relation_delta
        if not -100 <= new_relation_score <= 100:
            raise GroupSocialError("势力关系变化超出有效范围。")
        return new_influence, new_cohesion, new_relation_score
    if relation_delta != 0:
        raise GroupSocialError("没有目标势力时不能更新势力间关系。")
    return new_influence, new_cohesion, 0


def faction_relation_label(score: int) -> str:
    if score >= 60:
        return "稳定盟友"
    if score >= 20:
        return "合作倾向"
    if score <= -60:
        return "公开敌对"
    if score <= -20:
        return "关系紧张"
    return "接触中" if score == 0 else "关系未明"
