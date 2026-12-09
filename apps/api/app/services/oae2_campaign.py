"""D05: finite evidence-backed political campaigns.

The existing F6 plan is a projection of small accepted campaign receipts.
D02/F6 supply actual contacts, OAE supplies actual resources, D04 alone
decides office transfer, and F7 consumes the existing goal/event record.
No parallel authority, economy, clock or model agent.
"""
from typing import Literal
from pydantic import Field, StrictInt, StrictStr
from app.domain.entities import DomainModel, EntityRef, EntityState, EntityDefinition, EntityProvenance, ComponentInstance
from app.schemas import NPCPlanRecord, NPCPlanStepRecord, NPCInteractionProposal, NPCRelationshipChangeProposal, StateDelta, WorldEventRecord

KIND="oae_campaign"
STATE="eden_oae2_campaign_receipt"
PREFIX="oae2-campaign-"
MAX_RECEIPTS=96
MAX_CAMPAIGNS=16
MAX_ACTIVE=4


class CampaignPolicy(DomainModel):
    # Bind a real F6 goal, not a fabricated political aspiration.
    goal_id: StrictStr=Field(min_length=1,max_length=64)
    interval_minutes: StrictInt=Field(default=60,ge=15,le=1440)
    prepare_minutes: StrictInt=Field(default=60,ge=15,le=1440)
    deadline_minutes: StrictInt=Field(default=1440,ge=60,le=10080)
    retry_minutes: StrictInt=Field(default=240,ge=15,le=10080)
    contacts: StrictInt=Field(default=1,ge=0,le=3)
    resource: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    minimum_resource: StrictInt=Field(default=0,ge=0,le=100)


class Receipt(DomainModel):
    turn: StrictInt=Field(ge=1)
    minute: StrictInt=Field(ge=0)
    faction: StrictStr
    actor: StrictStr
    incumbent: StrictStr
    goal: StrictStr
    office: StrictStr
    stage: Literal["start","contact","submit","won","lost","abandon"]
    campaign: StrictStr|None=None
    evidence: StrictStr|None=None
    contact: StrictStr|None=None
    accepted: bool|None=None
    location: StrictStr|None=None


def identity(r):
    from app.services.oae_operations import digest
    return PREFIX+digest(r.model_dump(mode="json"))[:40]


def records(state):
    if state is None:
        return []
    from app.services.oae_operations import clock
    rows=[]
    for row in state.entity_states:
        if row.ref.kind!=KIND and STATE not in row.components:
            continue
        if (row.ref.kind!=KIND or set(row.components)!={STATE} or row.attributes
                or row.location_ref is not None or row.components[STATE].schema_version!=1):
            raise ValueError("invalid campaign record")
        r=Receipt.model_validate(row.components[STATE].data)
        if row.ref.id!=identity(r) or r.turn>state.turn_index or r.minute>clock(state):
            raise ValueError("invalid campaign identity")
        rows.append(r)
    if len(rows)>MAX_RECEIPTS or len({r.turn for r in rows})!=len(rows):
        raise ValueError("campaign receipt capacity")
    return sorted(rows,key=lambda r:r.turn)


def runtime_definitions(world,state):
    return [EntityDefinition(ref=EntityRef(kind=KIND,id=identity(r)),name="政治计划回执",
        provenance=EntityProvenance(note="F3 accepted political campaign")) for r in records(state)]


def histories(state):
    runs={}
    for r in records(state):
        if r.stage=="start":
            if r.campaign or r.evidence or r.contact or r.accepted is not None:
                raise ValueError("invalid campaign start")
            if len(runs)>=MAX_CAMPAIGNS or any(
                    (v[0].faction==r.faction or v[0].actor==r.actor) and v[-1].stage not in {"won","lost","abandon"}
                    for v in runs.values()):
                raise ValueError("duplicate active campaign")
            if sum(v[-1].stage not in {"won","lost","abandon"} for v in runs.values())>=MAX_ACTIVE:
                raise ValueError("campaign capacity")
            runs[identity(r)]=[r]
            continue
        run=runs.get(r.campaign)
        if not run:
            raise ValueError("missing campaign start")
        first,last=run[0],run[-1]
        if ((r.actor,r.faction,r.incumbent,r.office,r.goal)!=(first.actor,first.faction,first.incumbent,first.office,first.goal)
                or r.turn<=last.turn or r.minute<last.minute or last.stage in {"won","lost","abandon"}):
            raise ValueError("invalid campaign transition")
        if r.stage=="contact":
            if (last.stage not in {"start","contact"} or not r.contact or r.contact in {r.actor,r.incumbent}
                    or r.accepted is None or not r.evidence
                    or any(x.contact==r.contact for x in run) or sum(x.stage=="contact" for x in run)>=3):
                raise ValueError("invalid campaign contact")
        elif r.stage=="submit":
            if last.stage not in {"start","contact"} or not r.evidence or r.contact or r.accepted is not None:
                raise ValueError("invalid campaign motion")
        elif r.stage in {"won","lost"}:
            if last.stage!="submit" or not r.evidence or r.contact or r.accepted is not None:
                raise ValueError("invalid campaign feedback")
        elif r.stage=="abandon":
            if last.stage=="submit" or r.evidence or r.contact or r.accepted is not None:
                raise ValueError("submitted motion must resolve independently")
        run.append(r)
    return runs


def validate_continuation(before,after):
    old,new=records(before),records(after)
    if new[:len(old)]!=old or len(new)-len(old)>1 or any(r.turn!=after.turn_index for r in new[len(old):]):
        raise ValueError("campaign history cannot be rewritten")


def is_campaign_plan(plan):
    return plan.id.startswith(PREFIX)


def _plan(run,state):
    first,last=run[0],run[-1]
    retained={e.id for e in state.events}
    completed=last.stage=="won"
    terminal=last.stage in {"won","lost","abandon"}
    submission=next((r for r in run if r.stage=="submit"),None)
    # Only the actual D04 submission/result advances these steps.
    rows=[("prepare","筹备与争取支持",submission),
          ("motion","提出治理议案",submission),
          ("result","等待制度结算",last if last.stage in {"won","lost"} else None)]
    steps=[]
    for i,(key,title,done) in enumerate(rows):
        success=bool(done)
        phase="completed" if success else "cancelled" if terminal else "pending"
        if key=="result" and last.stage=="lost":
            phase="cancelled"
        step_source=identity(done) if done else ""
        steps.append(NPCPlanStepRecord(id=key,title=title,action_type="other",
            depends_on_step_ids=[rows[i-1][0]] if i else [],
            status=phase,progress=100 if phase=="completed" else 0,
            last_event_id=step_source if step_source in retained else "",
            created_turn=first.turn,updated_turn=done.turn if done else last.turn))
    active="" if terminal else ("result" if submission else "prepare")
    return NPCPlanRecord(id=identity(first),character_id=first.actor,goal_id=first.goal,
        title="政治计划：争取现任职位",rationale="依据本人的利益、已知关系与真实制度机会筹备。",
        status="completed" if completed else "abandoned" if terminal else "active",
        status_reason={"won":"治理成功","lost":"治理未通过，保留原有制度事实","abandon":"资格、资源或期限不再满足"}.get(last.stage,""),
        steps=steps,current_step_id=active,last_event_id=identity(last) if identity(last) in retained else "",
        created_turn=first.turn,updated_turn=last.turn)


def _goal(state,actor,goal):
    matches=[g for g in state.npc_goals if (g.character_id,g.goal_id)==(actor,goal)]
    return matches[0] if len(matches)==1 else None


def _config(world,fid):
    from app.services.oae_organization import policies
    p=policies(world).get(fid)
    return p.campaign if p else None


def _event(world,state,r,run):
    # Intent and progress belong to the aspirant only. Actual social and
    # governance receipts carry their own independent audience.
    summary={"start":"开始筹备政治计划。","contact":"一次接触已核实，"+("对方愿意合作。" if r.accepted else "对方未接受合作。"),
        "submit":"筹备完成，已提出正式治理议案。","won":"政治计划成功，制度权限已经变更。",
        "lost":"政治计划失利，将重新评估后续行动。","abandon":"政治计划暂时放弃，等待新机会。"}[r.stage]
    retained={e.id for e in state.events}
    sources=[identity(run[-1])] if run else []
    if r.evidence:
        sources.append(r.evidence)
    return WorldEventRecord(id=identity(r),turn_index=r.turn,summary=summary,event_type="npc_action",
        actor_ref=EntityRef(kind="character",id=r.actor),
        target_refs=[EntityRef(kind="faction",id=r.faction),EntityRef(kind="character",id=r.incumbent)],
        source_action_id=identity(r),location_id=r.location,
        participant_character_ids=[r.actor],known_by_character_ids=[r.actor],
        caused_by_event_ids=[key for key in sources if key in retained],
        day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time,importance=3)


def _append(world,state,r,run):
    from app.services.oae_operations import append_receipt
    result=state.model_copy(deep=True)
    event=_event(world,result,r,run)
    result.entity_states.append(EntityState(ref=EntityRef(kind=KIND,id=identity(r)),
        components={STATE:ComponentInstance(type_id=STATE,data=r.model_dump(mode="json"))}))
    append_receipt(result,event)
    plan=_plan([*run,r],result)
    result.npc_plans=[p for p in result.npc_plans if p.id!=plan.id]+[plan]
    goal=_goal(result,r.actor,r.goal)
    if goal is not None and goal.status=="active":
        # Only real accepted milestones increase the F6 goal. Failure leaves
        # the goal open for a later reviewed replan, not a fictitious success.
        progress={"start":10,"contact":25,"submit":60,"won":100}.get(r.stage,goal.progress)
        if progress>goal.progress:
            goal.progress=progress
            goal.status="completed" if r.stage=="won" else "active"
        goal.current_step=plan.status_reason or {"start":"筹备","contact":"争取支持","submit":"等待治理结果","won":"取得职位"}.get(r.stage,"重新评估")
        goal.last_event_id=event.id
        goal.last_updated_turn=r.turn
    return result,event


def _contact(world,state,first,target):
    """F6's existing real interaction and directed relationship consumer.

    Candidate selects by own evidence; target independently decides using
    their own attitude. A refusal is not an affirmative ballot.
    """
    from app.services.oae2_membership import _trust,_relation
    from app.services.oae2_lifecycle import _location
    from app.services.oae_local_decision import _personal
    from app.services.oae_operations import digest
    from app.services.state_transition import StateTransitionService
    person=next(c for c in world.world_bible.characters if c.id==target)
    attitude=_trust(state,target,first.actor)
    loyalty=_trust(state,target,first.incumbent)
    consent=attitude+_personal(person,state,"internal_reform")-max(0,loyalty)//2>=0
    # The target owns the response; nobody may answer for the player.
    location=_location(world,state,target)
    alias="campaign-contact-"+digest([identity(first),target,state.turn_index])[:24]
    event_id=f"turn-{state.turn_index}-npc-interaction-{alias}"
    proposal=NPCInteractionProposal(id=alias,actor_character_id=target,target_character_id=first.actor,
        location_id=location,interaction_type="cooperation" if consent else "conversation",
        summary="两人讨论组织事务；"+("对方愿意继续合作。" if consent else "对方保留自己的意见。"))
    relation=_relation(state,target,first.actor)
    changes=[]
    if consent and person.simulation_tier=="supporting" and (relation is not None or len(state.npc_relationships)<500):
        changes=[NPCRelationshipChangeProposal(source_character_id=target,target_character_id=first.actor,
            change="trust_increase",source_event_id=event_id)]
    result,_=StateTransitionService.apply_legacy_delta(world,state,StateDelta(time_advance_minutes=0,
        npc_interactions=[proposal],npc_relationship_changes=changes),state.turn_index,
        allow_npc_relationship_changes=True)
    event=next((e for e in result.events if e.id==event_id),None)
    if event is None or set(event.participant_character_ids)!={target,first.actor}:
        raise ValueError("contact was not accepted by F3")
    if changes:
        updated=_relation(result,target,first.actor)
        if updated is None or updated.last_event_id!=event_id or updated.trust!=min(100,(relation.trust if relation else 0)+3):
            raise ValueError("contact relationship change was not accepted")
    return result,event,consent


def _busy(state):
    return {actor for e in state.events if e.turn_index==state.turn_index
        and e.event_type in {"npc_action","npc_interaction","faction_action","rule_action"} for actor in e.participant_character_ids}


def _action(world,previous,state,*,scope):
    from app.services.npl3_spawn import project_world
    from app.services.npl3_life import dead
    from app.services.oae2_lifecycle import _player,_location,retired
    from app.services.oae2_membership import _trust,_relation
    from app.services.oae2_governance import history,identity as gov_id,_motion,settle
    from app.services.oae_organization import policies,organization_roster,permitted
    from app.services.oae_local_decision import _personal
    from app.services.oae_operations import clock
    from app.services.actor_evidence import actor_known_events
    if state.turn_index!=previous.turn_index+1 or not 0<clock(state)-clock(previous)<=720:
        return state,None
    raw=world.world_bible.mechanics.get("eden_oae_organizations",{}).get("organizations",{})
    if not records(state) and not any(isinstance(p,dict) and p.get("campaign") for p in raw.values()):
        return state,None
    world=project_world(world,state)
    configs=policies(world)
    runs=histories(state)
    motions,_,closed=history(state)
    now=clock(state)
    people={c.id:c for c in world.world_bible.characters}
    player=_player(world)
    from app.services.oae2_opportunity import active_actors,merit
    busy=_busy(state)|active_actors(state)
    active={key:run for key,run in runs.items() if run[-1].stage not in {"won","lost","abandon"}}
    def make(first,key,stage,**extra):
        return Receipt(turn=state.turn_index,minute=now,actor=first.actor,faction=first.faction,
            incumbent=first.incumbent,goal=first.goal,office=first.office,stage=stage,campaign=key,
            location=_location(world,state,first.actor),**extra)
    # Feedback consumes an actual accepted D04 outcome, including a rejected
    # motion. An accepted office change is not inferred from text.
    for key,run in active.items():
        first,last=run[0],run[-1]
        if last.stage=="submit":
            resolution=closed.get(last.evidence)
            if resolution is None:
                continue
            result_id=gov_id(resolution)
            if not any(e.id==result_id for e in actor_known_events(state,first.actor)):
                continue
            stage="won" if resolution.status=="passed" else "lost"
            return _append(world,state,make(first,key,stage,evidence=result_id),run)
    if any(e.turn_index==state.turn_index and e.id.startswith(("oae2-life-","oae2-social-","oae2-gov-","oae2-politics-","oae2-authority-",PREFIX))
           for e in state.events):
        return state,None
    for key,run in sorted(active.items(),key=lambda x:(x[1][-1].turn,x[0])):
        first,last=run[0],run[-1]
        if last.stage=="submit":
            continue
        fid,actor=first.faction,first.actor
        rule=_config(world,fid)
        goal=_goal(state,actor,first.goal)
        members,offices=organization_roster(world,state,fid) if fid in configs else (set(),{})
        if (rule is None or retired(state,fid) or actor not in members or dead(world,state,actor)
                or offices.get(first.incumbent)!=first.office or offices.get(actor)==first.office
                or goal is None or goal.status!="active" or now>=first.minute+rule.deadline_minutes):
            return _append(world,state,make(first,key,"abandon"),run)
        if actor in busy or not _location(world,state,actor):
            continue
        contacts=[r for r in run if r.stage=="contact"]
        if len(contacts)<rule.contacts:
            voters=set(configs[fid].governance.weights)|members
            candidates=[x for x in sorted(voters&members) if x not in {actor,first.incumbent,player}
                and x not in busy and not dead(world,state,x)
                and people[x].simulation_tier=="supporting"
                and not any(c.contact==x for c in contacts)
                and _relation(state,actor,x) is not None and _trust(state,actor,x)>=0
                and _location(world,state,x)==_location(world,state,actor)]
            if candidates:
                target=min(candidates,key=lambda x:(-_trust(state,actor,x),x))
                result,event,consent=_contact(world,state,first,target)
                return _append(world,result,make(first,key,"contact",contact=target,evidence=event.id,accepted=consent),run)
        if now<first.minute+rule.prepare_minutes or len(contacts)<rule.contacts:
            continue
        if rule.resource:
            if not permitted(world,state,fid,actor,"internal_reform"):
                continue
            row=next(r for r in state.faction_states if r.faction_id==fid)
            if row.resource_levels.get(rule.resource,0)<rule.minimum_resource:
                continue
            # Existing production/trade is the only source of new resources.
            # Require a personally known accepted organizational occurrence.
            ref=EntityRef(kind="faction",id=fid)
            from app.services.oae2_opportunity import records as work_records,identity as work_id
            known=actor_known_events(state,actor)
            productive={work_id(r) for r in work_records(state) if r.stage=="success" and r.faction==fid
                        and r.changes.get(rule.resource,0)>0 and r.net>0}
            if not any(e.turn_index>=first.turn and (e.actor_ref==ref and e.id.startswith("oae-shift-")
                       or e.id in productive) for e in known):
                continue
        if any(o.faction==fid and k not in closed for k,o in motions.items()):
            continue
        try:
            result,event=settle(world,state,actor,("transfer",(fid,first.incumbent,actor)),scope=scope,autonomous=True)
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            continue
        return _append(world,result,make(first,key,"submit",evidence=event.id),run)
    if len(active)>=MAX_ACTIVE or len(runs)>=MAX_CAMPAIGNS or len(state.npc_plans)>=50:
        return state,None
    journal=records(state)
    if len(journal)+sum(5-len(run) if len(run)<5 else 1 for run in active.values())+6>MAX_RECEIPTS:
        return state,None
    fids=sorted(fid for fid,p in configs.items() if p.campaign and p.governance and p.governance.autonomous and not retired(state,fid))
    if not fids:
        return state,None
    offset=state.turn_index%len(fids)
    candidates=[]
    for fid in (fids[offset:]+fids[:offset])[:4]:
        p=configs[fid]
        rule=p.campaign
        if (p.governance.mode=="appointment" or now//rule.interval_minutes==clock(previous)//rule.interval_minutes
                or any(run[0].faction==fid for run in active.values())
                or any(o.faction==fid and k not in closed for k,o in motions.items())):
            continue
        members,offices=organization_roster(world,state,fid)
        for actor in sorted(members)[:16]:
            goal=_goal(state,actor,rule.goal_id)
            if (actor==player or actor in busy or dead(world,state,actor) or people[actor].simulation_tier=="background"
                    or goal is None or goal.status!="active" or not _location(world,state,actor)
                    or any(p.character_id==actor and p.status in {"active","paused"} for p in state.npc_plans)
                    or any(run[0].actor==actor and now-run[-1].minute<rule.retry_minutes for run in runs.values())):
                continue
            for incumbent,office in sorted(offices.items())[:8]:
                earned=merit(state,fid,actor,viewer=actor) if p.merit else 0
                eligible_merit=bool(p.merit and earned>=p.merit.nomination_minimum
                    and p.offices[office].rank>(p.offices[offices[actor]].rank if actor in offices else 0))
                if (incumbent==actor or offices.get(actor)==office
                        or not eligible_merit and (_relation(state,actor,incumbent) is None
                            or _trust(state,actor,incumbent)>=-20)):
                    continue
                try:
                    _motion(world,state,actor,"transfer",(fid,incumbent,actor))
                except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
                    continue
                own=p.offices.get(offices.get(actor,""))
                gain=p.offices[office].rank-(own.rank if own else 0)
                from app.services.npl31_incentives import scaled
                perceived=scaled(world,state,actor,fid,"system.organization.campaign_gain_bp",gain)
                score=perceived+_personal(people[actor],state,"internal_reform")-p.decision.action_cost+max(0,earned)
                if score>0:
                    candidates.append((-score,fid,actor,incumbent,office,rule.goal_id))
    if not candidates:
        return state,None
    _,fid,actor,incumbent,office,goal=min(candidates)
    r=Receipt(turn=state.turn_index,minute=now,faction=fid,actor=actor,incumbent=incumbent,
        goal=goal,office=office,stage="start",location=_location(world,state,actor))
    return _append(world,state,r,[])


def candidate_state(world,previous,state,*,scope):
    return _action(world,previous,state,scope=scope)


def validate_snapshot(world,state):
    runs=histories(state)
    plans={p.id:p for p in state.npc_plans if is_campaign_plan(p)}
    if set(plans)!=set(runs) or sum(is_campaign_plan(p) for p in state.npc_plans)!=len(plans):
        raise ValueError("political plan projection mismatch")
    if not runs:
        return
    from app.services.npl3_spawn import project_world
    from app.services.oae2_governance import history,identity as gov_id
    world=project_world(world,state)
    motions,_,closed=history(state)
    events={e.id:e for e in state.events}
    people={c.id for c in world.world_bible.characters}
    for key,run in runs.items():
        first=run[0]
        rule=_config(world,first.faction)
        if (rule is None or first.goal!=rule.goal_id or first.actor==first.incumbent
                or not {first.actor,first.incumbent}<=people
                or sum(r.stage=="contact" for r in run)>rule.contacts or plans[key]!=_plan(run,state)):
            raise ValueError("invalid political campaign binding")
        for i,r in enumerate(run):
            ev=events.get(identity(r))
            if ev is None:
                if len(state.events)<200 or r.turn>=state.turn_index:
                    raise ValueError("missing accepted campaign receipt")
            elif (ev.turn_index!=r.turn or (ev.day_index-1)*1440+ev.minute_of_day!=r.minute
                    or ev.event_type!="npc_action" or ev.actor_ref!=EntityRef(kind="character",id=r.actor)
                    or ev.known_by_character_ids!=[r.actor] or ev.participant_character_ids!=[r.actor]
                    or ev.source_action_id!=ev.id or ev.location_id!=r.location
                    or ev.target_refs!=[EntityRef(kind="faction",id=r.faction),EntityRef(kind="character",id=r.incumbent)]):
                raise ValueError("invalid campaign event evidence")
            if r.stage=="contact":
                contact=events.get(r.evidence)
                if (r.contact not in people or contact is None and (len(state.events)<200 or r.turn>=state.turn_index)
                        or contact is not None and (contact.turn_index!=r.turn or contact.event_type!="npc_interaction"
                            or contact.actor_ref!=EntityRef(kind="character",id=r.contact)
                            or set(contact.participant_character_ids)!={r.actor,r.contact})):
                    raise ValueError("invalid campaign contact evidence")
            if r.stage=="submit":
                motion=motions.get(r.evidence)
                if (motion is None or motion.turn!=r.turn or motion.faction!=r.faction or motion.actor!=r.actor
                        or motion.motion.operation!="transfer" or motion.motion.candidate!=r.actor
                        or motion.motion.incumbent!=r.incumbent or motion.motion.office!=r.office
                        or r.minute<first.minute+rule.prepare_minutes
                        or sum(x.stage=="contact" for x in run[:i])<rule.contacts):
                    raise ValueError("campaign lacks actual governance proposal")
            if r.stage in {"won","lost"}:
                resolution=closed.get(run[i-1].evidence)
                if (resolution is None or gov_id(resolution)!=r.evidence or resolution.turn>r.turn
                        or (resolution.status=="passed")!=(r.stage=="won")):
                    raise ValueError("campaign lacks actual governance outcome")
