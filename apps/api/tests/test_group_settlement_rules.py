import pytest

from app.services.group_settlement_rules import (
    GroupSocialError,
    calculate_group_social_values,
)


def values(**overrides):
    data = dict(
        influence=50,
        cohesion=50,
        influence_delta=0,
        cohesion_delta=0,
        target_present=True,
        relation_score=0,
        relation_delta=0,
    )
    data.update(overrides)
    return calculate_group_social_values(**data)


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        (dict(influence_delta=5, cohesion_delta=-5, relation_delta=10), (55, 45, 10)),
        (dict(influence=95, influence_delta=5, cohesion=5, cohesion_delta=-5,
              relation_score=95, relation_delta=5), (100, 0, 100)),
        (dict(influence=5, influence_delta=-5, cohesion=95, cohesion_delta=5,
              relation_score=-95, relation_delta=-5), (0, 100, -100)),
        (dict(target_present=False, relation_score=75), (50, 50, 0)),
    ],
)
def test_group_social_values_accepted(overrides, expected):
    assert values(**overrides) == expected


@pytest.mark.parametrize(
    ("overrides", "warning"),
    [
        (dict(influence=0, influence_delta=-1), "势力影响力或凝聚力变化超出有效范围。"),
        (dict(influence=100, influence_delta=1), "势力影响力或凝聚力变化超出有效范围。"),
        (dict(cohesion=0, cohesion_delta=-1), "势力影响力或凝聚力变化超出有效范围。"),
        (dict(cohesion=100, cohesion_delta=1), "势力影响力或凝聚力变化超出有效范围。"),
        (dict(relation_score=100, relation_delta=1), "势力关系变化超出有效范围。"),
        (dict(relation_score=-100, relation_delta=-1), "势力关系变化超出有效范围。"),
        (dict(target_present=False, relation_delta=1), "没有目标势力时不能更新势力间关系。"),
        (dict(influence=100, influence_delta=1, target_present=False, relation_delta=1),
         "势力影响力或凝聚力变化超出有效范围。"),
    ],
)
def test_group_social_values_reject_out_of_bounds_in_legacy_order(overrides, warning):
    with pytest.raises(GroupSocialError) as exc:
        values(**overrides)
    assert str(exc.value) == warning
