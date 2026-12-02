"""Literal source coordinates, not semantic entailment or identity evidence."""
from hashlib import sha256

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

RecordPath = tuple[str | int, ...]
_COLLECTIONS = ("rules", "history", "locations", "factions", "characters",
                "conflicts", "story_hooks", "entities")


class SourceSpan(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self):
        if self.char_end <= self.char_start:
            raise ValueError("Source span must be nonempty")
        return self


class ObjectiveParameterEvidence(BaseModel):
    """A reviewer-selected numeric parameter and literal source locator.

    The digest is derived at review, not semantic proof of the chosen value.
    Store no additional source prose in the mechanics configuration.
    """
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    parameter_path: str = Field(min_length=1, max_length=160,
                                pattern=r"^[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*$")
    value: StrictInt
    source_span: SourceSpan
    excerpt_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def bounded_span(self):
        if self.source_span.char_end - self.source_span.char_start > 360:
            raise ValueError("parameter evidence span too long")
        return self


def field(obj, name):
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def iter_world_records(bible):
    for collection in _COLLECTIONS:
        items = field(bible, collection)
        if not isinstance(items, list):
            continue
        for index, record in enumerate(items):
            path = ("world_bible", collection, index)
            yield path, record
            if collection == "characters":
                goals = field(record, "goals")
                if isinstance(goals, list):
                    for ordinal, goal in enumerate(goals):
                        yield (*path, "goals", ordinal), goal


class SourceSpanMismatch(ValueError):
    pass


def validate_world_source_spans(world, source_text: str) -> None:
    """Check present coordinates only; never fabricate a locator for old saves."""
    for _, record in iter_world_records(world.world_bible):
        provenance = record.provenance
        span = provenance.source_span
        if span is not None and (
            not provenance.source_excerpt.strip()
            or span.char_end > len(source_text)
            or source_text[span.char_start:span.char_end] != provenance.source_excerpt
        ):
            raise SourceSpanMismatch("Source span does not match original text")

    # Numerical references are optional in the existing WorldBible JSON. A
    # confirmed world/source pair must retain the exact reviewed source span.
    mechanics = field(world.world_bible, "mechanics")
    actions = field(mechanics, "actions")
    if isinstance(actions, dict):
        for action in actions.values():
            entries = field(action, "objective_parameter_evidence")
            if entries is None:
                continue
            if not isinstance(entries, list) or len(entries) > 32:
                raise SourceSpanMismatch("Invalid numerical parameter evidence")
            for raw in entries:
                item = ObjectiveParameterEvidence.model_validate(raw)
                span = item.source_span
                excerpt = source_text[span.char_start:span.char_end]
                if (span.char_end > len(source_text) or not excerpt.strip()
                        or item.excerpt_sha256 != sha256(excerpt.encode("utf-8")).hexdigest()):
                    raise SourceSpanMismatch("Numerical parameter evidence differs from reviewed source")
