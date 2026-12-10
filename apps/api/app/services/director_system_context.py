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
