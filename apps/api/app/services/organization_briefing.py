"""Local, read-only briefings. No inferred cash, permission or settlement."""
from collections import Counter
import re

from app.services.oae_organization import CONFIG, policies, permitted, organization_roster
from app.services.oae2_lifecycle import _player, _location
from app.services.oae2_opportunity import records, _demand
from app.services.oae_operations import clock, pause_key
from app.services import urs_rights as rights, urs_transactions as tx


def _owner_accounts(world, state, player, configured):
    if not any(p.owner_briefings for p in configured.values()):
        return {}
    accounts = {}
    for _, pool in rights.current_entries(world, state).values():
        fid = pool.target.id
        if (pool.target.kind != "faction" or fid not in configured or not configured[fid].owner_briefings
                or pool.mode != "share" or "ownership" not in pool.rights or not pool.cash_attribute
                or not any(h.holder.storage_key == "character:"+player and h.units>0 for h in pool.holders)):
            continue
        actor = tx.actor_for(world,state,pool,pool.target)
        if actor and actor != player:
            accounts[fid] = (actor,pool.cash_attribute)
    return accounts


def briefings(world, state, *, speaker=None):
    """A holder sees only explicitly reviewed aggregates via the current representative."""
    if not world.world_bible.mechanics.get(CONFIG):
        return []
    player = _player(world)
    if not player or not state.current_location_id:
        return []
    people = {c.id:c for c in world.world_bible.characters}
    names = Counter(c.name for c in people.values())
    configured = policies(world)
    accounts = _owner_accounts(world,state,player,configured)
    work = records(state)
    result = []
    for row in state.faction_states:
        fid = row.faction_id
        if fid not in configured:
            continue
        policy = configured[fid]
        manager = player in row.member_character_ids and permitted(world,state,fid,player,"internal_reform")
        actor, account = accounts.get(fid,(None,None))
        if not manager and not actor:
            continue
        if not actor:
            members, offices = organization_roster(world,state,fid)
            eligible = [a for a in sorted(members) if a!=player and a in people and a in offices
                        and (not speaker or people[a].name==speaker)
                        and _location(world,state,a)==state.current_location_id
                        and permitted(world,state,fid,a,"internal_reform")]
            if not eligible:
                continue
            actor = eligible[0]
        if (actor not in people or names[people[actor].name]!=1 or (speaker and people[actor].name!=speaker)
                or _location(world,state,actor)!=state.current_location_id):
            continue
        name=next((f.name for f in world.world_bible.factions if f.id==fid),None)
        if not name:
            continue
        today = [r for r in work if r.faction==fid and r.stage=="success"
                 and (state.day_index-1)*1440<=r.minute<=clock(state) and actor in r.audience
                 and (fid in accounts or player in r.audience)]
        count = Counter(policy.opportunities[r.opportunity].title for r in today
                        if r.opportunity in policy.opportunities)
        summary = dict(organization=name,speaker=people[actor].name,day=state.day_index,
                       through_turn=state.turn_index,completed_in_retained_reports=len(today),
                       by_project=dict(count))
        if account:
            amount=state.entity_attributes.get("faction:"+fid,{}).get(account)
            if type(amount) is int:
                from app.services.world_profile import resolve_world_profile
                package=resolve_world_profile(world.world_bible).rule_package
                attr=package.attributes.get(account) if package else None
                if attr:
                    summary.update(account=attr.label,balance=amount,unit=attr.unit or "")
        if not today and "balance" not in summary and not manager:
            continue
        result.append((summary,fid,actor,today,manager,account))
        if len(result)>=3:
            break
    return result


def statement(summary, *, include_balance=True):
    parts=[]
    if include_balance and "balance" in summary:
        parts.append(f'{summary["account"]}余额 {summary["balance"]:,} {summary["unit"]}'.strip())
    if summary["by_project"]:
        details="、".join(f"{k} {v} 项" for k,v in summary["by_project"].items())
        parts.append(f'今日留存的完工回执共 {summary["completed_in_retained_reports"]} 项（{details}）')
    return "，".join(parts)


def _reconcile(text,summary):
    """Correct definite present-tense conflicts, never extrapolate unavailable facts."""
    if summary.get("balance",0)>0:
        text=re.sub(r"(^|[，。；！？])(?:(?:公司|企业)(?:账面现金|账户余额|现金余额|账上现金)|账面现金)"
                    r"(?:仍然|仍|还|依然)?(?:为|是)?(?:零|0)(?:元)?(?=[，。；！？]|$)"
                    r"(?:，(?:这笔钱没进公司账|这两句不冲突|[^，。；！？]{1,36}已结算，钱没进公司账))?",
                    lambda m:m[1]+f'公司{summary["account"]}余额为{summary["balance"]:,}{summary["unit"]}',text)
    total=summary["completed_in_retained_reports"]
    if total and summary["by_project"]:
        # A model may list the two categories as the entire day's production.
        text=re.sub(r"今天(?:公司|企业)(?:主动|已经|共|总共|一共)?完成[^。！？]{0,12}只有[一二两三四五六七八九十0-9]+[项件次][^。！？]*",
                    lambda _:statement(summary,include_balance=False),text)
    return text


def briefing_notices(world, before, state, turn, question, interaction, choices=None):
    """Use the accepted snapshot, including any work completed during this turn."""
    if clock(state)<clock(before):
        return turn, []
    notices=[]
    follow_up=None
    reports=briefings(world,state)
    for summary,fid,actor,today,manager,account in reports:
        speaker=summary["speaker"]
        report=statement(summary)
        asking=interaction and turn.speaker_name==speaker
        relevant=re.search(r"余额|账面|资金状态|公司现金|完成|进度|回执|台账|主动|返单|交付",question)
        if asking and report and (relevant or re.search(r"余额|账面现金|完成|有回执",turn.dialogue)):
            notices.append(f'{summary["organization"]}核对 · {report}。')
            if sum(r[2]==actor for r in reports)==1:
                text=_reconcile(turn.dialogue,summary)
                if text!=turn.dialogue:
                    turn=turn.model_copy(update={"dialogue":text})
        if state.flags.get(pause_key(fid))=="paused":
            continue
        # A fresh receipt can lead to a budget discussion even if no production
        # recipe exists. The proposal conveys no spending authority.
        if account and "balance" in summary:
            old=before.entity_attributes.get("faction:"+fid,{}).get(account)
            if type(old) is int and summary["balance"]>old:
                follow_up=f"我找{speaker}讨论新增资金的用途和预算，请先提出备选方案。"
                notices.append(f'{speaker}提议 · {summary["organization"]}账户新增 {summary["balance"]-old:,} {summary["unit"]}。要不要先讨论用途和预算？')
                break
        if clock(state)==clock(before):
            continue
        if today and today[-1].turn==state.turn_index and len(today) in (1,3,6,12,24):
            follow_up=f"我找{speaker}谈谈今天已经完成的工作。"
            notices.append(f'{speaker}主动汇报 · {summary["organization"]}今日已有 {len(today)} 项完工回执。')
            break
        if (manager and clock(state)//120!=clock(before)//120
                and permitted(world,state,fid,actor,"internal_reform")):
            row=next(r for r in state.faction_states if r.faction_id==fid)
            stocks=row.resource_levels
            # Prefer a concrete unmet input over generic inventory advice.
            for rule in policies(world)[fid].opportunities.values():
                if not rule.outputs.keys() <= stocks.keys() or not _demand(rule,stocks):
                    continue
                missing = [f"{k}还差{v-stocks[k]}" for k,v in rule.inputs.items()
                           if k in stocks and stocks[k]<v]
                if missing:
                    follow_up=f"我找{speaker}讨论「{rule.title}」的补给缺口，请先列出方案。"
                    notices.append(f'{speaker}建议 · 「{rule.title}」仍有需求，按一次用量计算，{"、".join(missing)}。要不要讨论补给方案？')
                    break
            if follow_up:
                break
            if len(stocks)>=2:
                low=min(stocks,key=stocks.get)
                high=max(stocks,key=stocks.get)
                if stocks[low]<30 and stocks[high]-stocks[low]>=25:
                    follow_up=f"我找{speaker}讨论补给缺口，听听有哪些可行的调配方案。"
                    notices.append(f'{speaker}建议 · {low}只剩{stocks[low]}，{high}还有{stocks[high]}。要不要开会评估补给和调配？')
                    break
    if follow_up and choices is not None and len(follow_up)<=120:
        from app.schemas import Choice
        choices[:] = [c for c in choices if c.id!="office-briefing-talk"]
        choices.insert(0,Choice(id="office-briefing-talk",label=follow_up,intent="dialogue"))
    return turn,notices
