"""F5-E: transient literal provenance evidence, not semantic claim validation.

Paths identify occurrences in the input world draft before normalization;
they are not canonical entity IDs or stable revision identifiers.
Only the supplied compiler manifest is searched, including for legacy replies.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Literal

from app.schemas import Provenance, SourceKind, WorldDefinition
from app.domain.entities import EntityProvenance
from app.services.compilation_source import CompilationSourceInput

from app.domain.source_provenance import RecordPath, SourceSpan, field as _field, iter_world_records as _records
BindingStatus = Literal["explicit", "unique_supplied", "ambiguous", "invalid", "missing"]


@dataclass(frozen=True)
class LiteralEvidence:
    unit_index: int
    section_index: int
    char_start: int
    char_end: int
    excerpt: str


@dataclass(frozen=True)
class ProvenanceBinding:
    proposal_path: RecordPath
    declared_kind: SourceKind
    classified_kind: SourceKind
    status: BindingStatus
    occurrence: LiteralEvidence | None
    semantic_support: Literal["not_verified"] = "not_verified"


def take_evidence_proposals(world_payload: dict) -> dict[RecordPath, object]:
    """Remove invocation-only coordinates before validating the old wire schema.

    Malformed explicit coordinates remain in the mapping, never falling back.
    Any model-supplied persisted locator is discarded; only binding derives it.
    """
    proposals = {}
    for path, record in _records(_field(world_payload, "world_bible")):
        provenance = _field(record, "provenance")
        if isinstance(provenance, dict):
            provenance.pop("source_span", None)
            if "evidence" in provenance:
                proposals[path] = provenance.pop("evidence")
    return proposals


def _bind_excerpt(source: CompilationSourceInput, excerpt: str,
                  explicit: bool, proposal: object) -> tuple[BindingStatus, LiteralEvidence | None]:
    if not excerpt.strip():
        return ("invalid" if explicit and proposal is not None else "missing"), None
    if explicit:
        keys = {"unit_index", "section_index", "char_start", "char_end"}
        if (not isinstance(proposal, dict) or set(proposal) != keys
                or any(type(proposal[key]) is not int for key in keys)):
            return "invalid", None
        index = proposal["unit_index"]
        if not 0 <= index < len(source.units):
            return "invalid", None
        unit = source.units[index]
        start, end = proposal["char_start"], proposal["char_end"]
        if (proposal["section_index"] != unit.section_index
                or not unit.char_start <= start < end <= unit.char_end
                or unit.content[start - unit.char_start:end - unit.char_start] != excerpt):
            return "invalid", None
        return "explicit", LiteralEvidence(index, unit.section_index, start, end, excerpt)

    # Old replies have no coordinates. Resolve only a unique exact occurrence
    # among supplied units (not the entire novel). Count overlapping matches.
    match = None
    for index, unit in enumerate(source.units):
        offset = unit.content.find(excerpt)
        if offset < 0:
            continue
        if match is not None or unit.content.find(excerpt, offset + 1) >= 0:
            return "ambiguous", None
        start = unit.char_start + offset
        match = LiteralEvidence(index, unit.section_index, start, start + len(excerpt), excerpt)
    return ("unique_supplied", match) if match else ("missing", None)


def _append_note(existing: str, warning: str) -> str:
    # Preserve the backend qualification even if the model filled the note cap.
    room = 500 - len(warning) - 1
    return (existing[:room].rstrip() + " " + warning).strip()


def classify_provenance(
    provenance: Provenance | EntityProvenance, source: CompilationSourceInput,
    path: RecordPath, *, explicit: bool, proposal: object,
) -> ProvenanceBinding:
    """Shared F5-E literal binding/classification for independent proposals."""
    declared = provenance.source_kind
    status, occurrence = _bind_excerpt(source, provenance.source_excerpt, explicit, proposal)
    provenance.source_span = (SourceSpan(char_start=occurrence.char_start, char_end=occurrence.char_end)
                              if occurrence is not None else None)
    if occurrence is None:
        provenance.source_excerpt = ""
        if declared == "source_fact":
            provenance.source_kind = "inference"
            provenance.note = _append_note(
                provenance.note, "未能在导入原文中核验唯一有效的供应摘录，已降级为未验证的推断候选。")
    elif declared == "source_fact":
        provenance.note = _append_note(
            provenance.note, "仅核验供应摘录的字面位置，尚未验证其语义支持。")
    return ProvenanceBinding(path, declared, provenance.source_kind, status, occurrence)


def classify_world_provenance(
    world: WorldDefinition, source: CompilationSourceInput,
    proposals: dict[RecordPath, object] | None = None,
) -> tuple[ProvenanceBinding, ...]:
    """Mutate only preview provenance; never promote inference or creative text.

    A literal match only locates text. It cannot certify that the complete
    record (or its individual fields) is semantically supported by that text.
    """
    proposals = proposals or {}
    bindings = []
    for path, record in _records(world.world_bible):
        provenance = record.provenance
        explicit, proposal = path in proposals, proposals.get(path)
        if not explicit and provenance.source_span is not None:
            # Manual revision: rebind the exact retained occurrence, not an
            # arbitrary second copy of a repeated quotation.
            explicit = True
            span = provenance.source_span
            for index, unit in enumerate(source.units):
                if unit.char_start <= span.char_start < span.char_end <= unit.char_end:
                    proposal = {"unit_index": index, "section_index": unit.section_index,
                                "char_start": span.char_start, "char_end": span.char_end}
                    break
        bindings.append(classify_provenance(
            provenance, source, path, explicit=explicit, proposal=proposal))
    return tuple(bindings)


def bind_objective_parameter_sources(world: WorldDefinition, source: CompilationSourceInput):
    """Bind manually reviewed exact parameter values to the supplied manifest.

    No semantic verification, automatic numerical inference, new source text,
    or change to an action's numeric settings. A supplied digest is a stale-
    binding fence; an omitted digest is derived from the explicit span.
    """
    from app.services.rule_engine import reviewed_objective_parameters
    from app.services.world_profile import resolve_world_profile

    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return ()
    reports = []
    updates = {}
    for action_id, rule in package.actions.items():
        if not any((rule.objective_check, rule.objective_work, rule.objective_work_gate,
                    rule.objective_allocation_gate, rule.objective_contest)):
            continue
        values = reviewed_objective_parameters(package, rule)
        entries = []
        for item in rule.objective_parameter_evidence:
            span = item.source_span
            units = [u for u in source.units
                     if u.char_start <= span.char_start < span.char_end <= u.char_end]
            if len(units) != 1:
                raise ValueError("numerical source reference not in supplied manifest")
            unit = units[0]
            excerpt = unit.content[span.char_start - unit.char_start:span.char_end - unit.char_start]
            digest = sha256(excerpt.encode("utf-8")).hexdigest()
            if (not excerpt.strip()
                    or item.excerpt_sha256 is not None and item.excerpt_sha256 != digest
                    or values.get(item.parameter_path) != item.value):
                raise ValueError("numerical parameter source binding mismatch")
            entries.append(item.model_copy(update={"excerpt_sha256": digest}).model_dump(mode="json"))
        updates[action_id] = entries
        reports.append({
            "action_id": action_id,
            "bindings": [{**entry, "semantic_support": "not_verified"} for entry in entries],
            "reviewed_parameter_count": len(values),
            "reviewed_without_literal_count": len(values) - len(entries),
            "curated_defaults_are_design_choices": True,
        })
    # All entries must validate before altering the normalized draft.
    for action_id, entries in updates.items():
        if entries:
            world.world_bible.mechanics["actions"][action_id]["objective_parameter_evidence"] = entries
    return tuple(reports)
