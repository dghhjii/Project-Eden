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
