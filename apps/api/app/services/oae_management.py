"""Exact player-issued organization commands. Read views never grant authority."""
import re

from app.domain.entities import EntityRef
from app.schemas import WorldEventRecord
from app.services.oae_organization import policies, organization_roster, permitted
from app.services.oae_operations import pause_key, digest, append_receipt


def parse_command(text):
    if not text.startswith("组织 "):
        return None
    match = re.fullmatch(r"组织 (\S{1,64}) (查看|会议|暂停|恢复)", text.strip())
    if not match:
        return ("", "")
    return match.groups()


def _player(world):
    ids = [c.id for c in world.world_bible.characters if c.name == world.protagonist_name]
    return ids[0] if len(ids) == 1 else None


def organization_view(world, state, faction_id):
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
    known = [e for e in state.events if e.actor_ref == ref and player in e.known_by_character_ids]
    return {"name": next(f.name for f in world.world_bible.factions if f.id == faction_id),
            "office": configured[faction_id].offices[offices[player]].title if player in offices else "普通成员",
            "can_manage": manage,
            "members": len(members) if manage else None,
            "resources": dict(row.resource_levels) if manage else None,
            "cohesion": row.cohesion if manage else None,
            "influence": row.influence if manage else None,
            "paused": state.flags.get(pause_key(faction_id)) == "paused" if manage else None,
            "known_events": [e.summary for e in known[-3:]]}


def settle_command(world, state, command):
    """Called only by F3 after the exact player input advances the revision.
    Management does not create NPC consent or transfer stock.
    """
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
        from app.services.state_transition import resolve_npc_presence
        members, offices = organization_roster(world, state, faction_id)
        present = {p.character_id for p in resolve_npc_presence(
            world, state.day_index, state.minute_of_day, state.npc_travel)
                   if p.location_id == state.current_location_id}
        officers = sorted((id for id in members & present if id != player and id in offices
                           and permitted(world, state, faction_id, id, "other")),
                          key=lambda id: (-policy.offices[offices[id]].rank, id))[:3]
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
    lines.extend(view["known_events"] or ["暂无本人已知的组织事件。"])
    return "\n".join(lines)


def command_choices(world, state, *, faction_id=None):
    """Existing Galgame choices expose only authorized local commands."""
    from app.schemas import Choice
    choices = []
    for fid in sorted(policies(world)):
        if faction_id is not None and fid != faction_id:
            continue
        view = organization_view(world, state, fid)
        if view is None:
            continue
        actions = ["查看"]
        if faction_id is not None and view["can_manage"]:
            actions.append("会议")
            if policies(world)[fid].operating_shift is not None:
                actions.append("恢复" if view["paused"] else "暂停")
        for action in actions:
            choices.append(Choice(id="oae-command-" + digest([fid, action])[:32],
                                  label=f"组织 {fid} {action}", intent="organization"))
    return choices[:4]


def visible_shift_notices(world, state):
    player = _player(world)
    return [e.summary for e in state.events
            if e.id.startswith("oae-shift-") and e.turn_index == state.turn_index
            and player in e.known_by_character_ids]
