"""F4-F: admission and arbitration of one invocation-local social task.

No clock advancement, retry queue, provider transport, persistence, or world
mutation. The existing JEV consumer owns evaluation and usage; F2/F3 alone
accept proposed actions. The policy has one concrete consumer.
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, TypeVar

from app.domain.runtime import SessionRuntimeMetadata
from app.schemas import (
    FactionActionProposal, NPCActionProposal, NPCInteractionProposal,
    NPCRelationshipChangeProposal, WorldState,
)
from app.services.event_dispatcher import EventDispatcher, SocialDispatchTask
from app.services.runtime_policy import SOCIAL_LIMITS
from app.services.routing_telemetry import record
from app.services.jev_port import prepare_jev_batch
from app.services.state_transition import social_proposal_base_digest

T = TypeVar("T", bound=tuple)
AdmissionReason = Literal[
    "admitted", "not_due_or_stale", "duplicate_attempt", "batch_exhausted",
    "empty", "invalid_batch", "budget_denied",
]


@dataclass(frozen=True)
class BatchAdmission:
    reason: AdmissionReason
    questions: int = 0

    @property
    def allowed(self) -> bool:
        return self.reason == "admitted"


def ordered_window(items: Sequence[T], day: int, capacity: int) -> list[T]:
    """Preserve caller priority and existing deterministic day rotation."""
    if not items or capacity <= 0:
        return []
    offset = ((day - 1) * capacity) % len(items)
    return (list(items[offset:]) + list(items[:offset]))[:capacity]


def unique_question_items(*groups: Sequence[T]) -> tuple[list[T], ...]:
    """A normalized provider key must identify exactly one candidate.

    Drop every colliding occurrence before capacity/rotation, rather than
    silently overwriting a question or mapping its answer to a different actor.
    """
    counts = Counter(item[0] for group in groups for item in group)
    return tuple([item for item in group if counts[item[0]] == 1] for group in groups)


def background_jev_attempted(runtime: SessionRuntimeMetadata, turn_index: int) -> bool:
    """A completed or failed background attempt owns this revision's one slot.

    Social reserves before await and records even failed attempts. The
    coordinator awaits social before director selection; player action routing
    is a separate pre-primary budgeted task.
    """
    return any(entry.turn_index == turn_index and entry.task_type in {
        "social_simulation", "director_selection",
    } for entry in runtime.usage_ledger)


class RuntimeScheduler:
    """A single claimed task and a single non-refundable batch attempt slot."""

    def __init__(self, dispatcher: EventDispatcher, state: WorldState, turn_index: int,
                 runtime: SessionRuntimeMetadata):
        self._dispatcher = dispatcher
        self._runtime = runtime
        self._task = dispatcher.claim(state)
        self.batches = 0
        self.attempts = 0
        self.reason: AdmissionReason = "admitted"
        if self._task is None or self._task.turn_index != turn_index:
            self._task = None
            self.reason = "not_due_or_stale"
        elif background_jev_attempted(runtime, turn_index):
            self._task = None
            self.reason = "duplicate_attempt"
        if self._task is None:
            record("schedule", self.reason)

    @property
    def task(self) -> SocialDispatchTask | None:
        return self._task

    def _admission(self, reason: AdmissionReason, count: int = 0) -> BatchAdmission:
        record("schedule", reason, count)
        return BatchAdmission(reason, count)

    def admit_batch(self, state: WorldState, payload: dict[str, Any],
                    questions: dict[str, Any], metadata: dict[str, Any],
                    *, budget_allowed: bool) -> BatchAdmission:
        """Consume admission once, even when empty, invalid, denied or stale."""
        if self.batches >= SOCIAL_LIMITS.batches:
            return self._admission("batch_exhausted")
        self.batches += 1
        task = self._task
        if task is None:
            return self._admission(self.reason)
        if task.base_digest != social_proposal_base_digest(state):
            return self._admission("not_due_or_stale")
        if self.attempts >= SOCIAL_LIMITS.model_calls or background_jev_attempted(self._runtime, task.turn_index):
            return self._admission("duplicate_attempt")
        count = len(questions)
        if not count:
            return self._admission("empty")
        if (count > SOCIAL_LIMITS.questions or list(questions) != list(metadata)
                or any(not 2 <= len(question.get("criteria", {})) <= SOCIAL_LIMITS.choice_options
                       for question in questions.values() if question.get("type") != "recipe")
                or any(question.get("type") == "recipe" and
                       (key != "npc_recipe_proposal" or metadata[key].get("decision_type") != "npc_recipe")
                       for key, question in questions.items())
                or len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
                   > SOCIAL_LIMITS.state_characters
                or sum(meta.get("entity_type") == "faction" for meta in metadata.values())
                   > SOCIAL_LIMITS.faction_questions
                or sum(meta.get("decision_type") == "npc_relationship" for meta in metadata.values())
                   > SOCIAL_LIMITS.relationship_questions):
            return self._admission("invalid_batch", count)
        # Validate the shared port request before reserving an attempted call.
        try:
            prepare_jev_batch(payload, questions)
        except ValueError:
            return self._admission("invalid_batch", count)
        if not budget_allowed:
            return self._admission("budget_denied", count)
        # The sole real call is reserved immediately before await. Failure
        # never refunds this invocation's slot; usage still belongs to consumer.
        self.attempts += 1
        return self._admission("admitted", count)

    def evidence_view(self, state: WorldState) -> WorldState:
        if self._task is None:
            raise ValueError("No eligible social task")
        return self._dispatcher.evidence_view(state, self._task)


@dataclass(frozen=True)
class ScheduledCandidates:
    npc_actions: tuple[NPCActionProposal, ...]
    faction_actions: tuple[FactionActionProposal, ...]
    interactions: tuple[NPCInteractionProposal, ...]
    relationships: tuple[NPCRelationshipChangeProposal, ...]


def schedule_candidates(
    npc_actions: Sequence[NPCActionProposal],
    faction_actions: Sequence[FactionActionProposal],
    interactions: Sequence[NPCInteractionProposal],
    relationships: Sequence[NPCRelationshipChangeProposal],
    *, accepted_state: WorldState | None = None,
) -> ScheduledCandidates:
    """Preserve NPC > faction > interaction precedence and input order.

    Candidate reservations are not accepted facts. Dropped/failed candidates
    do not refill earlier capacity. Relationship judgments are directional
    evidence assessments, not second physical actions by their actor.
    """
    reserved: set[str] = set()
    npc_ids: set[str] = set()
    faction_ids: set[str] = set()
    planned: list[NPCActionProposal] = []
    groups: list[FactionActionProposal] = []
    talks: list[NPCInteractionProposal] = []
    relations: list[NPCRelationshipChangeProposal] = []
    relation_keys: set[tuple[str, str]] = set()
    if accepted_state is not None:
        # Backend-accepted primary actions count as occupied. Story facts and
        # schedule/arrival records do not by themselves consume action slots.
        for event in accepted_state.events:
            if event.turn_index != accepted_state.turn_index or event.event_type not in {
                "npc_action", "npc_interaction", "faction_action", "rule_action",
            }:
                continue
            reserved.update(event.participant_character_ids)
            if event.actor_ref is not None:
                if event.actor_ref.kind == "character":
                    reserved.add(event.actor_ref.id)
                elif event.event_type == "faction_action" and event.actor_ref.kind == "faction":
                    faction_ids.add(event.actor_ref.id)

    for item in npc_actions[:SOCIAL_LIMITS.npc_actions]:
        if item.character_id in reserved or item.id in npc_ids:
            continue
        planned.append(item)
        npc_ids.add(item.id)
        reserved.add(item.character_id)
    group_proposal_ids: set[str] = set()
    for item in faction_actions[:SOCIAL_LIMITS.faction_actions]:
        participants = set(item.actor_character_ids + item.target_character_ids)
        if (not participants or participants & reserved or item.faction_id in faction_ids
                or item.id in group_proposal_ids):
            continue
        groups.append(item)
        reserved.update(participants)
        faction_ids.add(item.faction_id)
        group_proposal_ids.add(item.id)
    interaction_ids: set[str] = set()
    for item in interactions[:SOCIAL_LIMITS.interactions]:
        participants = {item.actor_character_id, item.target_character_id}
        if len(participants) != 2 or participants & reserved or item.id in interaction_ids:
            continue
        talks.append(item)
        reserved.update(participants)
        interaction_ids.add(item.id)
    for item in relationships[:SOCIAL_LIMITS.relationship_changes]:
        key = (item.source_character_id, item.target_character_id)
        if key in relation_keys or key[0] == key[1]:
            continue
        relations.append(item)
        relation_keys.add(key)
    return ScheduledCandidates(tuple(planned), tuple(groups), tuple(talks), tuple(relations))
