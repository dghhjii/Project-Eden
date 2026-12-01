"""Finite policy for the single existing social batch, not a background loop."""
from dataclasses import dataclass

from app.services.jev_port import MAX_STATE_CHARACTERS


@dataclass(frozen=True)
class SocialRuntimeLimits:
    batches: int = 1
    model_calls: int = 1
    questions: int = 60
    choice_options: int = 20  # existing JEV port ceiling
    faction_questions: int = 30
    relationship_questions: int = 4
    entity_events: int = 2
    npc_actions: int = 4
    faction_actions: int = 2
    interactions: int = 2
    relationship_changes: int = 8
    major_importance: int = 4
    major_cooldown_turns: int = 3
    state_characters: int = MAX_STATE_CHARACTERS


SOCIAL_LIMITS = SocialRuntimeLimits()
