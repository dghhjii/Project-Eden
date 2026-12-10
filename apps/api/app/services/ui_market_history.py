"""Bounded economic history from retained accepted AME events and last receipt.
No new persistence, replay, synthetic period reconstruction, or hidden metrics.
"""
import re
from app.services import ame_market as ame
from app.services.actor_evidence import eligible_retained_events,actor_known_events
from app.services.oae_organization import organization_roster,permitted

_PHASE={"balanced":"均衡","shortage":"短缺","overproduction":"过剩","recession":"衰退","recovery":"复苏"}


def project(world,state,owner,all_information):
    events=eligible_retained_events(state) if all_information else actor_known_events(state,owner)
    entries=ame.configurations(world,state)
    by={}
    for ev in events:
        ref=ev.actor_ref
        if (not ref or ref.kind!=ame.KIND or ref.id not in entries or ev.event_type!="story_event"
                or ev.source_action_id!=ev.id or not re.fullmatch(r"ame-period-[0-9a-f]{40}",ev.id)):
            continue
        name=entries[ref.id][0].name
        # Existing F3-generated summaries carry exact public aggregate amounts.
        # Do not derive a value from unrelated narration or invent older balances.
        pattern=re.escape(name)+r"：参考价(\d+)，市场购入(\d+)、售出(\d+)、消费缺口(\d+)，自用缺口(\d+)。"
        m=re.match(pattern,ev.summary)
        if not m:
            continue
        values=[int(x) for x in m.groups()]
        macro=re.search(r"经济状态：(balanced|shortage|overproduction|recession|recovery)，就业指数(\d+)%。",ev.summary)
        by.setdefault(ref.id,[]).append({"id":ev.id,"turn":ev.turn_index,"time":ev.world_time,
            "price":values[0],"bought":values[1],"sold":values[2],"unmet":values[3],"household_shortfall":values[4],
            "phase":_PHASE[macro[1]] if macro else None,"employment_percent":int(macro[2]) if macro else None})
    result=[]
    for key,entry in sorted(entries.items()):
        e,s,_,fp=entry
        p=ame._pool(state,e,s,fp)
        facts={}
        for metric in ("price","unmet","employment_bp","population","household_shortfall","credit_balance","arrears","policy_active"):
            if metric not in ame.metric_keys(s):
                continue
            try:
                facts[metric]=(ame._evolution_metrics(s,p) if metric in ame.evolution_keys(s) else ame._metrics(p))[metric] if all_information else ame._metric(world,state,owner,entry,metric,pool=p)
            except (ValueError,TypeError,KeyError,StopIteration):
                continue
        points=sorted(by.get(key,[]),key=lambda row:row["turn"])[-60:]
        if not facts and not points:
            continue
        last=p.last
        prior={**(last.prior_metrics or {}),**last.evolution_before} if last else {}
        comparisons=[{"metric":k,"before":prior[k],"after":v} for k,v in facts.items() if k in prior]
        # For latest-period accounts, only actual management authority grants
        # private organization-level balances and net cash/resource changes.
        flows=[]
        if last:
            for fid,change in sorted(last.changes.items()):
                if all_information or (owner and owner in organization_roster(world,state,fid)[0]
                        and permitted(world,state,fid,owner,"internal_reform")):
                    flows.append({"id":fid,"name":next((f.name for f in world.world_bible.factions if f.id==fid),fid),
                                  "goods":change.goods,"cash":change.cash})
        result.append({"id":key,"name":e.name,"resource":s.resource,
            "points":points,"period":last.period if last and facts else None,
            "comparisons":comparisons,"flows":flows})
    return result
