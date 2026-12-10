"""Bounded F10 continuity regressions, no real provider."""
from types import SimpleNamespace as NS
from app.services.director_system_context import significant_known_events, stalled_thread_hints

def world():
    return NS(protagonist_name="Player",world_bible=NS(characters=[
        NS(id="hero",name="Player"),NS(id="npc",name="NPC")]))

def event(key,turn,importance=3):
    return NS(id=key,turn_index=turn,importance=importance,event_type="faction_action",summary=key)

def sem(key,*audience):
    return NS(event_id=key,known_by_character_ids=audience)

def test_significant_events_do_not_leak_private_or_unverified_history():
    state=NS(turn_index=40,events=[event("old",9),event("known",12),event("private",40),
        event("unverified",39),event("minor",40,2),event("recent",40)])
    rows=significant_known_events(world(),state,[sem("old","hero"),sem("known","hero","npc"),
        sem("private","npc"),sem("minor","hero"),sem("recent","hero")])
    assert [r["event_id"] for r in rows]==["recent","known"]
    assert rows[1]["known_by_character_ids"]==["hero","npc"]

def test_significant_window_is_bounded_and_ordered():
    events=[event(str(n),n) for n in range(20)]
    rows=significant_known_events(world(),NS(turn_index=20,events=events),
        [sem(e.id,"hero") for e in events])
    assert len(rows)==12
    assert [r["turn"] for r in rows]==list(range(19,7,-1))

def test_five_turn_stall_only_for_current_nonterminal_leaf():
    def thread(key,progress,state="developing",children=None,created=0):
        return {"thread_id":key,"state":state,"last_progress_turn":progress,"created_turn":created,
                "child_thread_ids":children or [],"last_progress_event_id":"e"}
    threads=[thread("due",5),thread("fresh",6),thread("terminal",0,"resolved"),
             thread("parent",0,children=["child"]),thread("new",0,created=9),
             thread("stalled",2,"stalled"),thread("dormant",0,"dormant")]
    rows=stalled_thread_hints(NS(turn_index=10),threads)
    assert [r["thread_id"] for r in rows]==["stalled","due"]
    assert [r["turns_since_recorded_progress"] for r in rows]==[8,5]
