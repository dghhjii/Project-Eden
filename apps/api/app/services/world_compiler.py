import logging
import re
import uuid
from dataclasses import dataclass

from app.schemas import (
    CacheMetrics,
    CharacterProfile,
    Choice,
    Provenance,
    StoryHook,
    WorldCompileRequest,
    WorldDefinition,
    WorldLocation,
)
from app.services.llm_client import OpenAICompatibleClient, cache_metrics_from_usage, parse_json_content
from app.services.world_profile import resolve_world_profile
from app.services.prompt_builder import build_world_messages
from app.services.compilation_source import build_compilation_source_input
from app.services.entity_extraction import BoundExtraction, bind_extraction
from app.services.entity_candidate_groups import EntityCandidateGroups, group_bound_extraction
from app.services.source_evidence import (
    ProvenanceBinding, classify_world_provenance, take_evidence_proposals,
)

from app.services.world_review_candidates import (
    WorldReviewCandidates, build_world_review_candidates, take_review_proposal,
)

logger = logging.getLogger(__name__)

DEFAULT_CHOICES = [
    Choice(id="choice-investigate", label="调查眼前最异常的线索", intent="investigate"),
    Choice(id="choice-observe", label="先观察周围环境与人物反应", intent="observe"),
    Choice(id="choice-ask", label="向引路人询问这个世界", intent="ask"),
]


def _make_unique_ids(items: list, prefix: str, label_attribute: str) -> None:
    used: set[str] = set()
    for index, item in enumerate(items, start=1):
        raw_id = str(getattr(item, "id", "") or "").strip()
        label = str(getattr(item, label_attribute, "") or "").strip()
        candidate = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw_id).strip("-_")
        if not candidate:
            candidate = re.sub(r"[^a-zA-Z0-9_-]+", "-", label).strip("-_").lower()
        if not candidate:
            candidate = f"{prefix}-{index:02d}"
        base = candidate[:48]
        candidate = base
        suffix = 2
        while candidate in used:
            candidate = f"{base[:42]}-{suffix}"
            suffix += 1
        item.id = candidate
        used.add(candidate)


def normalize_world(world: WorldDefinition, source_text: str = "") -> WorldDefinition:
    """Compatibility entry for legacy coordinate-free drafts."""
    classify_world_provenance(world, build_compilation_source_input(source_text))
    return _normalize_world(world)


def _normalize_world(world: WorldDefinition) -> WorldDefinition:
    """Make the evidence-classified draft complete enough for preview and play."""
    world.title = world.title.strip() or "未命名世界"
    world.tagline = world.tagline.strip() or "一个等待被探索的世界。"
    world.premise = world.premise.strip() or "世界的核心设定尚待补充。"
    world.setting = world.setting.strip() or world.premise
    world.protagonist_name = world.protagonist_name.strip() or "引路人"
    world.protagonist_role = world.protagonist_role.strip() or "故事中的引路人"
    world.opening_narration = world.opening_narration.strip() or "新的故事即将开始。"
    world.opening_line = world.opening_line.strip() or "你准备好进入这个世界了吗？"

    choices = list(world.choices[:3])
    for index, choice in enumerate(choices):
        choice.label = choice.label.strip() or DEFAULT_CHOICES[index].label
    used_choice_ids: set[str] = set()
    for index, choice in enumerate(choices, start=1):
        base = re.sub(r"[^a-zA-Z0-9_-]+", "-", (choice.id or "").strip()).strip("-_")
        if not base:
            base = f"choice-{index}"
        candidate = base
        suffix = 2
        while candidate in used_choice_ids:
            candidate = f"{base}-{suffix}"
            suffix += 1
        choice.id = candidate
        used_choice_ids.add(candidate)
    for fallback in DEFAULT_CHOICES:
        if len(choices) >= 3:
            break
        if fallback.id not in used_choice_ids:
            choices.append(fallback.model_copy(deep=True))
            used_choice_ids.add(fallback.id)
    world.choices = choices

    bible = world.world_bible
    bible.central_premise = bible.central_premise.strip() or world.premise
    from app.services.oae_organization import CONFIG as OAE_CONFIG, policies as oae_policies
    organization_config = bible.mechanics.get(OAE_CONFIG)
    from app.services.oae2_lifecycle import CONFIG as LIFECYCLE_CONFIG
    lifecycle_config=bible.mechanics.get(LIFECYCLE_CONFIG)
    organization_members = {}
    if OAE_CONFIG in bible.mechanics:
        organization_members = {fid: sorted(ch.id for ch in bible.characters if fid in ch.faction_ids)
                                for fid in oae_policies(world)}
    profile = resolve_world_profile(bible)
    bible.genre, bible.era, bible.tone = profile.genre, profile.era, profile.tone
    if profile.rule_package is None:
        bible.mechanics = {}
        bible.unresolved_questions.append("通用行动规则未通过本地校验，已停用；不影响基础剧情。")
    else:
        bible.mechanics = profile.rule_package.model_dump(mode="json")
    if organization_config is not None:
        bible.mechanics[OAE_CONFIG] = organization_config
    if lifecycle_config is not None:
        bible.mechanics[LIFECYCLE_CONFIG]=lifecycle_config

    collections = [
        (bible.rules, "rule", "title"),
        (bible.history, "event", "title"),
        (bible.locations, "location", "name"),
        (bible.factions, "faction", "name"),
        (bible.characters, "character", "name"),
        (bible.conflicts, "conflict", "title"),
        (bible.story_hooks, "hook", "title"),
    ]
    for items, prefix, label_attribute in collections:
        _make_unique_ids(items, prefix, label_attribute)

    valid_faction_ids = {faction.id for faction in bible.factions}
    for faction in bible.factions:
        faction.resources = list(dict.fromkeys(
            value.strip()[:80] for value in faction.resources if value.strip()
        ))[:12]
        faction.relations = list(dict.fromkeys(
            value.strip()[:160] for value in faction.relations if value.strip()
        ))[:12]

    for character in bible.characters:
        character.faction_ids = list(dict.fromkeys(
            faction_id.strip()
            for faction_id in character.faction_ids
            if faction_id.strip() in valid_faction_ids
        ))[:8]
        if character.name.strip() == world.protagonist_name:
            character.simulation_tier = "core"

    valid_location_ids = {location.id for location in bible.locations}
    for character in bible.characters:
        _make_unique_ids(character.daily_schedule, "schedule", "activity")
        valid_entries = []
        for entry in character.daily_schedule:
            entry.activity = entry.activity.strip()[:120]
            entry.weekdays = sorted(set(day for day in entry.weekdays if 0 <= day <= 6))
            if entry.location_id not in valid_location_ids:
                continue
            if entry.start_minute >= entry.end_minute or not entry.activity:
                continue
            valid_entries.append(entry)
        character.daily_schedule = sorted(
            valid_entries,
            key=lambda item: (item.start_minute, item.end_minute, item.id),
        )[:24]

    if not any(character.name.strip() == world.protagonist_name for character in bible.characters):
        bible.characters.insert(
            0,
            CharacterProfile(
                id="protagonist",
                name=world.protagonist_name,
                role=world.protagonist_role,
                appearance="外观设定待补充",
                personality=[],
                motivation="随着故事推进逐步明确",
                secret="尚未设定",
                knowledge_boundaries=["仅能使用本人经历、观察或合理获知的信息"],
                relationships=[],
                simulation_tier="core",
                provenance=Provenance(
                    source_kind="creative_addition",
                    note="根据世界开场角色信息补建的角色档案，尚待玩家确认。",
                ),
            ),
        )
        _make_unique_ids(bible.characters, "character", "name")

    if not bible.locations:
        bible.locations.append(
            WorldLocation(
                id="starting-location",
                name="故事起点",
                description=world.setting[:500],
                atmosphere="待探索",
                key_features=[],
                provenance=Provenance(
                    source_kind="inference",
                    note="根据世界整体设定生成的临时起始地点，不代表原文明确出现的地名。",
                ),
            )
        )

    if not bible.story_hooks:
        bible.story_hooks = [
            StoryHook(
                id=f"opening-hook-{index}",
                title=choice.label,
                description="由世界开场行动延伸出的待探索线索。",
                entry_point=choice.label,
                provenance=Provenance(
                    source_kind="creative_addition",
                    note="根据玩家进入故事时的初始行动选项生成。",
                ),
            )
            for index, choice in enumerate(world.choices, start=1)
        ]

    missing_sections = [
        (bible.rules, "尚未从输入材料中确认明确的世界规则。"),
        (bible.history, "尚未从输入材料中确认具体的历史事件与时间线。"),
        (bible.factions, "尚未识别明确的组织、国家或势力。"),
        (bible.conflicts, "尚未识别可验证的核心冲突及其利益相关方。"),
    ]
    for items, note in missing_sections:
        if not items and note not in bible.unresolved_questions:
            bible.unresolved_questions.append(note)

    # Keep the preview compact and deterministic.
    bible.unresolved_questions = list(dict.fromkeys(
        question.strip() for question in bible.unresolved_questions if question.strip()
    ))[:20]
    if organization_config is not None:
        current_members = {fid: sorted(ch.id for ch in bible.characters if fid in ch.faction_ids)
                           for fid in oae_policies(world)}
        if current_members != organization_members:
            raise ValueError("OAE normalization changed reviewed organization membership")
    return world


@dataclass(frozen=True)
class UnreviewedLink:
    owner_kind: str
    owner_id: str
    owner_name: str
    field: str
    value: str
    status: str = "unresolved"


@dataclass(frozen=True)
class UnreviewedLinks:
    items: tuple[UnreviewedLink, ...] = ()
    omitted_count: int = 0


def _detach_model_links(world: WorldDefinition) -> UnreviewedLinks:
    """Existing IDs or record-level quotes cannot prove a particular link."""
    items = []
    omitted = 0
    for kind, records, fields in (
        ("character", world.world_bible.characters, ("faction_ids", "relationships")),
        ("faction", world.world_bible.factions, ("leader", "relations")),
    ):
        for record in records:
            for field_name in fields:
                raw = getattr(record, field_name)
                values = [raw] if isinstance(raw, str) else raw
                for value in values:
                    if not value.strip():
                        continue
                    if len(items) >= 128 or len(value) > 400:
                        omitted += 1
                    else:
                        items.append(UnreviewedLink(kind, record.id, record.name[:160],
                                                    field_name, value))
                setattr(record, field_name, "" if isinstance(raw, str) else [])
    return UnreviewedLinks(tuple(items), omitted)


@dataclass(frozen=True)
class CompilationCandidate:
    """Detached preview and extraction report; never a persisted world authority."""

    world: WorldDefinition
    model: str
    cache: CacheMetrics
    extraction: BoundExtraction
    entity_groups: EntityCandidateGroups
    provenance_bindings: tuple[ProvenanceBinding, ...]
    review_candidates: WorldReviewCandidates
    unreviewed_links: UnreviewedLinks = UnreviewedLinks()


async def compile_world_candidate(request: WorldCompileRequest) -> CompilationCandidate:
    # Use the very same manifest for the prompt and validation, never re-index
    # or look at unsupplied text when binding candidate occurrences.
    source_input = build_compilation_source_input(request.source_text)
    client = OpenAICompatibleClient()
    if client.configured:
        try:
            result = await client.complete(build_world_messages(request, source_input=source_input))
            payload = parse_json_content(result.content)
            if "world" in payload or "extraction" in payload:
                if set(payload) != {"world", "extraction"} or payload["extraction"] is None:
                    raise ValueError("invalid compiler candidate envelope")
                extraction = bind_extraction(source_input, payload["extraction"])
                world_payload = payload["world"]
            else:
                # Existing flat provider responses remain playable previews.
                # No structured report was received; never manufacture one.
                extraction = bind_extraction(source_input, None)
                world_payload = payload
            world_payload.pop("initial_relations", None)
            world_payload.pop("initial_accounts", None)
            review_reported, review_raw = take_review_proposal(world_payload)
            proposals = take_evidence_proposals(world_payload)
            # Typed preferences are explicitly authored via review/edit, not
            # inferred from a model's prose or source-extraction candidates.
            bible = world_payload.get("world_bible")
            # Result predicates are an explicit world configuration, not an
            # implicit model-authored fate or source-extraction claim.
            if isinstance(bible, dict):
                bible.pop("story_result_rules", None)
                bible.pop("story_anchor_links", None)
                # New NPL resource loss requires explicit authored opt-in.
                # Remove the entire unsolicited definition, not just its version.
                entities = bible.get("entities")
                blocked_slots = set()
                invalid_program = False
                if isinstance(entities, list):
                    from app.domain.narrative_program import NarrativeProgram
                    from app.services.opportunity_rules import MAX_DEFINITIONS
                    retained = []
                    for entity in entities:
                        components = entity.get("components") if isinstance(entity, dict) else None
                        ref = entity.get("ref") if isinstance(entity, dict) else None
                        # U03 initialization records are issued only by the
                        # trusted local review workspace, never the compiler.
                        if ((isinstance(ref, dict) and ref.get("kind") == "system" and ref.get("id") in {"ure-initialization", "ure-cohort-initialization"})
                                or (isinstance(components, dict) and any(key in components for key in (
                                    "eden_ure_initialization", "eden_ure_cohort_definition", "eden_ure_cohort_ledger",
                                    "ure_cohort_member_fact")))):
                            continue
                        # N02 lifecycle is only admitted after explicit world review.
                        # Untrusted model world generation cannot grant itself the
                        # ability to create or depart entities at runtime.
                        if ((isinstance(ref, dict) and ref.get("kind") == "custom_mechanism")
                                or (isinstance(components, dict) and
                                    ({"eden_npl3_mechanism", "eden_npl3_mechanism_state", "eden_npl3_runtime_definition", "eden_npl3_asset_template", "eden_npl3_asset_state"} & set(components)))):
                            continue
                        # Hidden whole-world reset is an explicit author choice,
                        # never an unsolicited compiler-granted NPC power.
                        if (isinstance(components,dict) and
                                ("eden_npl3_loop_memory" in components or
                                 isinstance(components.get("eden_npl3_rewind_policy"),dict)
                                 and isinstance(components["eden_npl3_rewind_policy"].get("data"),dict)
                                 and components["eden_npl3_rewind_policy"]["data"].get("reset_trigger") is not None)):
                            continue
                        if isinstance(components, dict) and "eden_npl_item_lifecycle" in components:
                            continue
                        if ((isinstance(ref, dict) and ref.get("kind") == "npl_program")
                                or (isinstance(components, dict) and "eden_npl_program" in components)):
                            continue
                        if isinstance(components, dict) and "eden_npl_constraint_schedule" in components:
                            continue
                        if isinstance(components, dict) and "eden_npl_environment_task" in components:
                            continue
                        if isinstance(components, dict) and "eden_npl_social_information" in components:
                            # Model-authored social/knowledge mandates are never
                            # reviewed actor consent or permission to reveal secrets.
                            continue
                        config = components.get("eden_external_resource_grant") if isinstance(components, dict) else None
                        if not isinstance(config, dict) or config.get("schema_version") not in (4, 5):
                            retained.append(entity)
                            continue
                        if config.get("schema_version") == 5:
                            data = config.get("data")
                            raw_programs = data.get("programs") if isinstance(data, dict) else None
                            try:
                                if not isinstance(raw_programs, list) or not 1 <= len(raw_programs) < MAX_DEFINITIONS:
                                    raise ValueError("invalid authored program list")
                                blocked_slots.update(NarrativeProgram.model_validate(raw).opening_id
                                                     for raw in raw_programs)
                            except (ValueError, TypeError):
                                invalid_program = True
                    # Removing only the resource source could accidentally
                    # release a bound opening, or its rule, as a standalone
                    # compiler-authored capability. Remove both linked legs.
                    def retained_entity(entity):
                        ref = entity.get("ref") if isinstance(entity, dict) else None
                        return (not isinstance(ref, dict) or ref.get("kind") != "opportunity"
                                or not (invalid_program or ref.get("id") in blocked_slots))
                    bible["entities"] = [e for e in retained if retained_entity(e)]
                # An unsolicited objective check is not a reviewed numerical
                # template. Drop the whole action, never convert it to guaranteed
                # success by removing only the check predicate.
                mechanics = bible.get("mechanics")
                if isinstance(mechanics, dict):
                    # The model is not an authority for initial roles, consent,
                    # or numerical organization templates. Manual review owns them.
                    from app.services.oae_organization import CONFIG as OAE_CONFIG
                    mechanics.pop(OAE_CONFIG, None)
                    from app.services.oae2_lifecycle import CONFIG as LIFECYCLE_CONFIG
                    mechanics.pop(LIFECYCLE_CONFIG,None)
                actions = mechanics.get("actions") if isinstance(mechanics, dict) else None
                if isinstance(actions, dict):
                    from app.services.opportunity_rules import rule_id, decline_rule_id
                    blocked_rules = {rule_id(key) for key in blocked_slots} | {decline_rule_id(key) for key in blocked_slots}
                    for key in tuple(actions):
                        if key in blocked_rules or (invalid_program and key.startswith(("opportunity_", "decline_opportunity_"))):
                            del actions[key]
                    rejected = [key for key, action in actions.items()
                                if isinstance(action, dict) and (action.get("objective_check") is not None
                                                                  or action.get("objective_work") is not None
                                                                  or action.get("objective_work_gate") is not None
                                                                  or action.get("objective_allocation_gate") is not None
                                                                  or action.get("objective_contest") is not None
                                                                  or bool(action.get("objective_parameter_evidence")))]
                    for key in rejected:
                        del actions[key]
            if isinstance(bible, dict) and isinstance(bible.get("characters"), list):
                for character in bible["characters"]:
                    if isinstance(character, dict):
                        character.pop("psychology", None)
            world = WorldDefinition.model_validate(world_payload)
            bindings = classify_world_provenance(world, source_input, proposals)
            review = build_world_review_candidates(source_input, world, reported=review_reported, raw=review_raw)
            preview = _normalize_world(world)
            links = _detach_model_links(preview)
            groups = group_bound_extraction(source_input, extraction, preview)
            return CompilationCandidate(
                preview, result.model,
                CacheMetrics(**cache_metrics_from_usage(result.usage)), extraction, groups, bindings, review, links,
            )
        except Exception as error:  # provider failures must not make the prototype unplayable
            logger.warning("World compilation fell back to local draft (%s)", type(error).__name__)

    preview = build_fallback_world(request)
    extraction = bind_extraction(source_input, None)
    return CompilationCandidate(preview, "local-fallback", CacheMetrics(), extraction,
                                group_bound_extraction(source_input, extraction, preview), (),
                                build_world_review_candidates(source_input, None))


async def compile_world(
    request: WorldCompileRequest,
) -> tuple[WorldDefinition, str, CacheMetrics]:
    # Existing preview API intentionally does not expose/persist the candidates.
    candidate = await compile_world_candidate(request)
    return candidate.world, candidate.model, candidate.cache


def build_fallback_world(request: WorldCompileRequest) -> WorldDefinition:
    source = request.source_text.strip()
    heading = re.search(r"^#\s+(.+)$", source, flags=re.MULTILINE)
    first_sentence = re.split(r"[。.!?\n]", request.prompt.strip(), maxsplit=1)[0].strip()
    filename_title = re.sub(r"\.(txt|md)$", "", request.source_name.strip(), flags=re.IGNORECASE)
    title = (heading.group(1).strip() if heading else filename_title or first_sentence or "未命名世界")[:28]
    premise = request.prompt.strip() or source[:1200] or "一个等待被探索的未知世界。"
    setting = source[:900] or premise[:500]
    world = WorldDefinition(
        id="world-" + uuid.uuid4().hex[:10],
        title=title,
        tagline="一个由你的想象开启、仍在等待书写的世界。",
        premise=premise[:1200],
        setting=setting,
        protagonist_name="莉雅",
        protagonist_role="这个世界的引路人",
        opening_narration="世界的边界在你眼前缓缓展开。" + title + "的第一束光，落在一封尚未拆开的信上。",
        opening_line="你终于来了。我一直在等一个能够改变故事走向的人。",
        choices=[
            Choice(id="open-letter", label="拆开那封等待已久的信", intent="investigate"),
            Choice(id="look-around", label="先观察这个世界的环境", intent="observe"),
            Choice(id="talk-guide", label="询问引路人关于这个世界的秘密", intent="ask"),
        ],
    )
    return _normalize_world(world)
