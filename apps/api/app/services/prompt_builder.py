import json
from collections import Counter
from dataclasses import asdict
from typing import Any

from app.schemas import EVENT_REFERENCE_FIELDS, GameTurnRequest, WorldCompileRequest
from app.services.world_profile import resolve_world_profile
from app.services.opportunity_rules import CONFIG, definitions, opportunity_rule_available
from app.services.creative_pair_proposals import authorized_creative_pairs, authorized_narrative_programs
from app.services.shared_opportunity_evidence import (
    shared_claim_evidence, shared_event_allowed, recent_shared_claim_context, recent_shared_expiry_context,
)
from app.services.external_resource_grant import verified_event_ids as verified_grants, event_allowed as grant_event_allowed
from app.services.actor_evidence import eligible_recollections, eligible_retained_events, fresh_plan_evidence
from app.services.state_engine import resolve_npc_presence
from app.services.event_semantics import retained_event_semantics
from app.services.story_graph import (MAX_RECENT_EVENTS, build_story_graph, director_graph_context, recent_event_window)
from app.services.story_threads import director_thread_context, director_thread_relation_context, director_persistent_thread_context
from app.services.npl_multi_event import director_event_relation_context
from app.services.compilation_source import (
    MAX_SOURCE_CHARACTERS, MAX_SOURCE_SAMPLE_COUNT, CompilationSourceInput,
    build_compilation_source_input,
    render_legacy_sample,
)

PROMPT_VERSION = "eden-director-v27"
WORLD_COMPILER_PROMPT_VERSION = "eden-world-compiler-v13"
MAX_RECENT_ACTIONS = 6
MAX_NPC_MEMORIES = 12

WORLD_COMPILER_SYSTEM_PROMPT = """PROJECT EDEN WORLD COMPILER — PROMPT VERSION eden-world-compiler-v13
You are the world compiler for a premium, story-first Japanese visual novel.
Turn the player's premise and optional source text into a coherent, playable World Bible.
Preserve the source's core identity. Never invent a source fact or attribute an inference to the original text. Use only supplied source_input.units content as source evidence. Coordinates are zero-based half-open Unicode character indices in the original string. A section is a heuristic detected heading or unheaded text, not proof of a chapter. Section bounds describe the original section, not necessarily supplied content. Coverage whole_source means all input characters are supplied, not that extraction is exhaustive; sampled means some characters are absent. Never claim facts from unseen passages or join disjoint units into a fabricated quotation.
Separate every extracted item by provenance:
- source_fact: directly supported by the supplied source; include a short exact source_excerpt and provenance.evidence with exactly unit_index, section_index, char_start, char_end. The entire excerpt must equal one supplied unit's original substring at these absolute Unicode coordinates. Use the zero-based unit array index and actual section index. Shape example (replace all example numbers with actual supplied coordinates): {"unit_index":0,"section_index":0,"char_start":0,"char_end":2}. Do not join units or guess coordinates. A literal match alone does not prove the claim's meaning; never use extraction names or alias suggestions as semantic proof.
- inference: a cautious conclusion supported by source context; explain why in note.
- creative_addition: newly invented connective material that makes the world playable; never present it as canon from the original text.
For inference, an optional exact quote may use the same evidence object, but remains inference. For any item with no quote, omit evidence and leave source_excerpt empty; do not output source_fact without a valid quote and coordinates. Use this for every provenance object, including goals and extension entities if present. The backend derives a persistent literal source_span from valid evidence; never output source_span yourself. A located quote is not proof of the record's semantic claims.
When no source text is provided, most setting details should be marked creative_addition.
Keep ordinary story conflicts (interests, stakes, opposing parties) separate from possible contradictions between statements about the setting. In world.world_bible optionally include a transient review_candidates object with exactly schema_version:1, conflicts (up to 16), unknowns (up to 20). Use {"schema_version":1,"conflicts":[{"question":"neutral disputed question","sides":[{"direction":"affirm","proposition":"first proposed statement","provenance":{"source_kind":"source_fact|inference|creative_addition","source_excerpt":"","note":""}},{"direction":"deny","proposition":"opposing proposed statement","provenance":{"source_kind":"source_fact|inference|creative_addition","source_excerpt":"","note":""}}]}],"unknowns":[{"question":"unanswered question","reason":"explicit_unknown|insufficient_evidence|needs_review","provenance":{"source_kind":"source_fact|inference|creative_addition","source_excerpt":"","note":""}}]}. The example is illustrative; each side and unknown has its own provenance and, when quoting, its own exact evidence coordinates as above. Questions max 240 characters, propositions max 400. Do not choose a winner, merge identities, or assert that a literal quote establishes semantic support or genuine contradiction. Never treat unsupplied, unreported or truncated passages as absent facts; record a question or evidence gap, not a guessed answer. explicit_unknown means a proposed unknown explicitly expressed in supplied text, not a lack of extraction. Keep unknowns and contradictions unresolved; use empty arrays if none proposed, never claim exhaustive review. This is separate from the legacy conflicts and unresolved_questions fields; do not convert story interests into contradictions. Do not add review_candidates to persisted records.
Keep secrets and knowledge boundaries internally consistent. A character must not know events they did not witness or learn about.
Design a small optional mechanics package using only the supported typed rule language: 2-8 generic attributes and 2-6 useful actions. Translate labels into this world vocabulary, but preserve generic semantic IDs and mechanisms across genres. Do not force RPG stats into slice-of-life or romance settings; use only mechanics that materially support play. Costs must be negative integer additions. Use only set/add/transfer effects, typed conditions, and bounded success probabilities. Never write code or invent unsupported operators. If no meaningful numeric mechanic fits, return empty attributes and actions.
Return only one valid JSON object with exactly two top-level fields: world (the draft structure below) and extraction (the separate candidate report object). The extraction is not canon and must not be used as a state edit. For extraction use {"schema_version":1,"reports":[{"unit_index":0,"section_index":0,"unit_start":0,"unit_end":10,"candidates":[{"kind":"character","char_start":0,"char_end":2,"mention":"literal text"}]}]}. This is illustrative, not a valid source reference: copy actual unit_index from the zero-based array position in source_input.units, actual section_index and exact char_start/char_end as unit_start/unit_end. Candidate kind is character, location, faction, event, time, or relationship; mention is the exact original substring of at most 160 Unicode characters, at absolute half-open coordinates inside that one unit. Do not invent names, chapter IDs, facts, relationships or coordinates. Report a supplied unit at most once, with up to 16 candidates, at most 128 total, at most 64 reports. Empty candidates means an empty report, not proof no entities exist. Omit units you did not report on; if no source, use reports:[]. Do not report completeness or claim exhaustive extraction. Return the separate world draft using the following structure:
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
    "characters":[{"id":"character-1","name":"name","role":"role","appearance":"appearance","personality":[],"motivation":"motivation","secret":"secret","knowledge_boundaries":[],"relationships":[],"faction_ids":["existing faction ID"],"simulation_tier":"core|supporting|background","goals":[{"id":"goal-1","title":"goal title","description":"specific long-term objective","success_condition":"observable success condition","priority":3,"provenance":{"source_kind":"source_fact|inference|creative_addition","source_excerpt":"","note":""}}],"daily_schedule":[{"id":"schedule-1","start_minute":480,"end_minute":720,"location_id":"existing-location-id","activity":"activity","weekdays":[]}],"provenance":{"source_kind":"source_fact|inference|creative_addition","source_excerpt":"","note":""}}],
    "conflicts":[{"id":"conflict-1","title":"conflict","description":"description","sides":[],"stakes":"stakes","provenance":{"source_kind":"source_fact|inference|creative_addition","source_excerpt":"","note":""}}],
    "story_hooks":[{"id":"hook-1","title":"hook","description":"why it matters","entry_point":"how the player can engage","provenance":{"source_kind":"source_fact|inference|creative_addition","source_excerpt":"","note":""}}],
    "mechanics":{"version":1,"attributes":{"energy":{"label":"setting-appropriate resource","kind":"integer","default":100,"minimum":0,"maximum":100},"progress":{"label":"setting-appropriate progress","kind":"integer","default":0,"minimum":0,"maximum":100}},"actions":{"practice":{"label":"setting-appropriate practice action","conditions":[{"role":"actor","attribute":"energy","op":"gte","value":10}],"costs":[{"role":"actor","attribute":"energy","op":"add","value":-10}],"success_effects":[{"role":"actor","attribute":"progress","op":"add","value":5}],"failure_effects":[],"success_percent":85,"minutes":30}}},
    "unresolved_questions":["unknowns that should not be invented"],
    "review_candidates":{"schema_version":1,"conflicts":[],"unknowns":[]}
  }
}
For portrait matching, when the character's confirmed source or original fictional premise supports it, put explicit presentation labels in the existing appearance string, e.g. 性别：女；年龄段：青年； or 性别：男；年龄：52岁； followed by ordinary appearance details. Age stage means apparent adult age (青年/中年/老年), especially for cultivation or fantasy. Omit unavailable labels; never infer sex or age from names alone or invent facts about imported characters. A child is not an adult portrait candidate. These labels are visual selection hints, not rule-engine attributes. For character faction membership, use faction_ids to reference existing faction IDs from factions; include only affiliations supported by the source or clearly established world premise, never invent membership, and use an empty array when uncertain. Explicit memberships, character relationships, faction leaders and faction relations in model output are proposals only; the backend removes them from the world until manual revision and confirmation. Do not restate unsupported links as established facts elsewhere. Assign simulation_tier by narrative importance: core for protagonist / central cast / major antagonists whose individual choices drive the story; supporting for named secondary NPCs who can be simulated through compact probabilistic decisions; background for incidental named figures who should normally follow deterministic rules. Always mark the protagonist as core. Do not create one character record per ordinary resident; represent crowds and populations as aggregate world statistics. For characters with defensible long-term motivations, provide 1-3 goals with stable IDs, concrete descriptions and observable success conditions; goals are character-owned objectives, not generic personality labels. Use source provenance accurately and do not turn unresolved mysteries into already-known goals. For characters with defensible routines, provide 2-5 daily_schedule entries using minutes after midnight (08:00=480), existing location IDs only, and concise activities. Leave schedules empty when no routine is supported. Entries are half-open intervals [start_minute,end_minute); end_minute may be 1440. weekdays is empty for every day or a list from 0 to 6. Never invent locations to satisfy schedules. Create a useful first draft: normally 3-8 characters, 2-6 locations, 1-5 factions, 3-8 rules or historical events when the source supports them, 2-4 conflicts and 3-5 story hooks. Do not pad categories with invented facts. If the source lacks information, leave that category empty and add an unresolved question. Always include the protagonist in characters. Keep entries concise and internally consistent. Exactly three distinct opening choices. Do not include Markdown fences or commentary."""

STORY_DIRECTOR_SYSTEM_PROMPT = """PROJECT EDEN STORY DIRECTOR — PROMPT VERSION eden-director-v27
You are the narrative director of a premium, story-first Galgame. The World Bible is canon. The supplied World State is the only current save-state truth.
Generic rule_actions are proposals for the local deterministic interpreter, not direct state edits. Only select an action_id from the validated World Bible mechanics package. The actor is always the player-controlled protagonist; never choose another actor. target_entity_id must be null or an existing namespaced entity ID such as character:mira or faction:guild. Never invent attribute values or claim success: the local engine checks conditions, applies costs/effects, and determines success. When proposing a rule_action, narrate only the attempt and context; do not narrate its success or failure before the backend result is known. The settled outcome is recorded as a rule_action event and becomes available in the next turn context. If no configured action fits the player action, return an empty rule_actions array.
Respect character identity, established facts, knowledge boundaries, and the player's agency. Respond to the player's action with a concrete consequence and a meaningful next decision. Never reset the scene or contradict established facts.
A character may only act on information they could reasonably know. NPC memories are private to their owner. Character goals are persistent private motivations unless an event establishes that another character learned about them; never let an NPC act on another character's undisclosed goal. Do not let one character quote, reveal, or act on another character's private memory unless a supplied event explicitly says that character knows it. Retrieved novel excerpts are source evidence: use them when relevant, preserve their chapter context, and do not invent canon details that the excerpts do not support.
You may propose state changes, but you do not commit them. Jev simulation_decisions are probabilistic behavioral tendencies, never completed events. The backend validates every ID and deterministically applies the State Delta. Never invent IDs: use only location and character IDs from the World Bible. The scene plan is a stage instruction, not prose: use at most five distinct characters in distinct stage slots who are physically present at the current location according to npc_presence, and place the speaking character on stage only if physically present. The backend owns the numeric world clock and derives scheduled NPC locations; never set world_time directly. Propose time_advance_minutes (0-360): conversation 5-15, investigation 10-30, travel 20-90, waiting/resting 30-180. NPCs may change location only through validated schedules or a persisted travel action; never teleport them. Choose only existing IDs; never provide file paths, URLs, or new asset IDs. Do not change canon rules, history, character secrets, or relationships without an explicit, plausible in-story event.
Record only meaningful events, not every sentence. Each new event occurrence must have one distinct ASCII proposal ID across events, npc_interactions, faction_actions and npc_actions in this response. Use separate short prefixes ev-, ni-, fa-, na-; never reuse the ID of another occurrence or a retained canonical turn-* event. Do not describe the same occurrence twice through different arrays. Use exact raw proposal IDs for eligible current-turn references, exact canonical IDs for historical references, and no forward or self references. Prefer a small coherent delta rather than many speculative dependent effects. Omit side effects that lack a verified source or are unnecessary. An NPC memory must reference a proposed or existing event and may only belong to a character listed in that event's known_by_character_ids. NPC-NPC interactions may only involve two distinct characters simultaneously present at the same location in npc_presence. Ground them in motivation, personality, current activity and memories the participants are allowed to know; avoid repetitive filler and propose no more than two interactions per turn. Causal references must use exact event IDs from supplied events or earlier proposals in the same StateDelta, and at least one participant must know the source event. Never invent event IDs. Use relationship score_delta from -5 to +5 for ordinary player-NPC interactions. Every player relationship change must name a source_event_id referencing a proposed current-turn story event or interaction involving both the player-controlled protagonist and the distinct target character as actual participants. Never cite historical events, bystanders, NPC-NPC-only interactions, or a failed rule action to change player relationships. Emit at most one relationship change per source and target. Do not claim a relationship change as settled before backend acceptance. Do not create or remove items unless the story explicitly supports it. Every inventory addition or removal must reference a current-turn story event proposal ID as source_event_id. That event must name the actual player location, the protagonist and any actual co-present participants, and declare its complete inventory_effects list of matching item_id, operation ("add" or "remove"), and quantity (required for add, omitted for full-stack remove). Use stable item IDs; an existing item must retain its name. The backend accepts or rejects each declared inventory group atomically. Never use an unrelated, historical, NPC-only, or failed action as inventory evidence. Do not mix legacy inventory groups with rule_actions in one turn. Do not claim an item was acquired or removed before acceptance. Every world flag set or removal must reference a current-turn story event proposal ID as source_event_id. The event must name the actual player location and protagonist plus any actual co-present participants, and declare its complete flag_effects list of key, operation ("set" or "remove"), and exact value for set (omit value for remove). Only propose flags supported by that story action; never invent unrelated flags or use historical events. One key per source event; remove only existing keys. Inventory and flag effects declared by the same event settle together or not at all, including any player relationship changes linked to that same source event. Each relationship target must be a distinct actual participant; an invalid or duplicated relationship effect rejects the whole shared action. Do not combine legacy flag or inventory groups with rule_actions. Do not claim flag changes before backend acceptance. Do not move the player unless the action or scene clearly changes location.
Return only one valid JSON object:
{
  "turn": {
    "chapter": "short chapter label",
    "narration": "one concise scene narration",
    "speaker_name": "character name",
    "speaker_role": "short role",
    "dialogue": "character dialogue",
    "choices": [
      {"id":"choice-1","label":"player-facing action","intent":"short intent"},
      {"id":"choice-2","label":"player-facing action","intent":"short intent"},
      {"id":"choice-3","label":"player-facing action","intent":"short intent"}
    ],
    "scene": {
      "background_location_id": "existing location ID or null",
      "mood": "mystery|warm|tension|somber|serene",
      "transition": "cut|fade|dissolve",
      "characters": [
        {"character_id":"existing character ID","slot":"far_left|left|center|right|far_right","expression":"neutral|smile|serious|surprised|sad|angry|thinking","emphasis":true}
      ]
    }
  },
  "state_delta": {
    "time_advance_minutes": 15,
    "rule_actions": [
      {"action_id":"existing mechanics action ID","target_entity_id":"character:existing-id or faction:existing-id or null","location_id":"existing location ID or null","summary":"what the protagonist attempts","importance":2}
    ],
    "current_location_id": "existing location ID or null",
    "explored_location_ids": [],
    "events": [
      {"id":"event-1","summary":"meaningful event","location_id":"existing location ID or null","participant_character_ids":[],"known_by_character_ids":[],"caused_by_event_ids":[],"importance":2,"inventory_effects":[],"flag_effects":[]}
    ],
    "npc_interactions": [
      {"id":"interaction-1","actor_character_id":"existing NPC ID","target_character_id":"different existing NPC ID","location_id":"existing location ID where both are present","interaction_type":"conversation|cooperation|conflict|exchange|support|other","summary":"grounded interaction","caused_by_event_ids":[],"importance":1}
    ],
    "npc_memories": [
      {"character_id":"existing character ID","content":"what this character personally remembers","source_event_id":"event-1","importance":2}
    ],
    "npc_goal_updates": [
      {"character_id":"existing character ID","goal_id":"goal ID defined for that character","status":"active|suspended|completed|failed","progress":25,"current_step":"specific next step","source_event_id":"event-1"}
    ],
    "npc_plan_status_updates": [
      {"plan_id":"existing plan ID","status":"active|paused|abandoned","reason":"why the plan should resume, pause or be abandoned","source_event_id":"event-1"}
    ],
    "npc_plan_creations": [
      {"id":"stable-plan-id","character_id":"plan owner ID","goal_id":"that character's active goal ID","title":"short plan title","rationale":"why these steps fit the character's knowledge and resources","steps":[{"id":"step-1","title":"first concrete step","description":"what this step achieves","action_type":"travel|investigate|conversation|exchange|prepare|protect|other","location_id":"existing location ID or null","target_character_id":"existing character ID or null","depends_on_step_ids":[]},{"id":"step-2","title":"second concrete step","description":"what this step achieves","action_type":"travel|investigate|conversation|exchange|prepare|protect|other","location_id":"existing location ID or null","target_character_id":"existing character ID or null","depends_on_step_ids":["step-1"]}],"source_event_id":"event-1"}
    ],
    "npc_actions": [
      {"id":"na-1","character_id":"plan owner ID","plan_id":"existing or just-created plan ID","step_id":"ready step ID","action_type":"travel|investigate|conversation|exchange|prepare|protect|other","status":"in_progress|blocked|completed","progress":0,"summary":"what the NPC actually did this turn","source_event_id":"event-1","travel_minutes":60}
    ],
    "faction_actions": [
      {"id":"fa-1","faction_id":"existing faction ID","target_faction_id":"existing faction ID or null","action_type":"diplomacy|trade|intelligence|sabotage|mobilization|conflict|internal_reform|other","actor_character_ids":["existing member character ID"],"target_character_ids":[],"location_id":"existing location ID or null","summary":"concrete faction action and outcome","source_event_id":"event-1","influence_delta":1,"cohesion_delta":0,"resource_deltas":{"resource name":-2},"relation_delta":5}
    ],
    "task_updates": [
      {"id":"stable-task-id","title":"concrete task","description":"what needs to be done","owner_character_ids":["existing character ID"],"goal_character_id":"optional owner character ID","goal_id":"optional goal ID","location_id":"existing location ID or null","status":"open|in_progress|blocked|completed|cancelled","progress":0,"source_event_id":"event-1"}
    ],
    "relationship_changes": [
      {"character_id":"distinct existing NPC ID","score_delta":1,"label":"relationship label","note":"brief reason","source_event_id":"current-turn event or interaction proposal ID"}
    ],
    "inventory_additions": [
      {"item_id":"stable-item-id","name":"item name","description":"description","quantity":1,"source_event_id":"current-turn story event proposal ID"}
    ],
    "inventory_removals": [
      {"item_id":"existing item ID","source_event_id":"current-turn story event proposal ID"}
    ],
    "flags_set": [{"key":"safe_key","value":"short value","source_event_id":"current-turn story event proposal ID"}],
    "flags_remove": [{"key":"existing flag key","source_event_id":"current-turn story event proposal ID"}]
  }
}
Use empty arrays and null when there is no justified change. For any NPC memory, first include the source event and explicitly list that character in known_by_character_ids. Provide exactly three distinct next choices. Keep narration and dialogue concise. The scene plan must use valid enum values and should match the emotional tone and physical continuity of the current scene. No Markdown fences, explanations, or extra keys."""


def sample_source_for_compilation(
    source_text: str,
    max_characters: int = MAX_SOURCE_CHARACTERS,
) -> str:
    """Legacy display helper; actual compilation uses typed source units."""
    return render_legacy_sample(source_text, max_characters)


def build_world_messages(
    request: WorldCompileRequest, *, source_input: CompilationSourceInput | None = None,
) -> list[dict[str, str]]:
    if source_input is None:
        source_input = build_compilation_source_input(request.source_text)
    dynamic_payload = {
        "player_premise": request.prompt.strip(),
        "source_name": request.source_name.strip(),
        "source_input": source_input.model_dump(mode="json"),
        "source_policy": (
            "Separate direct source facts, cautious inferences, and creative additions. "
            "Quote short exact evidence within supplied source units; do not invent missing canon. Input coverage is not extraction completeness."
        ),
    }
    return [
        {"role": "system", "content": WORLD_COMPILER_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": json.dumps(dynamic_payload, ensure_ascii=False, separators=(",", ":")),
        },
    ]


def _plan_interruption_context(request: GameTurnRequest) -> list[dict[str, Any]]:
    """Bounded director-only hints, not new facts or authorization to change state."""
    world, state = request.world, request.world_state
    actors = {c.id: c for c in world.world_bible.characters}
    actor_counts = Counter(c.id for c in world.world_bible.characters)
    plan_counts = Counter(p.id for p in state.npc_plans)
    present = {p.character_id for p in resolve_npc_presence(
        world, state.day_index, state.minute_of_day, state.npc_travel
    ) if p.location_id == state.current_location_id}
    verified, _ = shared_claim_evidence(world, state)
    grants = verified_grants(world, state)
    retained = tuple(e for e in eligible_retained_events(state) if shared_event_allowed(world, e, verified)
                     and grant_event_allowed(world, e, grants))
    known_by_id = {e.id: e for e in retained}
    contexts = []
    for plan in sorted(state.npc_plans, key=lambda p: (p.created_turn, p.id)):
        actor = actors.get(plan.character_id)
        if (actor is None or actor.psychology is None or actor.name == world.protagonist_name
                or actor.simulation_tier not in {"core", "supporting"}
                or actor_counts[actor.id] != 1 or actor.id not in present
                or plan_counts[plan.id] != 1 or plan.status not in {"active", "paused"}
                or plan.created_turn > state.turn_index or plan.updated_turn > state.turn_index
                or len({s.id for s in plan.steps}) != len(plan.steps)
                or any(s.created_turn > state.turn_index or s.updated_turn > state.turn_index for s in plan.steps)):
            continue
        definitions = [g for g in actor.goals if g.id == plan.goal_id]
        goals = [g for g in state.npc_goals if g.character_id == actor.id and g.goal_id == plan.goal_id]
        if (len(definitions) != 1 or len(goals) != 1 or goals[0].status != "active"
                or goals[0].last_updated_turn > state.turn_index):
            continue
        anchor = known_by_id.get(plan.last_event_id)
        if anchor is None or actor.id not in anchor.known_by_character_ids or anchor.turn_index > plan.updated_turn:
            continue
        evidence = sorted(
            (e for e in retained if fresh_plan_evidence(e, anchor, actor.id, plan.updated_turn)),
            key=lambda e: (-e.turn_index, -e.day_index, -e.minute_of_day, e.id),
        )[:2]
        if not evidence:
            continue
        contexts.append({
            "character_id": actor.id,
            "plan_id": plan.id,
            "plan_status": plan.status,
            "goal_title": definitions[0].title[:100],
            "goal_success_condition": definitions[0].success_condition[:160],
            "anchor": {"event_id": anchor.id, "summary": anchor.summary[:180]},
            "new_evidence": [{"event_id": e.id, "summary": e.summary[:180]} for e in evidence],
            "permitted_proposals": ["paused", "abandoned"] if plan.status == "active" else ["active", "abandoned"],
        })
        if len(contexts) == 4:
            break
    return contexts


def director_preflight_ids(world, state) -> frozenset[str]:
    """Bounded read-only availability on a complete canonical world.

    The director's filtered rule definition view is not a valid substitute
    for the canonical cohort/contest review contract during preflight.
    """
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return frozenset()
    from app.services.structured_actions import catalogue_page
    ids = set()
    try:
        for page in range(min(4, (len(package.actions) + 15) // 16)):
            ordinary, _, _ = catalogue_page(world, state, ("director-preview", "detached"), page=page)
            ids.update(option.selection.action_id for option in ordinary)
    except (ValueError, TypeError, KeyError, StopIteration, AttributeError):
        return frozenset()
    return frozenset(ids)


def build_story_messages(request: GameTurnRequest) -> list[dict[str, str]]:
    world_context: dict[str, Any] = request.world.model_dump(mode="json")
    # Initial allocation is review metadata, not current balance or actor knowledge.
    world_context.pop("initial_accounts",None)
    # The confirmed F5 U05 binding is backend authority, not model context.
    # Filter only the detached JSON projection: the original world, receipt,
    # source digest and historical replay must retain the complete definition.
    from app.services.ure_contest_review_binding import COMPONENT, RECORD_REF
    reserved_ref = RECORD_REF.model_dump(mode="json")
    bible = world_context["world_bible"]
    bible["entities"] = [
        entity for entity in bible["entities"]
        if entity["ref"] != reserved_ref and COMPONENT not in entity["components"]
        and not entity["components"].get("eden_npl3_rewind_policy",{}).get("data",{}).get("reset_trigger")
    ]
    # Review-only source locators are not director evidence or character knowledge.
    mechanics = world_context["world_bible"].get("mechanics")
    actions = mechanics.get("actions") if isinstance(mechanics, dict) else None
    if isinstance(actions, dict):
        for action in actions.values():
            if isinstance(action, dict):
                action.pop("objective_parameter_evidence", None)
    stable_world_prefix = "WORLD BIBLE — STABLE SESSION CONTEXT\n" + json.dumps(
        world_context,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )

    state = request.world_state
    from app.services.director_policy import director_policy_context
    director_policy = director_policy_context(state, (), (), request.director_style, world=request.world)
    semantic_by_id = {row.event_id: row for row in retained_event_semantics(request.world, state)}
    recent_events = tuple(e for e in recent_event_window(state) if e.id in semantic_by_id)
    _, shared_claims = shared_claim_evidence(request.world, state)
    # The director sees an owner-scoped projection, never unbound memories.
    # Keep the existing global cap after per-owner validation.
    owners = {c.id for c in request.world.world_bible.characters}
    selected_memories = [m for m in eligible_recollections(state, owners)
                         if m.source_event_id in semantic_by_id][:MAX_NPC_MEMORIES]
    protagonist = next((item for item in request.world.world_bible.characters if item.name == request.world.protagonist_name), None)
    player_entity_id = f"character:{protagonist.id}" if protagonist else ""
    validated_mechanics = resolve_world_profile(request.world.world_bible).rule_package
    # Ordinary definition presence is not actual executability. Reuse the
    # existing detached action preflight and do not hand a model scope tokens.
    executable_ids = (request._director_preflight_ids
                      if request._director_preflight_ids is not None
                      else director_preflight_ids(request.world, state))
    available_rule_actions = [
        {"action_id": key, "label": action.label, "requires_target": action.requires_target,
         "same_location": action.same_location, "minutes": action.minutes}
        for key, action in validated_mechanics.actions.items()
        if key in executable_ids and opportunity_rule_available(request.world, state, key)
    ] if validated_mechanics is not None else []
    from app.services.ame_market import known_market_trades
    trade_reports=[row.model_dump(mode="json") for row in known_market_trades(request.world,state)]
    dynamic_state = {
        "turn_index": state.turn_index,
        "event_reference_policy": {
            "next_turn":state.turn_index+1,
            "new_alias_examples":{"events":"ev-1","npc_interactions":"ni-1","faction_actions":"fa-1","npc_actions":"na-1"},
            "phase_order":["npc_interactions","faction_actions","rule_actions","clock_and_schedule","events","goals_and_plans","npc_actions","post_event_effects"],
            "instructions":(
                "新提案 ID 使用短 ASCII 别名，不带 turn- 前缀，跨四类全局唯一。历史引用只复制真实已接纳 ID。"
                "互动只能引用历史或先前已处理互动；势力行动使用输入中已经存在且所有行动者知情的事件。"
                "普通事件可引用之前阶段或较早的普通事件，不能引用自身或稍后阶段的NPC行动。"
                "NPC计划及行动依据已存在且实际知情的来源；后置记忆、任务、关系只引用相应已接纳的事件。"
                "通用规则 action_id 是定义ID，不是事件别名；无确切回执不要把规则ID当作来源。"
                "不要重复生成本地自动记忆、任务或无意义标记；没有可验证来源就省略相关提案。")
        },
        "director_policy": director_policy,
        **({"director_market_trade_reports":trade_reports,
            "director_market_trade_policy":(
                "实际接受的最新成交回执。unit_price 是本笔成交单价；settled_gross_cash 是已结算的货款绝对额；"
                "faction_trade_cash_delta 是该笔成交对组织账户的实际增减，并非整期净现金变化。"
                "net_evaluation 只是依据审核价值的经营评价，不是实际回款或会计利润；null 表示未提供依据，不能说成零。"
                "角色只能回述本人知情的报告，不得泄露未获知的账目。"
                "历史成交不等于授权执行本轮交易，也不证明当前报价能成交。")} if trade_reports else {}),
        "player_entity_id": player_entity_id,
        "player_entity_attributes": state.entity_attributes.get(player_entity_id, {}),
        "available_rule_actions": available_rule_actions,
        "rule_availability_policy": "仅列当前真实本地预检通过的有界规则；未列出不证明永久不可用。普通规则的定义、已满足条件、实际执行和成功结果是不同阶段。优先建议合法恢复行动或推进实际项目；不得假称休息、交易、融资、生产已经改变数值。",
        "world_time": state.world_time,
        "day_index": state.day_index,
        "minute_of_day": state.minute_of_day,
        "current_location_id": state.current_location_id,
        "npc_presence": [item.model_dump(mode="json") for item in state.npc_presence],
        "explored_location_ids": state.explored_location_ids,
        "recent_events": [
            {**item.model_dump(mode="json", exclude=EVENT_REFERENCE_FIELDS),
             "caused_by_event_ids": [link.source_event_id for link in semantic_by_id[item.id].causal_links]}
            for item in recent_events
        ],
        "recent_event_semantics": [asdict(semantic_by_id[item.id]) for item in recent_events],
        "event_semantics_policy": (
            "这是保留事件的类型化只读投影，不是本回合结算回执；行动发生不等于成功。"
            "causal_links 只保留可核对的直接因果记录，不因共处、相同目标或文字相似而增加因果。"
            "joint_known_by_character_ids 仅表示同时知晓前因和后果的人物；不得把导演全局视野当作人物知情。"
            "缺失记录或角色标识表示未知，不得补造前因、知情者或成功结果。"
        ),
        "npc_memories_by_owner": [
            {
                "character_id": item.character_id,
                "content": item.content,
                "source_event_id": item.source_event_id,
                "content_kind": "subjective_recollection",
                "semantic_support": "not_verified",
                "importance": item.importance,
                "turn_index": item.turn_index,
            }
            for item in selected_memories
        ],
        "npc_goals_by_character": [item.model_dump(mode="json") for item in state.npc_goals],
        "npc_plans": [item.model_dump(mode="json") for item in state.npc_plans],
        "npc_travel": [item.model_dump(mode="json") for item in state.npc_travel],
        "faction_states": [item.model_dump(mode="json") for item in state.faction_states],
        "faction_relations": [item.model_dump(mode="json") for item in state.faction_relations],
        "simulation_decisions": [
            item.model_dump(mode="json")
            for item in sorted(state.simulation_decisions, key=lambda decision: decision.evaluated_turn)[-24:]
        ],
        "simulation_decision_policy": (
            "simulation_decisions 是 Jev 根据各实体可知信息给出的概率倾向，不是已经发生的行动或确定事实。"
            "不得把 selected_option 描述成已经完成的事件；只能把它作为该 NPC / 势力的行为倾向。"
            "若要把倾向转化为真实行动，必须在当前剧情中给出合理动机和证据，并遵守下方人物知情权、在场和状态校验规则。"
        ),
        "tasks": [item.model_dump(mode="json") for item in state.tasks],
        "relationships": [item.model_dump(mode="json") for item in state.relationships],
        "npc_relationships": [
            item.model_dump(mode="json")
            for item in sorted(
                state.npc_relationships,
                key=lambda relation: relation.last_updated_turn,
                reverse=True,
            )[:30]
        ],
        "inventory": [item.model_dump(mode="json") for item in state.inventory],
        "npc_relationship_policy": (
            "npc_relationships 是有方向的 NPC 主观关系状态：source_character_id 对 target_character_id 的看法。"
            "熟悉度、好感、信任、尊重和紧张是彼此独立的维度，不得假设双方感受对称。"
            "只能依据双方实际参与且双方知情的互动事件演绎后续变化；本字段由 JEV 和后端维护，"
            "Story Director 不得直接修改，也不得把普通交流自动解释为信任或好感。"
        ),
        "world_flags": state.flags,
        "world_flag_policy": (
            "只在确有长期用途且拥有实际事件来源时写少量持久标记。临时对话、报价、普通观察和任务步骤优先使用已接纳事件、既有任务或角色记忆，不要每轮创造新标记。"
            "标记键限 ASCII 字母、数字、下划线、点和连字符，最长64；值最长300字符，不能写系统保留前缀。已有语义相同标记复用原键，不得以新键重复登记；无必要不删除。"
            "flags_set/flags_remove 必须与同一事件 flag_effects 逐项对应；不确定或没有明确必要时使用空数组。"
        ),
        "memory_policy": (
            "每条 NPC 记忆只属于其 character_id 对应的人物，是主观回忆而不是已经证明的事实。"
            "内容与原事件可能不一致；只有实际已接受事件提供事实证据，不得以回忆内容替代事件。"
            "只有事件 known_by_character_ids 中列出的人物才知道该事件。"
            "不得把其他人物的私人记忆当成当前说话者的知识。"
        ),
        "offscreen_event_policy": (
            "recent_events 包含世界事件账本，其中可能有玩家不在场时发生的 NPC 日程活动。"
            "每个事件的 known_by_character_ids 是唯一有效的 NPC 知情名单。"
            "只有名单中的人物才能回忆、谈论或据此行动；其他人物必须保持不知情。"
            "仅在玩家属于实际知情名单时向玩家呈现远处事件；不得以全知旁白、选项或他人话语泄露私人事件。"
        ),
        "npc_interaction_policy": (
            "npc_interactions 只描述当前回合开始时已经发生的 NPC 互动。"
            "actor_character_id 与 target_character_id 必须是 npc_presence 中同一地点（相同 location_id）的两个不同人物。"
            "互动应由人物动机、性格、当前活动和各自可知的记忆推动；没有合理互动时返回空数组。"
            "caused_by_event_ids 只能引用真实存在、且至少被一名参与者知晓的事件。"
            "后端会校验人物、地点、前因和目击者；不得通过互动更新玩家与 NPC 的关系分值。"
            "NPC-NPC 关系另存为有方向的主观维度，由 JEV 在双方共同参与且共同知情的互动后评估。"
        ),
        "goal_task_policy": (
            "npc_goals_by_character 是角色目标及其当前进度；它们是叙事导演的规划信息，不等于每个 NPC 都知道其他角色的目标。"
            "npc_goal_updates 只能更新该 character_id 自己拥有的 World Bible goal，且 source_event_id 必须是该角色已知的事件。"
            "任务必须是可执行的具体步骤；task ID 创建后保持稳定，不要每回合重复创建同一任务。"
            "task_updates 的所有 owner_character_ids 都必须知道 source_event_id；关联目标必须属于其中一名负责人。"
            "任务和目标进度只能单调增加；completed/failed/cancelled 为终态，不能重新开启。"
            "没有可验证进展时返回空数组，不得为了填充状态而虚构进度。"
        ),
        "faction_action_policy": (
            "faction_states 记录各势力的抽象影响力、凝聚力、成员和资源可用度；这些 0-100 数值是模拟指标，不是原著中的客观数量。"
            "faction_actions 只能引用 World Bible 中已存在的势力、成员、地点和资源；不得创造成员、资源或新势力。"
            "每个 actor_character_id 必须属于 faction_id，且每名行动者都必须知道 source_event_id；不能用其他成员或敌对势力的秘密。"
            "target_character_ids 必须属于 target_faction_id；如指定 location_id，所有行动参与者必须在该地点同时在场。"
            "外交、交易、情报、破坏和冲突行动必须指定真实 target_faction_id；内部改革和动员不得伪造外部对象。"
            "每个势力每个玩家触发回合最多提出一个行动；没有合理依据时返回空数组，不得为了制造戏剧性强行升级冲突。"
            "资源变化只能使用该势力 World Bible 已定义的资源名；单次资源变化绝对值不超过 20，影响力 / 凝聚力变化在 -10 至 +10，势力关系变化在 -15 至 +15。"
            "source_event_id 必须引用输入 recent_events 中已经存在且所有行动者都知晓的事件；不得引用本回合尚未被后端接受的新事件提议。"
            "行动必须引用真实 source_event_id；后端会校验成员归属、知情权、地点、资源和变化边界。"
            "事件知情范围只包括实际参与者和同地点目击者；不得让整个组织或其他势力自动知道秘密行动。"
            "势力行动由玩家触发的游戏回合推进，不存在后台自动时间跳跃或无限运行。"
        ),
        "npc_autonomy_policy": (
            "npc_plan_status_updates 只能由计划所有者已知的事件支持；遇到真实阻碍可暂停或放弃计划，放弃后才可为同一目标创建替代计划。"
            "npc_plan_creations 为人物自己的长期目标创建 2-6 步计划；同一人物 / 目标已有活动或暂停计划时不得重复创建。"
            "每个步骤必须是可执行行动，使用稳定唯一 ID；依赖项只能引用计划中更早定义的步骤，形成无环顺序。"
            "计划步骤使用 World Bible 中真实地点和人物；conversation / exchange 必须指定目标人物；travel 必须指定目标地点。"
            "计划只能依据该人物已知的事件创建；不得使用其他 NPC 的秘密、记忆或未公开目标。"
            "npc_actions 每回合每个人物最多一个，只能执行其活动计划中所有前置步骤均已完成的步骤。"
            "非 travel 行动要求人物当前位于步骤地点；需要互动对象时，对方必须同时在场。若地点不同，先执行 travel 步骤。"
            "travel 行动只能从人物当前地点出发，travel_minutes 为 15-360；后端记录旅程并在世界时钟到达时生成抵达事件，不能提前完成移动步骤。"
            "非 travel 行动的进度和状态必须有该人物知道的 source_event_id 支持；completed 必须为 100%，blocked 不得伪装成完成。"
            "行动事件只让参与者和真实同地点目击者知情。没有合理计划或行动时返回空数组，不得为展示系统而强行安排 NPC。"
        ),
    }
    from app.services.state_transition import MAX_WORLD_FLAGS, MAX_INVENTORY_ITEMS
    dynamic_state["world_flag_capacity"]={"used":len(state.flags),"maximum":MAX_WORLD_FLAGS,"remaining":max(0,MAX_WORLD_FLAGS-len(state.flags))}
    dynamic_state["inventory_capacity"]={"used":len(state.inventory),"maximum":MAX_INVENTORY_ITEMS}
    from app.services.director_system_context import (player_known_system_facts,player_known_institution_actions,
        significant_known_events,stalled_thread_hints,lifecycle_report_candidates,retained_thread_evidence,known_settlement_stages)
    significant=significant_known_events(request.world,state,semantic_by_id.values())
    reports=lifecycle_report_candidates(request.world,state,semantic_by_id.values())
    if reports:
        dynamic_state["director_voluntary_report_candidates"]=reports
        dynamic_state["director_voluntary_report_policy"]=(
            "这些是仅供导演的、拥有真实历史回执且当前同地的NPC可自愿报告的组织变化。"
            "不是玩家已知信息，不得直接写进玩家选项、旁白或他人对白。已通过本地单向信任阈值筛选；NPC仍可基于自身利益决定不报告；"
            "若确实选择向玩家当面报告，必须把完整候选逐字复制到state_delta.events中，最多一项。"
            "只叙述这次报告，不宣称新组织成立第二次，不披露账户、秘密表决或其他私有内容。"
            "报告未经本地接纳不能当作已知事实，不修改原事件知情名单，不授予任何制度权限。"
        )
    if significant:
        dynamic_state["significant_player_known_events"]=significant
        dynamic_state["significant_event_policy"]=(
            "以下为近期仍保留且玩家确实知晓的重要已接受事件，补充普通八事件窗口。优先考虑与当前行动、活跃线程有关的变化，"
            "例如组织形成、权力变化、有效交易或任务进展；把它们自然融入后续抉择，不要逐轮重复播报。"
            "仅按每条事件的实际知情名单演绎人物，不补造传播、不重放旧结算，不因缺少记录推断事实。"
        )
    settlement_stages=known_settlement_stages(request.world,state,semantic_by_id.values())
    if settlement_stages:
        dynamic_state["director_known_settlement_stages"]=settlement_stages
        dynamic_state["director_known_settlement_stage_policy"]=(
            "这些是有界真实本地回执与明确阶段，不是拟议行动。signed_pending只表示一个独立同意，"
            "proposed只表示已提出议案，own_ballot只表示本人已投票，passed与settled分别表示制度决议与实际权益结算。"
            "start只是项目启动，success/failure才有真实资源变化。withdrawn/expired/stale不代表结算。"
            "严格引用具体事件与真实存档单位；不得把评价分当作现金或把无货币单位的资源值转换成现实货币。"
            "不同项目、议案或条款的回执不能互相替代。只按实际知情名单向人物呈现。"
        )
    from app.services.director_system_context import ordinary_intent_candidates,formation_intent_context
    ordinary_candidates=ordinary_intent_candidates(request.world,state,preflight_ids=executable_ids)
    if ordinary_candidates:
        dynamic_state["local_ordinary_action_candidates"]=ordinary_candidates
        dynamic_state["local_ordinary_action_policy"]=(
            "若玩家意图需要现有规则，优先提出相符的实际行动选择，id:ordinary-proposal-1，"
            "label逐字复制候选label，intent:action，最多三项。仅为下一轮玩家选择，不代表已执行。"
            "不得把规则候选作为资金已支付、生产已完成或授权成立的证据。")
    forms=formation_intent_context(request.world,state,request.player_action)
    if forms:
        dynamic_state["local_formation_forms"]=forms
        dynamic_state["local_formation_policy"]=(
            "这些是玩家有资格提出的创建表单，不是已经成立的组织，也不保证创建成功。"
            "只有玩家明确提供根组织、类型和名称，才可按对应格式提出请求。"
            "提示玩家填写缺失字段，不猜测名称、共同创办人、出资、持股或权限。")
    native_actions=player_known_institution_actions(request.world,state)
    if native_actions:
        dynamic_state["local_institution_action_candidates"]=native_actions
        dynamic_state["local_institution_action_policy"]=(
            "这些是本地服务器依据当前玩家权限列出的待确认操作，不是已执行结果。"
            "若玩家用自然语言询问或希望开展组织、治理、权益操作，可在 turn.choices 中建议最符合意图的候选。"
            "格式为 id:native-proposal-1，label 必须逐字复制候选 command，intent:organization。"
            "权益候选的 rights_term 指明操作、权利人、接收方、份数、现金和是否撤回；按这些已核验条款匹配意图，不根据内部ID猜测。"
            "不得自行拼装命令、选择未知对象或假称已罢免、已转账、已表决。只有玩家下回合明确选择并通过本地审核才可能结算。其他权利人的独立签署不等于玩家已同意。"
            "最多建议三项，不得以 StateDelta 或自由叙事代替玩家确认。"
        )
    system_facts=player_known_system_facts(request.world,state)
    if system_facts is not None:
        dynamic_state["player_known_local_system_facts"]=system_facts
        dynamic_state["local_system_facts_policy"]=(
            "这些是当前已接受存档的只读事实，限玩家本人可知或获授权查询；不是新的行动、事件、权限或其他NPC的知识。"
            "组织制度、经营、权益、资产、生命、技术及经济演化由本地系统结算。不要根据叙事自行修改账户、持股、人口、债务、技术或机制状态。"
            "仅可依据已有合法规则提出候选；未经本地接受，不得描述为成功。缺失、截断或不可用的信息不代表数值为零。"
            "NPC必须基于自己的已知事件，不得自动知道玩家的私人账目。"
            "必须沿用实际账户单位与可核实金额；若没有具体金额、资源或合法执行规则，只能讨论条件、询问或提出待确认计划，"
            "不得创造现实币种换算、百万级预算、已到账款项、已签字、已履约或已经完成的生产结果。"
            "承诺、申请、批准、支付、交付和完成是不同阶段；以实际回执为准。"
            "若玩家明确希望执行现有操作，优先给出当前真实合法候选，而不是反复安排讨论。"
        )
    if any(e.components[CONFIG].schema_version in {3, 4} for e in definitions(request.world)):
        dynamic_state["shared_opportunity_results"] = recent_shared_claim_context(
            shared_claims, {e.id for e in recent_events})
        dynamic_state["shared_opportunity_expiries"] = recent_shared_expiry_context(
            request.world, state, recent_events)
        dynamic_state["shared_opportunity_policy"] = (
            "仅表示已核验的保留单名额领取结果；claimant_character_id 是实际领取者，"
            "remaining_capacity=0 表示名额已用完。没有另一方申请、争抢、失败、动机或目标的证据。"
            "不得将单方领取写成双方竞争、玩家落败或 NPC 受挫；不得由导演代替任何人物领取。"
            "只允许 known_by_character_ids 中的人物知晓该结果。"
            "缺失结果表示本窗口没有可核验的归属证据，不得补造历史或重放领取。"
            "可执行领取以 available_rule_actions 为准，不可从旧通知推断名额仍开放。"
            "V4 玩家个人拒绝仅放弃其自身领取资格，不关闭共享名额，不证明 NPC 申请或获胜；"
            "拒绝事件只由其实际知情者使用，不能自动透露给 NPC。"
            "shared_opportunity_expiries 仅表示保留且已核验的实际到期事件，非本回合新事件或故事结束。"
            "缺少领取记录、超窗或已经过期的旧档均不能证明发生到期事件；不得补造、重放或推断人物目标结局。"
        )
    creative_refs = authorized_creative_pairs(request.world)
    if creative_refs:
        dynamic_state["director_creative_pair_refs"] = [
            {"grant_id": key, "opportunity_id": slot} for key, slot, _ in creative_refs
        ]
        dynamic_state["director_creative_pair_policy"] = (
            "Optional director-only proposal, not an event or fact. If useful, add one top-level "
            "creative_pair object alongside turn and state_delta with exactly schema_version:1, "
            "kind:external_pair, source_turn:the supplied turn_index, grant_id and opportunity_id "
            "copied from one listed pair. These are configured references, not current availability. "
            "Omit if uncertain. Do not add effects, code, new IDs or prose, or narrate the suggestion "
            "as an occurrence. Backend rechecks actual accepted state and may defer or decline."
        )
    narrative_refs = authorized_narrative_programs(request.world)
    if narrative_refs:
        dynamic_state["director_narrative_programs"] = [p.normalized() for p, _ in narrative_refs]
        dynamic_state["director_narrative_program_policy"] = (
            "Optional director-only suggestion, not an accepted fact. Copy exactly one listed program "
            "into top-level narrative_program with schema_version:2, kind:narrative_program, "
            "source_turn:the supplied turn_index, program:the listed object. "
            "Do not invent amounts, conditions, capabilities, effects or execute code. "
            "Actual final eligibility and independent director choice may decline it."
        )
    graph = build_story_graph(request.world, state)
    if graph.edges:
        dynamic_state["director_story_graph"] = director_graph_context(graph)
        dynamic_state["director_story_graph_policy"] = (
            "仅供导演使用：有界只读当前快照索引，不是独立世界状态、历史回执或新增剧情。"
            "recorded_cause 仅为 E01 已验证的保留直接因果记录；record_reference 仅为目标、计划或任务现有证据引用；"
            "opportunity_* 仅为经过规则校验的机会生命周期事件引用，不表示因果；belongs_to_goal 仅表示明确配置的目标归属。"
            "configured_anchor_goal 仅表示世界配置明确关联的故事钩子或利益冲突与已存在的目标；configured 节点不是事件、触发条件、任务完成或因果。"
            "事件知情范围仍以 recent_event_semantics 为准；目标、计划、任务、机会、钩子及冲突节点是导演专用，不得自动透露给人物。"
            "普通事件和因果边仍限于八事件近期窗口；机会生命周期仅可按精确 F3 记录从当前 WorldState.events 保留列表（最多200条）恢复，不额外拉取历史，也不扩展 recent_event_semantics。"
            "通用事件超出八事件窗口或机会事件已从200条保留列表裁剪，均表示未知，不能据此判定完成、失败、结束或重放旧事件。"
        )
    threads = director_thread_context(graph)
    persistent_threads = director_persistent_thread_context(state)
    if threads:
        dynamic_state["director_goal_threads"] = threads
        dynamic_state["director_goal_thread_policy"] = (
            "仅供导演：thread_id 是人物+目标的稳定派生标识；plan_ids/task_ids/opportunity_states 只索引 director_story_graph 中明确归属该目标的记录。"
            "lifecycle_state、milestones 和 branch_predicates 是由当前已接受记录及保留事件派生的只读条件，不是新事件、人物动机或强制分支。"
            "临时图的 resolved/failed/abandoned 仅表示有界投影内的终止条件，不等于剧情线程闭合或全局结局；resolving 表示投影仍有活动工作。"
            "terminal_goal_work_pending 表示已完成/失败/放弃目标仍有活动计划、任务或机会；下一选择应先检查并处理这些既有工作，不得为该终止目标新开机会。"
            "goal_terminal_work_clear 仅表示有界图内未发现活动工作，不证明全部工作已清空。若存在 director_story_threads，持久叶节点状态优先于临时图；resolving 不得被临时 resolved/failed/abandoned 覆盖。单个目标终止绝不代表全局结局或游戏结束。"
            "evidence_unavailable 表示目标自身证据不可用；计划、任务或机会状态不能代替目标证据。"
            "机会领取、拒绝和过期仅是已记录事实；尤其不得从玩家拒绝或行为推断偏好、厌恶、无聊或未来选择。"
            "普通事件和因果边限于八事件近期窗口；机会生命周期只从当前 WorldState.events 保留列表（最多200条）读取经 read_record 精确验证的 occurrence，不额外拉取历史，也不把旧事件加入 recent_event_semantics；被裁剪后必须标为 evidence_unavailable。"
            "此处没有当次或历史 E02 模式回执；不得将旧条件或关联当作本回合新进展或重复触发事件。未列出的目标状态未知。"
        )
    if threads or persistent_threads:
        dynamic_state["director_thread_relations"] = (
            director_thread_relation_context(graph) + director_event_relation_context(graph, state)
        )
        dynamic_state["director_thread_relation_policy"] = (
            "仅供导演：shared_occurrence 只表示两个不同 owner-qualified 目标引用同一个当前保留且双方共同知晓的已接受事件。"
            "recorded_causal_fork 只表示两个不同目标各自引用不同的当前事件，且两者分别由同一个当前来源事件通过直接 recorded_cause 边导致；来源、两个后续事件及两条因果边都必须对双方共同知晓。"
            "只使用当前有界图和直接边，不做传递闭包；不得根据相同人物、地点、参与者、文本相似或缺失边推断关系。"
            "空列表只表示当前有界证据中没有符合条件的关系，不证明目标彼此独立，也不证明发生分叉。"
            "cause 仅表示保留事件中的直接且共同知晓的已接受因果边；reinforce/inhibit 仅表示该因果链上的新接受事件通过真实 NPC Goal progress/status 变化强化或抑制同一目标，不代表情绪或主观动机。"
            "reinforce/inhibit 仅在目标事件仍是该目标的当前 last_event 且记录的 after progress/status 与当前目标快照一致时投影；旧账本记录不代表当前仍有效的影响。"
            "merge/split 仅表示 F7 已验证的持久线程血缘；不得由 shared_occurrence 或 recorded_causal_fork 自动推断。"
            "这些关系是只读导演规划线索，不是持久线程身份、线程闭合、全局结局、人物动机或玩家偏好；不得自动创建事件或改变状态。"
            "关系不会授予任何人物新知识；不得向人物泄露其 actor_known_events 未授权的其他人物私有目标或事件。"
        )
    if persistent_threads:
        linked_evidence=retained_thread_evidence(request.world,state,semantic_by_id.values(),persistent_threads)
        if linked_evidence:
            dynamic_state["director_retained_thread_evidence"]=linked_evidence
            dynamic_state["director_retained_thread_policy"]=(
                "活动持久线程明确引用的、仍在权威事件账本内且玩家知晓的证据。"
                "优先读取这些已完成行动及实际结果，避免重新要求已完成步骤；不从文本记忆推断履约、支付或完成。"
                "事件的角色知情范围仍有效，已裁剪事件不得重建；线程引用不等于新的事件结算。"
            )
        stalled=stalled_thread_hints(state,persistent_threads)
        if stalled:
            dynamic_state["director_stalled_thread_hints"]=stalled
            dynamic_state["director_stalled_thread_policy"]=(
                "当前持久活动线程至少五轮没有记录到进展。这是导演规划提示，不证明玩家无聊、目标失败或NPC必须改变意愿。"
                "仅当与当前玩家行动相关时，优先检查真实阻碍、已完成步骤、可执行任务、NPC计划、合法机会及下一实际日程。"
                "若需要等待，可提出玩家可选择的合法等待或会面行动，不擅自跳时、不重复索取已完成材料、不保证成功。"
                "不得强制转入其他主线或泄露私人线程；没有合法进展则说明真实阻碍。"
            )
        dynamic_state["director_story_threads"] = persistent_threads
        dynamic_state["director_story_thread_policy"] = (
            "仅供导演的持久线程身份与谱系。goal_keys 是人物所有者限定的目标身份；parent_thread_ids/child_thread_ids 是 F3 已接受且不可改写的谱系边。"
            "merged/split 是已被后继线程取代的父节点，不可重新激活；应沿 child_thread_ids 读取当前叶节点。"
            "resolved/failed/abandoned 是持久终态，不得重新开启或再次触发；abandoned 只来自 F3 接受的目标所有者本回合明确行动，不代表玩家偏好。"
            "resolving 表示目标已终止但仍有活动计划、任务或开放机会；不得提前宣称闭合。"
            "last_progress_event_id 仅为身份引用；事件已裁剪或不在当前有界图时，不得重放或声称知道其细节。"
            "线程闭合、失败、放弃和谱系仅描述局部剧情线程，不是全局结局；不得由单一线程终止推断游戏结束。"
            "此上下文仅供导演，绝不传给 NPC/Actor，也不授予角色新知识；新状态仍须通过 F3。"
        )
    from app.services.npl3_loop_memory import private_recollections
    previous_timeline=[{"character_id":actor,"recollections":memories}
        for actor in sorted(owners) if (memories:=private_recollections(state,actor))]
    if previous_timeline:
        dynamic_state["previous_timeline_memories_by_owner"]=previous_timeline
        dynamic_state["previous_timeline_policy"]=(
            "仅指定记忆持有人记得已被重置时间线的个人经历。不是当前事实、不是当前行动证据，未来可能因行为改变而不同。"
            "其他NPC与玩家角色均未继承记忆；绝不在全知旁白、其他人物话语或无实际交流的情况下泄露。"
            "持有人可以据此调整自身意图、计划和对话，但不继承财产、修为、关系状态、地点、已完成任务或死亡事实。"
            "仅在实际发生新的合法行动后才能形成当前时间线事实；不要把回忆直接用作任务完成或因果来源。"
        )
    if world_context["world_bible"].get("story_result_rules"):
        from app.services.story_results import project_story_result
        result = project_story_result(request.world, state)
        dynamic_state["director_story_result"] = (
            result.model_dump(mode="json") if result is not None else None
        )
        dynamic_state["director_story_result_policy"] = (
            "仅供导演：此结果由 F3 已接受的持久线程及世界规则判定。"
            "null 表示未得到唯一有效结果；不得宣告全局结局。"
            "branch 仅表示局部分支结果，global 表示已满足配置的全局结果条件。"
            "不要修改结局、重放已裁剪事件、强迫人物选择或将该结果当作人物知识。"
        )
    interruption_context = _plan_interruption_context(request)
    if interruption_context:
        dynamic_state["npc_plan_interruption_context"] = interruption_context
        dynamic_state["npc_plan_interruption_policy"] = (
            "仅供叙事导演判断角色是否遇到真实阻碍或阻碍已经解除，不是已发生的状态变化。"
            "每个候选只含该角色已知的计划锚点和新相关证据；其他角色的私人信息不可作为理由。"
            "相关性不等于中断理由，不确定则不提出 npc_plan_status_updates。"
            "使用候选 plan_id、permitted_proposals 和具体 new_evidence.event_id；"
            "不得因戏剧需要重放旧证据、虚构成功、改变旅程或强制推进计划。"
            "未列出的计划不代表禁止其他合法提议；本回合新事件仍须由后端实际接纳并通过 P07 校验。"
        )
    from app.services.director_system_context import monetary_attributes
    if monetary_attributes(request.world):
        dynamic_state["monetary_settlement_policy"]=(
            "当前世界有真实整数货币账户。报价、愿望、人物主张和已完成支付严格区分。"
            "禁止用普通 story_event、flags、inventory 或旁白宣称支付、退款、到账、收款成功；只能通过已配置的本地交易或数值规则执行。"
            "即使金额单位正确也不能代替真实结算；没有合法机制时说明缺项、提出待确认计划，不能虚构付款或余额。"
        )
    from app.services.director_system_context import pacing_hints, recovery_choices, continuity_milestones
    milestones=continuity_milestones(request.world,state,semantic_by_id.values())
    if any(milestones.values()):
        dynamic_state["continuity_milestones"]=milestones
        dynamic_state["continuity_milestone_policy"]=(
            "已完成或取消的玩家任务不得换ID重新创建或要求重复完成；缺失历史回执不得补造。"
            "active_native_projects是导演专用的当前本地自治工作占用情况，不是全员知情信息。"
            "正在推进的本地项目不要再创建重复的普通NPC计划，也不要让无关互动占用其执行者；"
            "按人物真实意愿与合法日程演绎。minutes_until_eligible只是最早可尝试结算的时间，不保证成功。"
            "仅当player_knows为真才能向玩家直接提及项目；其余严格保持原始知情边界。"
            "长期计划可提出明确等待时长（如等待6小时），但只有玩家选择才推进本地时钟。")
    pace=pacing_hints(request.world,state,request._accepted_scene_history)
    if pace["stagnation_hint"]:
        dynamic_state["player_pacing_hints"]=pace
        dynamic_state["player_pacing_policy"]=(
            "最近存在相似行动、重复场景、未确认提案或玩家任务停滞。仅作为提示，不强迫改变玩家目标。"
            "对当前任务优先明确已经完成的步骤、真正缺少的前置条件、可执行的下一步或现有日程。"
            "不要每次重复让玩家核对同一材料；没有合法进展时，说明具体阻碍并给出不同的合法选择。"
            "长期目标拆成可验证里程碑，NPC按已有目标和自身利益推进，不要求每步由玩家督促。"
            "如需等待，由玩家主动选择；不得自动推进时钟或伪造完成、付款、授权。"
        )
    recovery=recovery_choices(request.world,state)
    if recovery:
        dynamic_state["local_recovery_action_candidates"]=[{"label":c.label,"intent":c.intent} for c in recovery]
        dynamic_state["local_recovery_policy"]="当前低精力且存在实际可执行恢复规则；可建议其准确名称，不直接宣称恢复成功。"
    dynamic_turn = {
        # This is accepted *presentation*, not an event ledger. It preserves
        # promises and conversational continuity without inventing settlement.
        "recent_accepted_scene_history": list(request._accepted_scene_history[-8:]),
        "recent_accepted_scene_history_policy": (
            "只读本时间线最近已提交的玩家可见场景与对白；用于延续话题、承诺和角色语气。"
            "对白可能是意见、谎言或拟议事项；即使已提交场景也不能替代本地状态和已接受回执。"
            "不得把历史场景当成本轮新发生的事件，不授予NPC额外知识，不重放已完成事项。"
        ),
        "recent_player_actions": request.history[-MAX_RECENT_ACTIONS:],
        "player_action": request.player_action.strip(),
    }
    source_evidence = [
        item.model_dump(mode="json") for item in request.source_context
    ]
    return [
        {"role": "system", "content": STORY_DIRECTOR_SYSTEM_PROMPT},
        {"role": "system", "content": stable_world_prefix},
        {
            "role": "system",
            "content": "WORLD STATE — DYNAMIC TURN CONTEXT\n"
            + json.dumps(dynamic_state, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        },
        {
            "role": "system",
            "content": "RETRIEVED NOVEL SOURCE — DYNAMIC EVIDENCE\n"
            + json.dumps(source_evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        },
        {
            "role": "user",
            "content": json.dumps(dynamic_turn, ensure_ascii=False, separators=(",", ":")),
        },
    ]
