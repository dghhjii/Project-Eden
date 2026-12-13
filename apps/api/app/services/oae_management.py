"""Exact player-issued organization commands. Read views never grant authority."""
import re

from app.domain.entities import EntityRef
from app.schemas import WorldEventRecord
from app.services.oae_organization import policies, organization_roster, permitted
from app.services.oae_operations import pause_key, digest, append_receipt


def parse_command(text):
    if not text.startswith("组织 "):
        return None
    match = re.fullmatch(r"组织 (\S{1,64}) (查看|会议|暂停|恢复|审批 [A-Za-z0-9_-]{1,64})", text.strip())
    if not match:
        return ("", "")
    return match.groups()


def _player(world):
    ids = [c.id for c in world.world_bible.characters if c.name == world.protagonist_name]
    return ids[0] if len(ids) == 1 else None


def organization_view(world, state, faction_id):
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    configured = policies(world)
    player = _player(world)
    if faction_id not in configured or player is None:
        return None
    members, offices = organization_roster(world, state, faction_id)
    if player not in members:
        return None
    row = next(r for r in state.faction_states if r.faction_id == faction_id)
    manage = permitted(world, state, faction_id, player, "internal_reform")
    ref = EntityRef(kind="faction", id=faction_id)
    known = [e for e in state.events if (e.actor_ref == ref or ref in e.target_refs) and player in e.known_by_character_ids]
    from app.services.oae2_membership import active_support,active_alliances
    from app.services.oae2_opportunity import merit
    authority_view={}
    if configured[faction_id].institution:
        from app.services.oae2_authority import control_profile
        authority_view={"own_authority":{action:control_profile(world,state,faction_id,player,action)
            for action in configured[faction_id].offices[offices[player]].actions} if player in offices else {}}
        # A view of one's own authority cannot disclose an unknown delegate.
        for profile in authority_view["own_authority"].values():
            if profile["exclusive_controller"]!=player:
                profile.pop("exclusive_controller")
            # Incoming private trust is not necessarily known by its target.
            profile.pop("subordinate_count",None)
    from app.services.ame_market import organization_markets
    markets=organization_markets(world,state,faction_id,player) if manage else []
    from app.services.urs_foundation import responsibility_view
    delegated=responsibility_view(world,state,faction_id,player)
    return {**({"delegated_offices":delegated} if delegated else {}),**({"markets":markets} if markets else {}),**authority_view,**({"known_merit":{x:merit(state,faction_id,x,viewer=player) for x in sorted(members)}}
               if configured[faction_id].merit else {}),
            "known_supporters":list(active_support(world,state,faction_id,viewer=player)),
            "known_allies":[next(f.name for f in world.world_bible.factions if f.id==other)
                            for pair in active_alliances(world,state,viewer=player) if faction_id in pair
                            for other in pair if other!=faction_id],
            "name": next(f.name for f in world.world_bible.factions if f.id == faction_id),
            "office": configured[faction_id].offices[offices[player]].title if player in offices else "普通成员",
            "can_manage": manage,
            "members": len(members) if manage else None,
            "resources": dict(row.resource_levels) if manage else None,
            "cohesion": row.cohesion if manage else None,
            "influence": row.influence if manage else None,
            "paused": state.flags.get(pause_key(faction_id)) == "paused" if manage else None,
            "known_events": [e.summary for e in known[-3:]]}


def approval_proposal(world, state, command):
    """Bind a player approval to an already accepted independent consent.
    The authored N03 contract still owns the exact effect and receipt.
    """
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    from app.services import npl_social_information as n03
    from app.services.state_transition import _safe_id
    from app.services.actor_evidence import actor_known_events
    from app.schemas import FactionActionProposal
    fid, action = command
    if not action.startswith("审批 ") or fid not in policies(world):
        return None
    name = action.split(" ", 1)[1]
    player = _player(world)
    if player is None or not permitted(world, state, fid, player, "internal_reform"):
        return None
    definitions = [item for item in n03.definitions(world) if item.ref.id == name]
    if len(definitions) != 1:
        return None
    definition, spec, commitment = n03.config_for(world, definitions[0].ref.storage_key)
    if (spec.faction_id != fid or spec.actor_id != player
            or spec.operation not in {"membership_change", "authority_change"}
            or state.turn_index + 1 < spec.not_before_turn
            or n03._row(world, state, definition, commitment) is not None):
        return None
    prefix = f"turn-{state.turn_index + 1}-faction-action-"
    if not spec.source_event_id.startswith(prefix):
        return None
    suffix = spec.source_event_id[len(prefix):]
    if not 1 <= len(suffix) <= 64 or _safe_id(suffix) != suffix:
        return None
    consent = [event for event in actor_known_events(state, player)
               if event.id == spec.consent_event_id
               and event.actor_ref == EntityRef(kind="character", id=spec.target_id)
               and event.source_action_id == event.id
               and spec.target_id in event.known_by_character_ids
               and ((event.event_type == "npc_interaction"
                     and event.target_refs == [EntityRef(kind="character", id=player)]
                     and {player, spec.target_id}.issubset(event.participant_character_ids))
                    or (event.event_type in {"rule_action", "npc_action"}
                        and EntityRef(kind="faction", id=fid) in event.target_refs))]
    if len(consent) != 1:
        return None
    return FactionActionProposal(id=suffix, faction_id=fid,
        action_type="internal_reform", actor_character_ids=[player],
        target_character_ids=[spec.target_id], source_event_id=consent[0].id,
        summary="玩家依据独立同意事件批准已审核的组织成员或职位变更。")


def meeting_officers(world, state, faction_id, player):
    """Shared read/settlement eligibility; no consent or disclosure on read."""
    from app.services.state_transition import resolve_npc_presence
    if not state.current_location_id:
        return []
    members, offices = organization_roster(world, state, faction_id)
    present = {p.character_id for p in resolve_npc_presence(
        world, state.day_index, state.minute_of_day, state.npc_travel)
               if p.location_id == state.current_location_id}
    policy = policies(world)[faction_id]
    return sorted((cid for cid in members & present if cid != player and cid in offices
                   and permitted(world, state, faction_id, cid, "other")),
                  key=lambda cid: (-policy.offices[offices[cid]].rank, cid))[:3]


def can_convene_opening_meeting(world, state):
    """Evaluate the same management permission and presence required on submit."""
    player = _player(world)
    if player is None:
        return False
    return any(
        player in organization_roster(world, state, fid)[0]
        and permitted(world, state, fid, player, "internal_reform")
        and bool(meeting_officers(world, state, fid, player))
        for fid in policies(world)
    )


def settle_command(world, state, command):
    """Called only by F3 after the exact player input advances the revision.
    Management does not create NPC consent or transfer stock.
    """
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    faction_id, action = command
    view = organization_view(world, state, faction_id)
    if view is None:
        raise ValueError("组织不可见或玩家不是成员。")
    player = _player(world)
    if action == "查看":
        return state, view
    if not view["can_manage"]:
        raise ValueError("玩家没有该组织的现任管理权限。")
    policy = policies(world)[faction_id]
    ref = EntityRef(kind="faction", id=faction_id)
    key = pause_key(faction_id)
    result = state.model_copy(deep=True)
    participants = [player]
    causes = []
    if action in {"暂停", "恢复"}:
        if policy.governance and policy.governance.operating_decisions:
            raise ValueError("该经营决策必须由治理议案批准。")
        if policy.operating_shift is None:
            raise ValueError("该组织没有审核经营班次。")
        if action == "暂停":
            if key not in result.flags and len(result.flags) >= 200:
                raise ValueError("世界标记容量已满。")
            result.flags[key] = "paused"
        else:
            result.flags.pop(key, None)
        summary = f"{view['name']}：玩家授权{action}经营班次。"
    elif action == "会议":
        # Only present authorized officers may report their personally known
        # accepted work. No forced vote, private memory or arbitrary disclosure.
        officers = meeting_officers(world, state, faction_id, player)
        if not state.current_location_id or not officers:
            raise ValueError("当前地点没有可参会的授权组织代表。")
        reports = [e for e in state.events if e.actor_ref == ref
                   and e.id.startswith("oae-shift-")
                   and set(officers).intersection(e.known_by_character_ids)][-3:]
        participants.extend(officers)
        causes = [e.id for e in reports]
        summary = f"{view['name']}召开经营会议。" + (" ".join(e.summary for e in reports) if reports else "暂无可核实的新经营报告。")
    else:
        raise ValueError("未知组织管理命令。")
    event_id = "oae-player-" + digest([state.turn_index, faction_id, action])[:48]
    if any(e.id == event_id for e in state.events):
        raise ValueError("重复组织管理操作。")
    append_receipt(result, WorldEventRecord(id=event_id, turn_index=state.turn_index,
        summary=summary[:500], event_type="faction_action", actor_ref=ref,
        source_action_id=event_id, participant_character_ids=participants,
        known_by_character_ids=participants, location_id=state.current_location_id,
        caused_by_event_ids=causes, day_index=state.day_index, minute_of_day=state.minute_of_day,
        world_time=state.world_time, importance=2))
    return result, organization_view(world, result, faction_id)


def render_view(view):
    lines = [f"{view['name']}｜{view['office']}"]
    if view["can_manage"]:
        lines.append(f"成员：{view['members']}；凝聚力：{view['cohesion']}；影响力：{view['influence']}。")
        lines.append("库存：" + "、".join(f"{k} {v}" for k, v in sorted(view["resources"].items())))
        lines.append("经营状态：" + ("暂停" if view["paused"] else "正常"))
    if view.get("known_supporters"):
        lines.append("本人已知的私下支持："+str(len(view["known_supporters"]))+"人。")
    if view.get("known_allies"):
        lines.append("本人已知的有效联盟："+ "、".join(view["known_allies"])+"。")
    if view.get("own_authority"):
        lines.append("本人制度权限："+"、".join(f"{action}：名义有权，实际{'可行使' if p['effective_authority'] else '受限'}"
            for action,p in view["own_authority"].items()))
        for action,p in view["own_authority"].items():
            if p["debit_limits"] is not None:
                lines.append(f"{action}单次支出上限："+"、".join(f"{k} {v}" for k,v in p["debit_limits"].items()))
    if view.get("known_merit"):
        lines.append("已知个人功绩："+"、".join(f"{actor} {points:+d}" for actor,points in view["known_merit"].items()))
    for market in view.get("markets",[]):
        lines.append(f"市场：{market['name']}｜{market['resource']}参考价{market['price']}" + (f"｜{market['phase']}" if market['phase'] else ""))
        if market['own_trade']:
            t=market['own_trade']
            credit = "实收货款" if t["side"] == "sell" else "实付货款"
            valuation = "净经营评价未知" if t["net"] is None else f"净经营评价{t['net']}"
            lines.append(f"已知本期交易：{'出售' if t['side']=='sell' else '采购'}{t['quantity']}，"
                         f"成交单价{t['unit_price']}，{credit}{t['settled_gross_cash']}，{valuation}，功绩{t['points']}。")
    lines.extend(view["known_events"] or ["暂无本人已知的组织事件。"])
    return "\n".join(lines)


def command_choices(world, state, *, faction_id=None):
    """Existing Galgame choices expose only authorized local commands."""
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    from app.schemas import Choice
    from app.services.oae2_membership import player_choices
    from app.services.oae2_governance import player_choices as governance_choices
    from app.services.oae2_authority import player_choices as authority_choices
    choices = governance_choices(world,state)+player_choices(world,state)+authority_choices(world,state)
    for fid in sorted(policies(world)):
        if faction_id is not None and fid != faction_id:
            continue
        view = organization_view(world, state, fid)
        if view is None:
            continue
        actions = ["查看"]
        if faction_id is not None and view["can_manage"]:
            if meeting_officers(world, state, fid, _player(world)):
                actions.append("会议")
            policy=policies(world)[fid]
            if policy.operating_shift is not None:
                if policy.governance and policy.governance.operating_decisions:
                    from app.services.oae2_governance import admissible_motion,history
                    motions,_,closed=history(state)
                    op="resume" if view["paused"] else "pause"
                    if not any(k not in closed and o.faction==fid for k,o in motions.items()):
                        try:
                            admissible_motion(world,state,_player(world),op,(fid,),history_view=(motions,_,closed))
                            label="恢复经营" if op=="resume" else "暂停经营"
                            choices.append(Choice(id="oae-command-"+digest([fid,op])[:32],
                                label=f"组织治理 {label} {fid}",intent="organization"))
                        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
                            pass
                else:
                    actions.append("恢复" if view["paused"] else "暂停")
        if view["can_manage"]:
            from app.services.npl_social_information import definitions
            for definition in definitions(world):
                approval = "审批 " + definition.ref.id
                if approval_proposal(world, state, (fid, approval)) is not None:
                    actions.insert(0, approval)
        for action in actions:
            choices.append(Choice(id="oae-command-" + digest([fid, action])[:32],
                                  label=f"组织 {fid} {action}", intent="organization"))
    return choices[:4]


def visible_shift_notices(world, state):
    player = _player(world)
    return [e.summary for e in state.events
            if e.id.startswith("oae-shift-") and e.turn_index == state.turn_index
            and player in e.known_by_character_ids]
