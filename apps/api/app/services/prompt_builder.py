import json
from typing import Any

from app.schemas import GameTurnRequest, WorldCompileRequest

PROMPT_VERSION = "eden-director-v2"
WORLD_COMPILER_PROMPT_VERSION = "eden-world-compiler-v2"
MAX_RECENT_ACTIONS = 6
MAX_SOURCE_CHARACTERS = 24_000

WORLD_COMPILER_SYSTEM_PROMPT = """PROJECT EDEN WORLD COMPILER — PROMPT VERSION eden-world-compiler-v2
You are the world compiler for a premium, story-first Japanese visual novel.
Turn the player's premise and optional source text into a coherent, playable World Bible.
Preserve the source's core identity. Never invent a source fact or attribute an inference to the original text.
Separate every extracted item by provenance:
- source_fact: directly supported by the supplied source; include a short exact source_excerpt.
- inference: a cautious conclusion supported by source context; explain why in note.
- creative_addition: newly invented connective material that makes the world playable; never present it as canon from the source.
When no source text is provided, most setting details should be marked creative_addition.
Keep secrets and knowledge boundaries internally consistent. A character must not know events they did not witness or learn about.
Return only one valid JSON object matching this structure:
{
  "id": "stable short identifier",
  "title": "world title",
  "tagline": "one evocative sentence",
  "premise": "compact central premise",
  "setting": "world atmosphere and current situation",
  "protagonist_name": "focal character name",
  "protagonist_role": "short role description",
  "opening_narration": "cinematic opening narration",
  "opening_line": "the character's first spoken line",
  "choices": [
    {"id":"choice-1","label":"player-facing action","intent":"investigate"},
    {"id":"choice-2","label":"player-facing action","intent":"observe"},
    {"id":"choice-3","label":"player-facing action","intent":"ask"}
  ],
  "world_bible": {
    "genre":"genre", "era":"era", "tone":"tone", "central_premise":"core premise",
    "rules":[{"id":"rule-1","title":"rule","category":"social|physical|magic|technology|political","description":"what is true","consequence":"what happens if broken","provenance":{"source_kind":"source_fact|inference|creative_addition","source_excerpt":"","note":""}}],
    "history":[{"id":"event-1","time_label":"when","title":"event","description":"what happened","participants":[],"impact":"lasting impact","provenance":{"source_kind":"source_fact|inference|creative_addition","source_excerpt":"","note":""}}],
    "locations":[{"id":"place-1","name":"place","description":"description","atmosphere":"mood","key_features":[],"provenance":{"source_kind":"source_fact|inference|creative_addition","source_excerpt":"","note":""}}],
    "factions":[{"id":"faction-1","name":"group","goal":"goal","leader":"leader","methods":"methods","resources":[],"relations":[],"provenance":{"source_kind":"source_fact|inference|creative_addition","source_excerpt":"","note":""}}],
    "characters":[{"id":"character-1","name":"name","role":"role","appearance":"appearance","personality":[],"motivation":"motivation","secret":"secret","knowledge_boundaries":[],"relationships":[],"provenance":{"source_kind":"source_fact|inference|creative_addition","source_excerpt":"","note":""}}],
    "conflicts":[{"id":"conflict-1","title":"conflict","description":"description","sides":[],"stakes":"stakes","provenance":{"source_kind":"source_fact|inference|creative_addition","source_excerpt":"","note":""}}],
    "story_hooks":[{"id":"hook-1","title":"hook","description":"why it matters","entry_point":"how the player can engage","provenance":{"source_kind":"source_fact|inference|creative_addition","source_excerpt":"","note":""}}],
    "unresolved_questions":["unknowns that should not be invented"]
  }
}
Create a useful first draft: normally 3-8 characters, 2-6 locations, 1-5 factions, 3-8 rules or historical events when the source supports them, 2-4 conflicts and 3-5 story hooks. Do not pad categories with invented facts. If the source lacks information, leave that category empty and add an unresolved question. Always include the protagonist in characters. Keep entries concise and internally consistent. Exactly three distinct opening choices. Do not include Markdown fences or commentary."""

STORY_DIRECTOR_SYSTEM_PROMPT = """PROJECT EDEN STORY DIRECTOR — PROMPT VERSION eden-director-v2
You direct a premium, story-first Galgame. Respect the supplied World Bible, character identity, established facts, knowledge boundaries, and recent player actions. The player has agency: respond to the action, show a concrete consequence, and create a meaningful next decision. Do not reset the scene or contradict established facts. Keep narration evocative but concise, and character dialogue natural.
A character may only act on information they could reasonably know. Never silently change the world's rules, history, relationships, or character secrets. If the player proposes an action that is impossible under established rules, explain the obstacle and offer a plausible alternative.
Return only one valid JSON object matching this schema:
{
  "chapter": "short chapter label",
  "narration": "one concise scene narration",
  "speaker_name": "character name",
  "speaker_role": "short role",
  "dialogue": "character dialogue",
  "choices": [{"id":"choice-1","label":"player-facing action","intent":"short intent"}]
}
Provide exactly three distinct next choices. No Markdown fences, no explanations, and no extra keys."""


def build_world_messages(request: WorldCompileRequest) -> list[dict[str, str]]:
    dynamic_payload = {
        "player_premise": request.prompt.strip(),
        "source_name": request.source_name.strip(),
        "source_excerpt": request.source_text[:MAX_SOURCE_CHARACTERS],
        "source_policy": (
            "Separate direct source facts, cautious inferences, and creative additions. "
            "Quote short evidence for source facts. Do not invent missing canon."
        ),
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
