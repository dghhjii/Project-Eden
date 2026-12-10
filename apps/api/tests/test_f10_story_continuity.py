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


def test_native_report_real_f3_acceptance_and_rejection():
    from app.schemas import StateDelta, WorldEventProposal
    from app.services.state_transition import StateTransitionService
    from app.services.event_semantics import retained_event_semantics
    from app.services.director_system_context import lifecycle_report_candidates
    from test_oae2_lifecycle import case, autonomous
    w,initial=case()
    state,source=autonomous(w,initial)
    assert source is not None and "hero" not in source.known_by_character_ids
    candidates=lifecycle_report_candidates(w,state,retained_event_semantics(w,state))
    assert len(candidates)==1
    candidate=candidates[0]
    assert candidate["caused_by_event_ids"]==[source.id]
    assert candidate["participant_character_ids"]==["mira","hero"]

    def apply(proposal):
        return StateTransitionService.apply_with_outcome(w,state,
            StateDelta(time_advance_minutes=0,events=[WorldEventProposal.model_validate(proposal)]),
            state.turn_index+1)

    bad={**candidate,"summary":"伪造的资金和股权结算"}
    rejected=apply(bad)
    assert not any(e.id.endswith(candidate["id"]) for e in rejected.state.events)
    assert any("组织情况报告" in warning for warning in rejected.warnings)
    bad={**candidate,"participant_character_ids":["worker","hero"],
         "known_by_character_ids":["worker","hero"]}
    rejected=apply(bad)
    assert not any(e.id.endswith(candidate["id"]) for e in rejected.state.events)

    result=apply(candidate)
    assert result.status=="accepted",result.warnings
    report,=[e for e in result.state.events if e.id.endswith(candidate["id"])]
    assert report.summary==candidate["summary"]
    assert report.caused_by_event_ids==[source.id]
    assert set(report.known_by_character_ids)=={"hero","mira"}
    assert next(e for e in result.state.events if e.id==source.id)==source
    assert not lifecycle_report_candidates(w,result.state,retained_event_semantics(w,result.state))
    # Presence is a prerequisite, not a remote disclosure capability.
    distant=state.model_copy(deep=True)
    distant.npc_presence=[p for p in distant.npc_presence if p.character_id!="mira"]
    assert not lifecycle_report_candidates(w,distant,retained_event_semantics(w,distant))


def test_retained_thread_evidence_requires_active_identity_and_player_knowledge():
    from app.services.director_system_context import retained_thread_evidence
    state=NS(turn_index=100,events=[event("old",2),event("recent",99),event("private",99)])
    def thread(key,state="developing",children=None):
        return {"thread_id":key,"state":state,"last_progress_turn":99,
            "last_progress_event_id":"recent","evidence_event_ids":["old","missing","private"],
            "child_thread_ids":children or []}
    rows=retained_thread_evidence(world(),state,[sem("old","hero"),sem("recent","hero"),
        sem("private","npc")],[thread("active"),thread("terminal","resolved"),thread("parent",children=["child"])])
    assert len(rows)==1 and rows[0]["thread_id"]=="active"
    assert [r["event_id"] for r in rows[0]["retained_evidence"]]==["recent","old"]
