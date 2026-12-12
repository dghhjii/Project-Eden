"""Offline classification for saved F10 results; HTTP status is not a receipt."""
from dataclasses import dataclass

VERIFIED_INSTITUTION_EFFECTS = {"meeting_held", "operating_flag_changed", "signature_receipt_only",
                                "settlement_receipt", "motion_opened_only"}


@dataclass(frozen=True)
class TurnEvidence:
    kind: str
    reason: str


def classify_saved(before, after, status, payload=None, *, timeline=False):
    """Classify a single request using two authoritative saved snapshots.

    A timeline mutation remains a separate outcome and must get its own
    checkpoint readback by the calling test. Technical usage is sidecar
    evidence, not a test that fictional state was written.
    """
    keys=("session_id","world_id","world","world_state","current_turn","history","turn_count")
    if not all(isinstance(x,dict) and all(k in x for k in keys) for x in (before,after)):
        return TurnEvidence("unknown","missing_saved_evidence")
    if any(before[k]!=after[k] for k in ("session_id","world_id","world")):
        return TurnEvidence("invalid","saved_identity_or_definition_changed")
    same=all(before[k]==after[k] for k in keys)
    if status!=200:
        if 400<=status<500 and same:
            return TurnEvidence("rejected","saved_state_unchanged")
        return TurnEvidence("unknown","request_failed_or_save_changed")
    if not isinstance(payload,dict):
        return TurnEvidence("invalid","missing_response")
    if (payload.get("session_id")!=after["session_id"] or payload.get("world_state")!=after["world_state"]
            or payload.get("turn_index")!=after["turn_count"]):
        return TurnEvidence("invalid","response_saved_state_mismatch")
    execution=payload.get("execution_status")
    if execution in ("read_only","preview","not_executed","rejected"):
        if not same:
            return TurnEvidence("invalid","no_commit_outcome_wrote_gameplay")
        kind="read_only" if execution=="read_only" else execution
        return TurnEvidence(kind,"no_saved_change")
    if execution!="accepted":
        return TurnEvidence("invalid","missing_execution_classification")
    if payload.get("rewind_history") is not None:
        if (timeline and payload.get("rewind_history")==after["history"]
                and payload.get("turn")==after["current_turn"]):
            return TurnEvidence("timeline","checkpoint_verification_needed")
        return TurnEvidence("invalid","unexpected_timeline_command")
    count=after["turn_count"]
    if (type(count) is not int or count!=before["turn_count"]+1
            or after["world_state"].get("turn_index")!=count
            or payload.get("turn")!=after["current_turn"]):
        return TurnEvidence("invalid","missing_authoritative_successor")
    return TurnEvidence("committed","authoritative_successor")



def natural_input(option):
    text="我想"+option["label"]
    if isinstance(option.get("target"),dict) and option["target"].get("name"):
        text+="，对象「"+option["target"]["name"]+"」"
    return text


def matching_confirmation(payload, option, revision):
    offer=payload.get("confirmation_option")
    if not isinstance(offer,dict):
        return None
    proposed=offer.get("selection")
    expected=option.get("selection")
    if (not isinstance(proposed,dict) or not isinstance(expected,dict)
            or proposed.get("revision")!=revision or expected.get("revision")!=revision
            or proposed.get("action_id")!=expected.get("action_id")
            or offer.get("target")!=option.get("target") or offer.get("label")!=option.get("label")
            or offer.get("minutes")!=option.get("minutes")):
        return None
    return proposed


def has_player_rule_receipt(saved, action_id):
    from app.services.state_transition import _safe_id
    world=saved["world"]
    player=[c["id"] for c in world["world_bible"]["characters"] if c["name"]==world["protagonist_name"]]
    if len(player)!=1:
        return False
    rid=f"turn-{saved['turn_count']}-rule-{_safe_id(action_id)}"
    return any(event.get("id")==rid and event.get("source_action_id")==rid
        and event.get("event_type")=="rule_action"
        and event.get("actor_ref")=={"kind":"character","id":player[0]}
        for event in saved["world_state"].get("events",[]))



def has_move_receipt(saved, command):
    parts=command.strip().split()
    if len(parts)!=4 or parts[0]!="界面行动" or parts[2]!="移动":
        return False
    target=parts[3]
    state=saved["world_state"]
    revision=saved["turn_count"]
    world=saved["world"]
    actor=[row["id"] for row in world["world_bible"]["characters"] if row["name"]==world["protagonist_name"]]
    return len(actor)==1 and state.get("current_location_id")==target and any(
        event.get("id")==f"turn-{revision}-ui-action-{revision}" and event.get("turn_index")==revision
        and event.get("location_id")==target and actor[0] in event.get("participant_character_ids",[])
        for event in state.get("events",[]))


def story_record(case, kind, revision, turn, *, player_input=None, receipt_ids=()):
    """Archive complete player-visible prose, never a provider payload or state dump."""
    if kind not in {"opening","committed","read_only","preview","not_executed","rejected","timeline"}:
        raise ValueError("unsupported story record kind")
    if not isinstance(turn,dict):
        turn={}
    return {
        "version":1,"case":case,"kind":kind,"revision":revision,"player_input":player_input,
        "chapter":turn.get("chapter"),"narration":turn.get("narration"),
        "speaker":turn.get("speaker_name"),"speaker_role":turn.get("speaker_role"),
        "dialogue":turn.get("dialogue"),
        "choices":[{"id":c.get("id"),"label":c.get("label")} for c in turn.get("choices",[])
                   if isinstance(c,dict)],
        "visible_receipt_ids":list(receipt_ids),
    }



def story_manifest_entry(record):
    from hashlib import sha256
    import json
    raw=json.dumps(record,ensure_ascii=False,sort_keys=True,separators=(",",":"))
    return {**{key:record.get(key) for key in ("case","kind","revision","request_id","timeline_kind")},
            "sha256":sha256(raw.encode("utf-8")).hexdigest()}


def append_story_record(path, record):
    """Persist each completed record; interrupted runs retain the prior lines."""
    import json
    import os
    from pathlib import Path
    file=Path(path)
    file.parent.mkdir(parents=True,exist_ok=True)
    with file.open("a",encoding="utf-8") as stream:
        stream.write(json.dumps(record,ensure_ascii=False,separators=(",",":"))+"\n")
        stream.flush()
        os.fsync(stream.fileno())


def institution_effect(before_state, saved, command):
    """Prove a supported institutional operation against its canonical receipt.

    Signature authority is not agreement by the counterparty. A governance
    motion is not a resolution. Unknown families stay explicitly uncovered.
    """
    fields = command.strip().split()
    family = supported_institution_family(command)
    if family is None:
        return "unverified_command_family"
    from app.schemas import WorldDefinition, WorldState
    from app.services import oae2_governance as gov
    from app.services import urs_transactions as rights_tx
    from app.services.oae_management import pause_key
    from app.services.oae_operations import digest

    world = WorldDefinition.model_validate(saved["world"])
    after = WorldState.model_validate(saved["world_state"])
    old = WorldState.model_validate(before_state)
    player = [c.id for c in world.world_bible.characters if c.name == world.protagonist_name]
    if len(player) != 1 or after.turn_index != old.turn_index + 1 or after.turn_index != saved["turn_count"]:
        return "expected_receipt_missing"
    actor = player[0]
    if family == "management":
        _, faction, operation = fields
        rid = "oae-player-" + digest([after.turn_index, faction, operation])[:48]
        if any(e.id == rid for e in old.events):
            return "expected_receipt_missing"
        if not any(e.id == rid and e.source_action_id == rid and e.turn_index == after.turn_index
                   and e.event_type == "faction_action" and e.actor_ref is not None
                   and e.actor_ref.storage_key == "faction:" + faction
                   and actor in e.participant_character_ids for e in after.events):
            return "expected_receipt_missing"
        if operation == "会议":
            return "meeting_held"
        expected = "paused" if operation == "暂停" else None
        return "operating_flag_changed" if old.flags.get(pause_key(faction)) != expected and after.flags.get(pause_key(faction)) == expected else "expected_receipt_missing"
    if family == "sign":
        _, _, pool, term, principal = fields
        entries, _, journal = rights_tx._read(world, after)
        receipts = [r for r in journal.get(pool, []) if r.term == term and r.turn == after.turn_index
                    and r.actor == actor and r.principal.storage_key == principal and r.reset is None]
        if len(receipts) != 1:
            return "expected_receipt_missing"
        entity, spec=entries[pool]
        rid = rights_tx._event_id(pool,receipts[0])
        if any(e.id==rid for e in old.events) or not any(
            e.id==rid and e.source_action_id==rid and e.turn_index==after.turn_index
            and e.event_type=="story_event" and e.target_refs==[entity.ref,spec.target]
            and e.actor_ref is not None and e.actor_ref.storage_key=="character:"+actor
            for e in after.events
        ):
            return "expected_receipt_missing"
        return "settlement_receipt" if receipts[0].settled else "signature_receipt_only"
    _, _, faction, incumbent = fields
    prior_ids = {gov.identity(r) for r in gov.records(old)} | {e.id for e in old.events}
    visible = {e.id for e in after.events if e.id==e.source_action_id and e.turn_index==after.turn_index
               and e.event_type=="faction_action" and e.actor_ref is not None
               and e.actor_ref.storage_key=="character:"+actor and actor in e.known_by_character_ids}
    if any(r.kind == "motion" and r.faction == faction and r.actor == actor and r.turn == after.turn_index
           and r.motion is not None and r.motion.operation == "revoke" and r.motion.incumbent == incumbent
           and gov.identity(r) in visible and gov.identity(r) not in prior_ids for r in gov.records(after)):
        return "motion_opened_only"
    return "expected_receipt_missing"


def supported_institution_family(command):
    fields = command.strip().split()
    if len(fields) == 3 and fields[0] == "组织" and fields[2] in {"会议", "暂停", "恢复"}:
        return "management"
    if len(fields) == 5 and fields[:2] == ["权益", "同意"]:
        return "sign"
    if len(fields) == 4 and fields[:2] == ["组织治理", "罢免"]:
        return "revoke_motion"
    return None
