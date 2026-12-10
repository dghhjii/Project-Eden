"""F5-A: typed, derived world profile and optional RulePackage enablement.

WorldBible remains the single stored definition. This projection neither
creates a second world configuration nor infers mechanics from genre labels.
The existing strict RulePackage v1 DSL remains the only executable rules.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, computed_field

from app.schemas import WorldBible
from app.services.rule_engine import RulePackage
from app.services.objective_resolution import MixedObjectiveCheckSpec, LayeredObjectiveCheckSpec

MechanicsMode = Literal["disabled", "attributes_only", "enabled", "invalid"]


class WorldProfile(BaseModel):
    """Detached read-side contract, not a persisted or browser-editable schema."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    profile_version: Literal[1] = 1
    genre: str
    era: str
    tone: str
    rule_package: RulePackage | None

    @computed_field
    @property
    def mechanics_mode(self) -> MechanicsMode:
        if self.rule_package is None:
            return "invalid"
        if self.rule_package.actions:
            return "enabled"
        if self.rule_package.attributes:
            return "attributes_only"
        return "disabled"

    @computed_field
    @property
    def rule_version(self) -> int | None:
        return self.rule_package.version if self.rule_package is not None else None


def validated_rule_package(bible: WorldBible) -> RulePackage:
    """Strict existing validation with actionable error for explicit review."""
    # OAE is a separate, reviewed extension in the existing mechanics
    # envelope. Validate precisely this reserved extension before parsing
    # the unchanged strict RulePackage DSL; unknown keys still fail closed.
    from app.services.oae_organization import CONFIG, OrganizationPolicies
    mechanics = dict(bible.mechanics or {})
    if CONFIG in mechanics:
        OrganizationPolicies.model_validate(mechanics.pop(CONFIG))
    from app.services.oae2_lifecycle import CONFIG as LIFECYCLE, LifecyclePolicy
    if LIFECYCLE in mechanics:
        LifecyclePolicy.model_validate(mechanics.pop(LIFECYCLE))
    package = RulePackage.model_validate(mechanics).model_copy(deep=True)
    locations = {item.id for item in bible.locations}
    for rule in package.actions.values():
        check = rule.objective_check
        if isinstance(check, MixedObjectiveCheckSpec) and not set(
                check.mixed_attributes.environment_factors_bp).issubset(locations):
            raise ValueError("mixed capability references an unknown world location")
        if isinstance(check, LayeredObjectiveCheckSpec) and not set(
                check.layered_attributes.environment_factors_bp).issubset(locations):
            raise ValueError("layered capability references an unknown world location")
    return package


def resolve_world_profile(bible: WorldBible) -> WorldProfile:
    """Use existing descriptive labels and validated configuration only.

    Missing/empty legacy mechanics is a valid empty package. Attributes-only
    configurations retain their initialization semantics; actions exist only
    when explicitly defined. Invalid nonempty configuration fails closed.
    No genre-to-rule mapping, runtime state mutation, or provider call.
    """
    try:
        package = validated_rule_package(bible)
    except (ValueError, TypeError):
        package = None
    return WorldProfile(
        genre=bible.genre.strip() or "未明确",
        era=bible.era.strip() or "未明确",
        tone=bible.tone.strip() or "待由故事确定",
        rule_package=package,
    )
