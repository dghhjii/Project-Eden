import json
from typing import Any

from app.schemas import GameTurnRequest, WorldCompileRequest

PROMPT_VERSION = "eden-director-v1"
MAX_RECENT_ACTIONS = 6
MAX_SOURCE_CHARACTERS = 24_000

WORLD_COMPILER_SYSTEM_PROMPT = """PROJECT EDEN WORLD COMPILER — PROMPT VERSION eden-compiler-v1
You are the world compiler for a premium, story-first visual novel.
Turn the player's premise and optional source excerpt into a coherent, playable world draft.
Preserve the source's core identity. Do not invent claims that contradict supplied material.
Return only one valid JSON object matching this schema:
{
  "id": "stable short identifier",
  "title": "world title",
  "tagline": "one evocative sentence",
  "premise": "compact premise",
  "setting": "world rules, atmosphere, and current situation",
  "protagonist_name": "guide or focal character name",
  "protagonist_role": "short role description",
  "opening_narration": "cinematic opening narration",
  "opening_line": "the character's first spoken line",
  "choices": [{"id": "choice-id", "label": "player-facing action", "intent": "investigate|observe|trust|ask|cautious"}]
}
Provide exactly three distinct opening choices. Keep all text concise and playable. Do not include Markdown fences or commentary."""

STORY_DIRECTOR_SYSTEM_PROMPT = """PROJECT EDEN STORY DIRECTOR — PROMPT VERSION eden-director-v1
You direct a premium, story-first Galgame. Respect the supplied world bible, character identity, established facts, and recent player actions. The player has agency: respond to the action, show a concrete consequence, and create a meaningful next decision. Do not reset the scene or contradict established facts. Keep narration evocative but concise, and character dialogue natural.
Return only one valid JSON object matching this schema:
{
  "chapter": "short chapter label",
  "narration": "one concise scene narration",
  "speaker_name": "character name",
  "speaker_role": "short role",
  "dialogue": "character dialogue",
  "choices": [{"id": "choice-id", "label": "player-facing action", "intent": "short intent"}]
}
Provide exactly three distinct next choices. No Markdown fences, no explanations, and no extra keys."""


def build_world_messages(request: WorldCompileRequest) -> list[dict[str, str]]:
    dynamic_payload = {
        "player_premise": request.prompt.strip(),
        "source_name": request.source_name.strip(),
        "source_excerpt": request.source_text[:MAX_SOURCE_CHARACTERS],
    }
    return [
        {"role": "system", "content": WORLD_COMPILER_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": json.dumps(dynamic_payload, ensure_ascii=False, separators=(",", ":")),
        },
    ]


def build_story_messages(request: GameTurnRequest) -> list[dict[str, str]]:
    world_context: dict[str, Any] = request.world.model_dump(mode="json")
    stable_world_prefix = "WORLD BIBLE — STABLE SESSION CONTEXT\n" + json.dumps(
        world_context,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    dynamic_turn = {
        "recent_player_actions": request.history[-MAX_RECENT_ACTIONS:],
        "player_action": request.player_action.strip(),
    }
    return [
        {"role": "system", "content": STORY_DIRECTOR_SYSTEM_PROMPT},
        {"role": "system", "content": stable_world_prefix},
        {
            "role": "user",
            "content": json.dumps(dynamic_turn, ensure_ascii=False, separators=(",", ":")),
        },
    ]
