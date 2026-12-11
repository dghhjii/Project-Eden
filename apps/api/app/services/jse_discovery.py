"""JSE A/B: read-only discovery of real F8 choices, not a second executor.

The player must explicitly select the returned F8 option. There is no
model-generated target, command, effect, or authority. The existing API
recomputes each selected option with the same scope and snapshot.
"""
from __future__ import annotations

import re
from app.services.jse_semantics import enabled
from app.services.world_profile import resolve_world_profile

_PREFIXES=("查找行动：","查找行动:","预览行动：","预览行动:")
MAX_KEYS=16


def requested(text):
    return enabled() and text.strip().startswith(_PREFIXES)


def discover(world,state,text,*,scope,contest_review=None):
    """Search only literal reviewed labels or an explicit quoted target.

    Broad discovery is bounded and refuses overflow rather than choosing
    a truncated arbitrary match. No outcome or hidden parameter is exposed.
    """
    if not requested(text) or len(text)>180:
        return ()
    from app.services.npl3_life import dead
    if dead(world,state):
        return ()
    body=text.strip()[5:].strip().rstrip("。")
    match=re.fullmatch(r"「([^「」\r\n]{1,80})」(?:[，,]对象「([^「」\r\n]{1,80})」)?",body)
    if match:
        query,target=match.groups()
    elif re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9_-]{1,40}",body):
        query,target=body,None
    else:
        return ()
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return ()
    exact={key for key,rule in package.actions.items() if rule.label==query}
    keys=exact or {key for key,rule in package.actions.items() if query.casefold() in rule.label.casefold()}
    if not keys or len(keys)>MAX_KEYS or len(exact)>1:
        return ()
    if target is not None and sum(x.name==target for x in (*world.world_bible.characters,*world.world_bible.factions))!=1:
        return ()
    from app.services.structured_actions import _action_options
    # Catalogue tokens are the existing exact-key F8 selection namespace.
    options=_action_options(world,state,scope,contest_review=contest_review,
        include_cohort_promotions=False,rule_keys=keys,catalogue=True)
    result=tuple(o for o in options if
        (o.target is None if target is None else o.target is not None and o.target.name==target))
    # Do not offer a target chosen by the player neither explicitly nor via a
    # trusted UI selection. Dedicated promotions still use their own panel.
    if len({o.selection.action_id for o in result})!=len(result):
        return ()
    return result


def preview(world,options):
    from app.schemas import StoryTurn
    return StoryTurn(chapter="行动检索",narration=("找到当前可用的已审核行动，尚未执行。"
        if options else "未找到完整匹配且当前可用的行动，世界状态没有改变。"),
        speaker_name=world.protagonist_name,speaker_role=world.protagonist_role,
        dialogue="核对行动与对象后选择确认；也可修改检索词。" if options else "请指定更明确的规则名称或对象，也可查看行动目录。",
        choices=[])
