"""Bounded director read-side of actually settled native systems.

Reuse the player-known UI2 projection. Never use all-information mode or
treat a read-only fact as admission to execute an action.
"""
from __future__ import annotations
import json

MAX_CONTEXT_CHARACTERS = 10000
SECTIONS=("player","organizations","economy","rights","assets","evolution")

def player_known_system_facts(world,state):
    mechanics=world.world_bible.mechanics
    if not (world.world_bible.entities or state.entity_states or
            any(key.startswith("eden_") for key in mechanics)):
        return None
    from app.services.ui_information import project
    try:
        projection=project(world,state,all_information=False,include_evolution=True)
    except (ValueError,TypeError,KeyError,StopIteration):
        return {"revision":state.turn_index,"status":"unavailable","sections":{}}
    sections={}
    limit=(MAX_CONTEXT_CHARACTERS-512)//len(SECTIONS)
    for key in SECTIONS:
        source=projection.get(key,[])
        groups=[]
        for group in source[:8]:
            candidate={"id":str(group["id"])[:128],"title":str(group["title"])[:120],
                "rows":[{"label":str(row["label"])[:100],"value":str(row["value"])[:200]} for row in group["rows"][:12]]}
            if len(json.dumps(groups+[candidate],ensure_ascii=False,separators=(",",":")))>limit:
                break
            groups.append(candidate)
        if source:
            sections[key]={"groups":groups,"truncated":len(groups)<len(source) or any(len(g["rows"])>12 for g in source[:len(groups)])}
    return {"revision":state.turn_index,"status":"available","sections":sections} if sections else None


# A suggestion may select only a server-discoverable operation. It is never a
# settlement or a capability token. The next explicit player action remains
# subject to all the existing current-state and consent checks.
INSTITUTION_PREFIXES=("组织 ","组织治理 ","组织关系 ","组织权限 ","组织演化 ","权益 ")
PROPOSAL_PREFIX="native-proposal-"

def player_known_institution_actions(world,state):
    from app.services.oae_organization import CONFIG
    from app.services.urs_rights import CONFIG as RIGHTS
    if CONFIG not in world.world_bible.mechanics and not any(
            RIGHTS in e.components for e in world.world_bible.entities):
        return []
    from app.services.ui_actions import catalogue
    try:
        panel=catalogue(world,state,all_information=False,institutions=True)
    except (ValueError,TypeError,KeyError,StopIteration,AttributeError):
        return []
    # Terms are the same player-authorized detail records that the UI shows.
    # Include the actual parties and quantity instead of expecting the model
    # to infer their meaning from the opaque command. No NPC utility or
    # private signing history is included.
    terms={t["command"]:t for t in panel["terms"]}
    rows=[]
    counts={}
    for item in panel["actions"]:
        command=item["command"]
        group=item["group"]
        if not command.startswith(INSTITUTION_PREFIXES) or counts.get(group,0)>=6:
            continue
        entry={"command":command,"label":item["label"][:140],"group":group}
        if command in terms:
            term=terms[command]
            entry["rights_term"]={k:(v[:120] if isinstance(v,str) else v)
                for k in ("name","operation","source","recipient","target","principal","units","cash",
                          "required_count","withdraw") if (v:=term.get(k)) is not None}
        rows.append(entry)
        counts[group]=counts.get(group,0)+1
        if len(rows)>=24:
            break
    return rows

def confirmed_suggestions(world,before,after,choices):
    """Recompute the exact player-known catalogue on both snapshots."""
    proposed=[c for c in choices if c.id.startswith(PROPOSAL_PREFIX)]
    if not proposed:
        return []
    first={a["command"] for a in player_known_institution_actions(world,before)}
    final={a["command"] for a in player_known_institution_actions(world,after)}
    from hashlib import sha256
    from app.schemas import Choice
    accepted=[]
    seen=set()
    for c in proposed:
        if c.label in first and c.label in final and c.label not in seen:
            accepted.append(Choice(id=PROPOSAL_PREFIX+sha256(c.label.encode()).hexdigest()[:16],
                label=c.label,intent="organization"))
            seen.add(c.label)
            if len(accepted)>=3:
                break
    return accepted


# Only accepted retained records. A long-running market must not crowd out
# significant player-known institutional events from the ordinary 8-event window.
MAX_SIGNIFICANT_EVENTS=12
SIGNIFICANT_TURN_WINDOW=30
STALL_TURNS=5

def significant_known_events(world,state,semantics):
    from app.services.opportunity_rules import protagonist
    player=protagonist(world)
    if player is None:
        return []
    by_id={row.event_id:row for row in semantics}
    candidates=[]
    for event in state.events:
        row=by_id.get(event.id)
        if (row is None or player.id not in row.known_by_character_ids
                or event.importance<3 or not 0<=state.turn_index-event.turn_index<=SIGNIFICANT_TURN_WINDOW):
            continue
        candidates.append((event,row))
    candidates.sort(key=lambda pair:(pair[0].turn_index,pair[0].importance,pair[0].id),reverse=True)
    return [{"event_id":event.id,"turn":event.turn_index,"event_type":event.event_type,
             "summary":event.summary[:240],"known_by_character_ids":list(row.known_by_character_ids)}
            for event,row in candidates[:MAX_SIGNIFICANT_EVENTS]]

def stalled_thread_hints(state,threads):
    """Director planning hints, never a new event or proof of player boredom."""
    rows=[]
    for thread in threads:
        if thread.get("state") not in {"developing","stalled","resolving"} or thread.get("child_thread_ids"):
            continue
        progress=thread.get("last_progress_turn")
        created=thread.get("created_turn")
        if type(progress) is not int or type(created) is not int:
            continue
        age=state.turn_index-max(progress,created)
        if age>=STALL_TURNS:
            rows.append({"thread_id":thread["thread_id"],"turns_since_recorded_progress":age,
                         "state":thread["state"],"last_progress_event_id":thread.get("last_progress_event_id")})
    return sorted(rows,key=lambda row:(-row["turns_since_recorded_progress"],row["thread_id"]))[:8]


# F10: voluntary face-to-face reports of retained native lifecycle occurrences.
# A report is a NEW story event, never a rewrite of the source's audience.
REPORT_PREFIX="native-report-"
REPORT_WINDOW=30
MAX_REPORT_CANDIDATES=4

def lifecycle_report_candidates(world,state,semantics):
    from hashlib import sha256
    from app.services.opportunity_rules import protagonist
    from app.services import oae2_lifecycle as lifecycle
    player=protagonist(world)
    if player is None:
        return []
    try:
        occurrences={lifecycle._event_id(r):r for r in lifecycle.records(state)}
    except (ValueError,TypeError,KeyError):
        return []
    if not occurrences:
        return []
    evidence={s.event_id:s for s in semantics}
    present={p.character_id for p in state.npc_presence
             if p.location_id==state.current_location_id}
    already_reported={source for event in state.events
        if player.id in event.known_by_character_ids and event.event_type=="story_event"
        and event.id.startswith(f"turn-{event.turn_index}-{REPORT_PREFIX}")
        for source in event.caused_by_event_ids}
    result=[]
    for event in sorted(state.events,key=lambda e:(e.turn_index,e.id),reverse=True):
        record=occurrences.get(event.id)
        row=evidence.get(event.id)
        if (record is None or row is None or event.event_type!="faction_action"
                or event.source_action_id!=event.id or record.turn!=event.turn_index
                or not 0<=state.turn_index-event.turn_index<=REPORT_WINDOW
                or event.id in already_reported or player.id in row.known_by_character_ids
                or record.actor==player.id or record.actor not in present
                or record.actor not in row.known_by_character_ids
                or record.actor not in row.participant_character_ids):
            continue
        # Exact native receipt summary, not the private accounts, resource amounts
        # or ballots. No claim about present-day ownership or authority.
        expected={"create":"成立组织：","split":"组织分立：","merge":"组织合并：",
                  "dissolve":"组织解散：","inherit":"组织负责人继任："}[record.operation]+(record.name or record.source)
        if event.summary!=expected:
            continue
        report_id=REPORT_PREFIX+sha256((event.id+"|"+player.id).encode()).hexdigest()[:32]
        result.append({"id":report_id,"summary":"组织情况报告："+expected,
            "location_id":state.current_location_id,"participant_character_ids":[record.actor,player.id],
            "known_by_character_ids":[record.actor,player.id],"caused_by_event_ids":[event.id],
            "importance":3,"inventory_effects":[],"flag_effects":[]})
        if len(result)>=MAX_REPORT_CANDIDATES:
            break
    return result

def accepted_report_proposal(proposal,candidates,participants,causes):
    """Only exact, currently co-present candidate; no additional effects."""
    matches=[c for c in candidates if c["id"]==proposal.id]
    if len(matches)!=1:
        return False
    candidate=matches[0]
    return (proposal.model_dump(mode="json")==candidate
            and set(participants)==set(candidate["participant_character_ids"])
            and list(causes)==candidate["caused_by_event_ids"])


def retained_thread_evidence(world,state,semantics,threads):
    """Older evidence only when current thread explicitly retains its identity."""
    from app.services.opportunity_rules import protagonist
    player=protagonist(world)
    if player is None:
        return []
    evidence={s.event_id:s for s in semantics}
    by_id={e.id:e for e in state.events if e.id in evidence}
    result=[]
    for thread in sorted(threads,key=lambda t:(-t.get("last_progress_turn",0),t["thread_id"])):
        if thread.get("state") not in {"developing","stalled","resolving"} or thread.get("child_thread_ids"):
            continue
        ids=list(dict.fromkeys([thread.get("last_progress_event_id",""),*reversed(thread.get("evidence_event_ids",[]))]))
        rows=[]
        for key in ids:
            event=by_id.get(key)
            if event is None or player.id not in evidence[key].known_by_character_ids:
                continue
            rows.append({"event_id":event.id,"turn":event.turn_index,"summary":event.summary[:240],
                         "known_by_character_ids":list(evidence[key].known_by_character_ids)})
            if len(rows)>=3:
                break
        if rows:
            result.append({"thread_id":thread["thread_id"],"retained_evidence":rows})
        if len(result)>=6:
            break
    return result

def accepted_visible_receipt_notices(world,before,after,semantics):
    """New, actual accepted report notices only; no old source republishing."""
    from app.services.opportunity_rules import protagonist
    player=protagonist(world)
    if player is None:
        return []
    old_ids={e.id for e in before.events}
    rows={e.event_id:e for e in semantics}
    return [e.summary for e in after.events if e.id not in old_ids
            and e.turn_index==after.turn_index
            and e.id.startswith(f"turn-{e.turn_index}-{REPORT_PREFIX}")
            and e.event_type=="story_event" and e.id in rows
            and player.id in rows[e.id].known_by_character_ids][:1]
