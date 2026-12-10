"""Read-only player settlement and progress projections over accepted state.

Private audit snapshots, replay inputs and hidden numerical factors are not UI
data. Only existing public event summaries and the owner's committed project
checkpoint are presented. No new replay or solver is invoked here.
"""
from collections import Counter
from app.services.state_transition import _safe_id
from app.services.ure_composition_receipts import split_composition_event
from app.services.ure_progress_checkpoint import decode_checkpoints
from app.services.world_profile import resolve_world_profile


def _group(key,title,rows):
    return {"id":key,"title":title,"rows":[{"label":k,"value":str(v)} for k,v in rows if v is not None]}


def _family(rule):
    for field,label in (
        ("reviewed_composition","组合行动"),("directed_contest","对抗"),("objective_contest","对抗"),
        ("reviewed_allocation","资源分配"),("reviewed_production","生产"),
        ("reviewed_evolution","状态演化"),("graded_check","分级检定"),("objective_check","检定"),
    ):
        if getattr(rule,field,None) is not None:
            return label
    work=getattr(rule,"objective_work",None)
    return ("长期项目" if work.kind=="progress" else "生产") if work else None


def project(world,state,owner,all_information,scope):
    package=resolve_world_profile(world.world_bible).rule_package
    actions=package.actions if package else {}
    safe=Counter(_safe_id(key) for key in actions)
    rules={_safe_id(key):rule for key,rule in actions.items() if safe[_safe_id(key)]==1}
    names={"character:"+c.id:c.name for c in world.world_bible.characters}
    names.update({"faction:"+f.id:f.name for f in world.world_bible.factions})
    places={l.id:l.name for l in world.world_bible.locations}
    event_counts=Counter(e.id for e in state.events)
    settlements=[]
    for e in reversed(state.events):
        if (event_counts[e.id]!=1 or e.event_type!="rule_action" or not e.actor_ref
                or e.source_action_id!=e.id or not (all_information or owner and owner in e.known_by_character_ids)):
            continue
        composed=split_composition_event(e.id)
        if composed:
            family="组合行动子回执" if composed[1] else "组合行动"
            title=family
        else:
            prefix=f"turn-{e.turn_index}-rule-"
            if not e.id.startswith(prefix):
                continue
            rule=rules.get(e.id[len(prefix):])
            family=_family(rule) if rule else None
            if not family:
                continue
            title=rule.label
        rows=[("类别",family),("回合",e.turn_index),("世界时间",e.world_time),
              ("行动者",names.get(e.actor_ref.storage_key,e.actor_ref.id)),
              ("地点",places.get(e.location_id,e.location_id)),
              ("对象","、".join(names.get(ref.storage_key,ref.id) for ref in e.target_refs) or None),
              ("真实已接受事件",e.summary)]
        settlements.append(_group(e.id,f"第 {e.turn_index} 回合 · {title}",rows))
    projects=[]
    for checkpoint in decode_checkpoints(state.ure_progress_checkpoints_json,world_id=world.id,scope=scope):
        identity=checkpoint.identity
        if not all_information and (not owner or identity.actor_key!="character:"+owner):
            continue
        rule=actions.get(identity.project_id)
        work=getattr(rule,"objective_work",None)
        label=rule.label if work and work.kind=="progress" else identity.project_id
        rows=[("负责人",names.get(identity.actor_key,identity.actor_key)),
              ("最近结算的进度",checkpoint.progress_witness),
              ("最近结算（世界分钟）",checkpoint.last_end_minute)]
        if work and work.kind=="progress":
            spec=package.attributes[work.output_attribute]
            actual=state.entity_attributes.get(identity.actor_key,{}).get(work.output_attribute)
            if type(actual) is int:
                rows.extend([("当前实际进度",f"{actual} {work.output_unit}"),("属性审核上限",f"{spec.maximum} {work.output_unit}" if spec.maximum is not None else None)])
                if actual!=checkpoint.progress_witness:
                    rows.append(("说明","当前属性已变化；最近检查点不代表当前进度或可继续资格。"))
        projects.append(_group(identity.actor_key+":"+identity.project_id,label,rows))
    return settlements,projects
