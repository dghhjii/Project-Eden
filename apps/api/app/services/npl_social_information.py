"""NPL2-N03 reviewed social and information effects of *accepted actor actions*.

This module never chooses an actor's wishes. Effects require an exact accepted
F6/F3 occurrence, plus distinct consent where organization roles are at stake.
Rumors remain claims; knowledge is scoped to the recorded audience.
"""
from hashlib import sha256
from typing import Literal

from pydantic import Field, StrictInt, StrictStr

from app.domain.actions import ActionProposal, ActionRequest, SocialInformationPayload
from app.domain.entities import ComponentInstance, DomainModel, EntityRef, EntityState
from app.schemas import NPCRelationshipRecord, WorldEventRecord
from app.services.opportunity_rules import SYSTEM, snapshot_digest

CONFIG = "eden_npl_social_information"
STATE = "eden_npl_social_information_state"
SOCIAL = ("relationship_change", "membership_change", "authority_change")
INFORMATION = ("introduce", "reveal", "transmit")
MAX_DEFINITIONS = 8


class SocialInformationConfig(DomainModel):
    family: Literal["social", "information"]
    operation: Literal[
        "relationship_change", "membership_change", "authority_change",
        "introduce", "reveal", "transmit",
    ]
    actor_id: StrictStr = Field(min_length=1, max_length=64)
    target_id: StrictStr = Field(min_length=1, max_length=64)
    source_event_id: StrictStr = Field(min_length=1, max_length=96)
    not_before_turn: StrictInt = Field(ge=1)
    subject_event_id: StrictStr | None = Field(default=None, min_length=1, max_length=96)
    faction_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    consent_event_id: StrictStr | None = Field(default=None, min_length=1, max_length=96)
    membership_mode: Literal["join", "leave"] = "join"
    office_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    revoke_office: bool = False


def definitions(world):
    return tuple(item for item in world.world_bible.entities if CONFIG in item.components)


def config_for(world, key):
    entries = [item for item in definitions(world) if item.ref.storage_key == key]
    if len(entries) != 1:
        raise ValueError("unique reviewed N03 capability definition required")
    entity = entries[0]
    if (entity.ref.kind != "npl_social_info" or entity.attribute_schema
            or set(entity.components) != {CONFIG}
            or entity.components[CONFIG].schema_version != 1
            or not entity.provenance.note.strip()
            or entity.provenance.source_kind != "creative_addition"):
        raise ValueError("unreviewed N03 capability definition")
    spec = SocialInformationConfig.model_validate(entity.components[CONFIG].data)
    if (spec.family == "social") != (spec.operation in SOCIAL):
        raise ValueError("N03 family and operation mismatch")
    actor = [c for c in world.world_bible.characters if c.id == spec.actor_id]
    target = [c for c in world.world_bible.characters if c.id == spec.target_id]
    if (len(actor) != 1 or len(target) != 1 or spec.actor_id == spec.target_id):
        raise ValueError("N03 distinct authored characters required")
    if spec.operation in ("membership_change", "authority_change"):
        if (spec.faction_id is None or spec.consent_event_id is None
                or sum(f.id == spec.faction_id for f in world.world_bible.factions) != 1
                or len({spec.source_event_id, spec.consent_event_id}) != 2
                or spec.subject_event_id is not None):
            raise ValueError("N03 organization authority needs two independent sources")
    elif spec.faction_id is not None or spec.consent_event_id is not None:
        raise ValueError("N03 non-organization effect cannot claim a faction mandate")
    if spec.operation in ("reveal", "transmit"):
        if spec.subject_event_id is None or spec.subject_event_id == spec.source_event_id:
            raise ValueError("N03 disclosure needs an earlier distinct subject")
    elif spec.subject_event_id is not None:
        raise ValueError("N03 operation cannot declare a subject event")
    from app.services.oae_organization import policies
    configured = policies(world) if spec.faction_id is not None else {}
    oae = configured.get(spec.faction_id)
    if spec.membership_mode != "join" and (oae is None or spec.operation != "membership_change"):
        raise ValueError("OAE leave requires configured membership operation")
    if spec.office_id is not None or spec.revoke_office:
        if (oae is None or spec.operation != "authority_change"
                or (spec.office_id is not None) == spec.revoke_office
                or (spec.office_id is not None and spec.office_id not in oae.offices)):
            raise ValueError("OAE invalid office change")
    if spec.operation == "authority_change" and any(
        e.ref.kind=="rights_pool" and "eden_urs_rights" in e.components
        and e.components["eden_urs_rights"].data.get("target")=={"kind":"faction","id":spec.faction_id}
        and e.components["eden_urs_rights"].data.get("governs_offices")
        for e in world.world_bible.entities
    ):
        raise ValueError("rights-governed offices require D04 governance")
    if oae is not None and spec.operation == "authority_change" and not (
            spec.office_id is not None or spec.revoke_office):
        raise ValueError("OAE authority change must bind an explicit office or revocation")
    digest = sha256(entity.model_dump_json().encode("utf-8")).hexdigest()
    return entity, spec, digest


def validate_definitions(world):
    entries = definitions(world)
    if len(entries) > MAX_DEFINITIONS:
        raise ValueError("N03 maximum reviewed definitions exceeded")
    from app.services.oae_organization import policies
    configured = policies(world)
    sources = set()
    consents = set()
    reviewed_intents = {(fid, key) for fid, policy in configured.items() for key in policy.governance_intents}
    for item in entries:
        _, spec, _ = config_for(world, item.ref.storage_key)
        if spec.source_event_id in sources:
            raise ValueError("N03 accepted actor event cannot grant two independent effects")
        sources.add(spec.source_event_id)
        if spec.faction_id in configured:
            reviewed_intents.discard((spec.faction_id, item.ref.id))
            if spec.consent_event_id in consents:
                raise ValueError("OAE each organization change requires distinct consent")
            consents.add(spec.consent_event_id)
    if reviewed_intents:
        raise ValueError("OAE governance intent requires a matching reviewed N03 definition")


def _row(world, state, entity, digest):
    records = [row for row in state.entity_states if row.ref == entity.ref]
    if len(records) > 1:
        raise ValueError("N03 duplicate effect identity")
    if not records:
        return None
    row = records[0]
    component = row.components.get(STATE)
    if (row.attributes or row.location_ref is not None
            or set(row.components) != {STATE} or component is None
            or component.schema_version != 1
            or set(component.data) != {"digest", "source_id", "receipt_id", "accepted_turn"}
            or component.data["digest"] != digest
            or type(component.data["accepted_turn"]) is not int
            or not 0 <= component.data["accepted_turn"] <= state.turn_index):
        raise ValueError("N03 forged durable effect")
    return row


def validate_snapshot(world, state):
    validate_definitions(world)
    for entity in definitions(world):
        _, spec, digest = config_for(world, entity.ref.storage_key)
        row = _row(world, state, entity, digest)
        if row is None:
            continue
        data = row.components[STATE].data
        if data["source_id"] != spec.source_event_id:
            raise ValueError("N03 unauthorized source substitution")
        if data["receipt_id"] != _receipt(entity.ref.storage_key, spec.source_event_id):
            raise ValueError("N03 unauthorized receipt")
        retained = [e for e in state.events if e.id == data["receipt_id"]]
        if len(retained) > 1 or (retained and
                (retained[0].source_action_id != data["receipt_id"]
                 or retained[0].turn_index != data["accepted_turn"]
                 or retained[0].target_refs != [entity.ref])):
            raise ValueError("N03 retained receipt mismatch")
    from app.services.oae_organization import policies, organization_roster
    for faction_id in policies(world):
        members, _ = organization_roster(world, state, faction_id)
        rows = [r for r in state.faction_states if r.faction_id == faction_id]
        if len(rows) != 1 or sorted(rows[0].member_character_ids) != sorted(members):
            raise ValueError("OAE roster disagrees with accepted membership facts")


def _receipt(key, source):
    return "npl3-" + sha256((key + "|" + source).encode("utf-8")).hexdigest()[:54]


def _source(world, state, spec):
    events = [e for e in state.events if e.id == spec.source_event_id]
    if len(events) != 1 or events[0].turn_index != state.turn_index:
        raise ValueError("N03 requires exact just-accepted actor occurrence")
    source = events[0]
    if spec.operation in ("membership_change", "authority_change"):
        faction = EntityRef(kind="faction", id=spec.faction_id)
        if (source.event_type != "faction_action" or source.actor_ref != faction
                or spec.actor_id not in source.participant_character_ids
                or spec.actor_id not in source.known_by_character_ids
                or spec.target_id not in source.known_by_character_ids
                or EntityRef(kind="character", id=spec.target_id) not in source.target_refs):
            raise ValueError("N03 faction authority is not an accepted group choice")
        from app.services.oae_organization import policies, permitted
        oae_enabled = spec.faction_id in policies(world)
        if oae_enabled and (
                not permitted(world, state, spec.faction_id, spec.actor_id, "internal_reform")
                or source.source_action_id != source.id
                or source.target_refs != [EntityRef(kind="character", id=spec.target_id)]):
            raise ValueError("OAE reform requires explicit authority and exact accepted internal target")
        consent = [e for e in state.events if e.id == spec.consent_event_id]
        if (len(consent) != 1 or consent[0].turn_index > source.turn_index
                or consent[0].actor_ref != EntityRef(kind="character", id=spec.target_id)
                or spec.target_id not in consent[0].known_by_character_ids):
            raise ValueError("N03 no independent accepted membership/office consent")
        occurrence = consent[0]
        direct = (faction in occurrence.target_refs
                  and occurrence.event_type in {"rule_action", "npc_action"})
        cooperation = (oae_enabled and occurrence.event_type == "npc_interaction"
                       and occurrence.target_refs == [EntityRef(kind="character", id=spec.actor_id)]
                       and {spec.actor_id, spec.target_id}.issubset(
                           set(occurrence.participant_character_ids) & set(occurrence.known_by_character_ids)))
        if (not (direct or cooperation)
                or (oae_enabled and occurrence.source_action_id != occurrence.id)):
            raise ValueError("OAE/N03 consent is not an independently accepted bound actor action")
    else:
        if (source.event_type != "npc_interaction"
                or source.actor_ref != EntityRef(kind="character", id=spec.actor_id)
                or EntityRef(kind="character", id=spec.target_id) not in source.target_refs
                or not {spec.actor_id, spec.target_id}.issubset(
                    set(source.participant_character_ids) & set(source.known_by_character_ids))):
            raise ValueError("N03 cannot invent or coerce an actor's social decision")
    if spec.operation in ("reveal", "transmit"):
        subjects = [e for e in state.events if e.id == spec.subject_event_id]
        if (len(subjects) != 1 or subjects[0].turn_index > state.turn_index
                or spec.actor_id not in subjects[0].known_by_character_ids):
            raise ValueError("N03 sender does not know the subject")
        if spec.target_id in subjects[0].known_by_character_ids:
            raise ValueError("N03 information recipient already knows subject")
    return source


def _bound(world, state, key):
    validate_definitions(world)
    entity, spec, digest = config_for(world, key)
    from app.services.npl_capability_registry import require_enabled
    require_enabled(spec.family, spec.operation, 1)
    if (state.turn_index < spec.not_before_turn or len(state.events) >= 200
            or _row(world, state, entity, digest) is not None):
        raise ValueError("N03 effect not available or already applied")
    source = _source(world, state, spec)
    receipt_id = _receipt(key, source.id)
    if any(e.id == receipt_id for e in state.events):
        raise ValueError("N03 duplicate effect receipt")
    if len(state.entity_states) >= 2000:
        raise ValueError("N03 durable capacity exhausted")
    return entity, spec, digest, source, receipt_id


def proposals_for(world, state):
    if len(definitions(world)) > MAX_DEFINITIONS:
        return ()
    proposals = []
    for item in definitions(world):
        try:
            entity, spec, digest, source, receipt_id = _bound(
                world, state, item.ref.storage_key,
            )
            proposals.append(ActionProposal(
                proposal_id=receipt_id, action_id=receipt_id,
                action_kind="system.social_information",
                target_refs=[entity.ref],
                payload=SocialInformationPayload(
                    definition_id=entity.ref.id, operation=spec.operation,
                    family=spec.family, source_event_id=source.id,
                    base_digest=snapshot_digest(state), config_digest=digest,
                ),
            ))
        except (ValueError, TypeError, KeyError):
            continue
    return tuple(sorted(proposals, key=lambda p: p.action_id))


def request_for(world, state, proposal):
    if not isinstance(proposal.payload, SocialInformationPayload):
        raise ValueError("N03 payload type unavailable")
    matches = [p for p in proposals_for(world, state) if p == proposal]
    if len(matches) != 1:
        raise ValueError("N03 reviewed binding unavailable")
    return ActionRequest(
        action_id=proposal.action_id, intent="apply accepted actor consequence",
        actor_ref=SYSTEM, requested_by="system",
        target_refs=proposal.target_refs,
        expected_turn_index=state.turn_index,
        evidence_event_ids=[proposal.payload.source_event_id],
    )


def validate_binding(world, state, request, proposal):
    try:
        return request == request_for(world, state, proposal)
    except (ValueError, TypeError, KeyError):
        return False


def candidate(world, state, proposal):
    request_for(world, state, proposal)
    key = EntityRef(kind="npl_social_info", id=proposal.payload.definition_id).storage_key
    entity, spec, digest, source, receipt_id = _bound(world, state, key)
    result = state.model_copy(deep=True)
    result.entity_states.append(EntityState(
        ref=entity.ref,
        components={STATE: ComponentInstance(type_id=STATE, data={
            "digest": digest, "source_id": source.id,
            "receipt_id": receipt_id, "accepted_turn": state.turn_index,
        })},
    ))
    if spec.operation in {"membership_change", "authority_change"}:
        factions = [record for record in result.faction_states
                    if record.faction_id == spec.faction_id]
        if len(factions) != 1:
            raise ValueError("N03 authoritative faction state missing or ambiguous")
        faction = factions[0]
        from app.services.oae_organization import policies, organization_roster
        if spec.faction_id in policies(world):
            members, _ = organization_roster(world, result, spec.faction_id)
            faction.member_character_ids = sorted(members)
            faction.last_event_id = source.id
            faction.last_updated_turn = state.turn_index
        elif spec.operation == "membership_change":
            if (spec.target_id in faction.member_character_ids
                    or len(faction.member_character_ids) >= 100):
                raise ValueError("N03 duplicate or over-capacity membership")
            faction.member_character_ids.append(spec.target_id)
            faction.last_event_id = source.id
            faction.last_updated_turn = state.turn_index
        elif spec.target_id not in faction.member_character_ids:
            raise ValueError("N03 office cannot be delegated to a nonmember")
    if spec.operation == "relationship_change":
        records = [r for r in result.npc_relationships
                   if r.source_character_id == spec.actor_id
                   and r.target_character_id == spec.target_id]
        if len(records) > 1:
            raise ValueError("N03 ambiguous pre-existing relationship")
        previous = records[0] if records else NPCRelationshipRecord(
            source_character_id=spec.actor_id, target_character_id=spec.target_id,
        )
        # A verified encounter increases familiarity, not love/trust/loyalty.
        updated = previous.model_copy(update={
            "familiarity": min(100, previous.familiarity + 1),
            "last_event_id": source.id, "last_updated_turn": state.turn_index,
        })
        if records:
            result.npc_relationships = [
                updated if r is records[0] else r for r in result.npc_relationships
            ]
        else:
            result.npc_relationships.append(updated)
    return result


def canonical_event(world, state, proposal):
    request_for(world, state, proposal)
    entity, spec, digest, source, receipt_id = _bound(
        world, state, EntityRef(kind="npl_social_info", id=proposal.payload.definition_id).storage_key,
    )
    if spec.operation in ("introduce", "relationship_change"):
        known_by = [spec.actor_id]
    elif spec.operation in ("reveal", "transmit"):
        known_by = [spec.actor_id, spec.target_id]
    else:
        known_by = sorted(set(source.known_by_character_ids) & {spec.actor_id, spec.target_id})
    message = {
        "relationship_change": "自主互动已记录熟悉度变化",
        "membership_change": "组织成员资格已经按双方证据更新",
        "authority_change": "组织已按授权证据委派职责",
        "introduce": "一条未经核实的说法被记入个人知情范围",
        "reveal": "已知消息向指定知情对象揭示",
        "transmit": "已知消息向指定接收者传递",
    }[spec.operation]
    return WorldEventRecord(
        id=receipt_id, source_action_id=receipt_id, event_type="story_event",
        turn_index=state.turn_index, summary=message, importance=1,
        world_time=state.world_time, day_index=state.day_index,
        minute_of_day=state.minute_of_day, location_id=source.location_id,
        actor_ref=EntityRef(kind="character", id=spec.actor_id),
        target_refs=[entity.ref],
        caused_by_event_ids=[source.id, spec.subject_event_id]
        if spec.operation in ("reveal", "transmit") else [source.id],
        participant_character_ids=[spec.actor_id],
        known_by_character_ids=known_by,
    )


def reviewed_member(world, state, faction_id, character_id):
    """F3 target-member lookup backed by consented roster and accepted receipt."""
    matches = [r for r in state.faction_states if r.faction_id == faction_id]
    if len(matches) != 1 or character_id not in matches[0].member_character_ids:
        return False
    for entity in definitions(world):
        _, spec, digest = config_for(world, entity.ref.storage_key)
        if (spec.operation != "membership_change"
                or spec.faction_id != faction_id or spec.target_id != character_id):
            continue
        row = _row(world, state, entity, digest)
        if row is None:
            continue
        # The accepted one-shot membership record survives bounded event
        # retention. It may maintain the authoritative member roster after
        # source receipts are pruned; fresh representative *authority* remains
        # stricter and still needs both retained membership/office receipts.
        return True
    return False


def dynamic_member(world, state, faction_id, actor_id):
    """Only mutually consented, accepted membership *and* delegation grant access."""
    # The durable member list is authoritative for actual group eligibility.
    matches = [r for r in state.faction_states if r.faction_id == faction_id]
    if len(matches) != 1 or actor_id not in matches[0].member_character_ids:
        return False
    found = set()
    for entity in definitions(world):
        _, spec, digest = config_for(world, entity.ref.storage_key)
        if (spec.operation not in {"membership_change", "authority_change"}
                or spec.faction_id != faction_id or spec.target_id != actor_id):
            continue
        row = _row(world, state, entity, digest)
        if row is not None:
            # A pruned historical event may retain the saved role record, but
            # a fresh group operation cannot elevate that record into new
            # authority without its accepted canonical receipt still present.
            receipt_id = row.components[STATE].data["receipt_id"]
            accepted = [e for e in state.events if e.id == receipt_id]
            if len(accepted) == 1 and accepted[0].target_refs == [entity.ref]:
                found.add(spec.operation)
    return found == {"membership_change", "authority_change"}
