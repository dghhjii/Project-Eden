"""Bounded syntax-only repair of director event references.

Only unambiguous generic current-turn event aliases may be unwrapped.
Historical IDs, reserved native IDs, duplicate and unknown references
are never repaired by guessing. F3 remains the only event authority.
"""
from __future__ import annotations
from collections import Counter
import re

FAMILIES=(("events","","ev"),("npc_interactions","npc-interaction-","ni"),
          ("faction_actions","faction-action-","fa"),("npc_actions","npc-action-","na"))


def normalize_director_event_ids(delta,state):
    from app.services.state_transition import _safe_id
    turn=state.turn_index+1
    existing={e.id for e in state.events}
    rows=[]
    for field,prefix,stem in FAMILIES:
        for index,item in enumerate(getattr(delta,field)):
            raw=item.id.strip()
            canonical=f"turn-{turn}-{prefix}{_safe_id(raw)}"[:96]
            rows.append((field,index,raw,canonical,prefix,stem))
    counts=Counter(token for _,_,raw,canonical,_,_ in rows for token in {raw,canonical})
    counts.update(f"turn-{turn}-rule-{_safe_id(r.action_id)}"[:96] for r in delta.rule_actions)
    reserved=set(counts)|existing
    replacements={}
    references={}
    for field,index,raw,canonical,prefix,stem in rows:
        # The old wrapper is a current invocation's representation, not an
        # arbitrary historical prefix. Require the exact generic family stem.
        pattern=rf"turn-{turn}-{re.escape(prefix)}({stem}-[A-Za-z0-9_-]{{1,40}})"
        match=re.fullmatch(pattern,raw)
        if not match or any(counts[t]!=1 or t in existing for t in {raw,canonical}):
            continue
        alias=match.group(1)
        new_canonical=f"turn-{turn}-{prefix}{alias}"[:96]
        if alias in reserved or (new_canonical in reserved and new_canonical!=raw):
            continue
        replacements[field,index]=alias
        references[raw]=alias
        references[canonical]=alias
        reserved.update((alias,new_canonical))
    if not replacements:
        return delta
    data=delta.model_dump(mode="python")
    for (field,index),alias in replacements.items():
        data[field][index]["id"]=alias
    # Rewrite only schema-declared event references, never IDs of plans,
    # tasks, people, items, rule definitions or prose.
    for field,items in data.items():
        if not isinstance(items,list):
            continue
        for item in items:
            if not isinstance(item,dict):
                continue
            source=item.get("source_event_id")
            if isinstance(source,str) and source.strip() in references:
                item["source_event_id"]=references[source.strip()]
            causes=item.get("caused_by_event_ids")
            if isinstance(causes,list):
                item["caused_by_event_ids"]=[references.get(c.strip(),c) for c in causes]
    from app.schemas import StateDelta
    return StateDelta.model_validate(data)
