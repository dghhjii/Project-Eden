"""Literal source coordinates, not semantic entailment or identity evidence."""
from pydantic import BaseModel, ConfigDict, Field, model_validator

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
