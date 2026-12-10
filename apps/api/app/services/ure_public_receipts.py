"""Bounded public feedback from already accepted F3 settlement.

No new receipt authority, solver call, hidden balances or historical backfill.
"""
from collections import Counter


def accepted_trace(rule,before,after,minutes,outcome,*,production=None):
    if rule is None:
        return ""
    allocation=getattr(rule,"reviewed_allocation",None)
    reviewed_production=getattr(rule,"reviewed_production",None)
    evolution=getattr(rule,"reviewed_evolution",None)
    parts=[]
    if allocation:
        key=allocation.resource_attribute
        a,b=before.get(key),after.get(key)
        parts=["Allocation-v1","minutes="+str(minutes),"outcome="+outcome]
        if type(a) is int and type(b) is int:
            parts.append(f"实际分出={a-b} {allocation.resource_unit}")
    elif reviewed_production:
        parts=["Production-v"+str(reviewed_production.version),"minutes="+str(minutes),"outcome="+outcome]
        if production is not None:
            parts.append("实际批次="+str(len(production.batches)))
            counts=Counter(x.grade for x in production.batches)
            parts.append("批次等级="+",".join(f"{k}:{v}" for k,v in sorted(counts.items())))
        # No current inventory balances, private quality weights, RNG or
        # preflight inputs in an event that co-present bystanders may know.
        if reviewed_production.version==1:
            keys={reviewed_production.input_attribute,reviewed_production.output_attribute}
        else:
            keys={x.attribute for grade in reviewed_production.outcomes for x in (*grade.inputs,*grade.outputs)}
        changes=[f"{key}:{after[key]-before[key]:+d}" for key in sorted(keys)
                 if type(before.get(key)) is int and type(after.get(key)) is int and before[key]!=after[key]]
        if changes:
            # Bound the optional witness, retain a well-formed public suffix.
            shown=[]
            for change in changes:
                if len("；".join(parts))+len(",".join(shown+[change]))>330:
                    break
                shown.append(change)
            if shown:
                parts.append("实际资源净变化="+",".join(shown))
            if len(shown)<len(changes):
                parts.append("其余变化项="+str(len(changes)-len(shown)))
    elif evolution:
        # The reviewed owner can be an NPC/faction. No private owner balance.
        parts=["Evolution-v1","minutes="+str(minutes),"outcome="+outcome]
    return "【URE "+"；".join(parts)+"】" if parts else ""
