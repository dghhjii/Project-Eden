"""Offline classification for saved F10 results; HTTP status is not a receipt."""
from dataclasses import dataclass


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
    return state.get("current_location_id")==target and any(
        event.get("id")==f"ui-action-{saved['turn_count']}"
        and event.get("location_id")==target for event in state.get("events",[]))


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
