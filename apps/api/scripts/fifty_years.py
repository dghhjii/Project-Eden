"""One synthetic investment lifetime. Only ordinary accepted player turns count."""

import json
import os
import time
from pathlib import Path
from scripts import dialogue_probe as probe
from scripts.f10_turn_evidence import classify_saved, has_player_rule_receipt

audit = probe.audit
TOTAL, PRICE = 300_000_000, 30_000_000
TITLE = "沪上第一笔"
WORLD = (
    "架空投资模拟《沪上第一笔》：2018年的中国上海。玩家林舟携带三亿元人民币，"
    "拟从工业软件企业澄浦工业软件开始做少数股权投资。创始人周映既是股东也是公司代表，"
    "可以独立决定是否签字。候选条款是三千万元认购新增二十五份，占投后百分之二十；"
    "报价不是约束，先尽调，签约和资金到账只认正式收据。企业与人物均为虚构。"
)


def ref(kind, id):
    return {"kind": kind, "id": id}


def ledger(saved):
    from app.schemas import WorldDefinition, WorldState
    from app.services import urs_rights as u, urs_transactions as tx

    world = WorldDefinition.model_validate(saved["world"])
    state = WorldState.model_validate(saved["world_state"])
    hero, founder, office = (
        u.EntityRef(**r)
        for r in (
            ref("character", "player"),
            ref("character", "guide"),
            ref("faction", "office"),
        )
    )
    attrs = state.entity_attributes
    records = tx._read(world, state)[2]["equity"]
    return dict(
        cash=attrs["character:player"]["money"],
        company=attrs["faction:office"]["money"],
        founder_cash=attrs["character:guide"]["money"],
        stake=str(u.direct_fraction(world, state, hero, office, "ownership")),
        founder_stake=str(
            u.direct_fraction(world, state, founder, office, "ownership")
        ),
        vote=str(u.direct_fraction(world, state, hero, office, "vote")),
        signatures=[
            {
                "principal": x.principal.storage_key,
                "actor": x.actor,
                "turn": x.turn,
                "settled": x.settled,
            }
            for x in records
        ],
        receipts=[x.id for x in state.events if x.id.startswith("urs-")],
    )


import traceback
from collections import Counter
from scripts import f10_story_100 as runner

OUT = Path(os.environ.get("EDEN_OUT", "/tmp/lifetime"))
YEAR = 365 * 1440
FOCUS = "核对客户回款与查阅原件|面对面商谈估值与风险|认购三千万元取得两成股权并核验到账|招聘和分工、与员工建立信任|寻找客户、定价与签订新订单|研发、改良产品与技术传播|采购、库存和产能|薪资、利润分配与股东分红|参与表决、改选负责人|竞争对手与同业联盟|异地扩张与设立子公司|家庭、子女与个人关系|借贷、担保与偿债|突发困难及资源调度|沟通矛盾与修复信任|投资新企业与转让股份|争取支持、结盟与派系竞争|健康、年龄和休养|继承与交接|核查多年承诺、资产与人事变动".split(
    "|"
)
SYSTEM = """扮演林舟，像普通人一样在虚构上海生活、投资和经营。仅输出JSON字典 {"text":"一句自然、具体的第一人称行动"}，不超过90字。只做一件事，自己不编造结果，不替别人决定，不用游戏术语、编号或指令。优先接续对方最新的话推进事情，有关键分歧要谈清。每年兼顾当年主题、老承诺和新生活，主动尝试去做事情而非只问问题。话题无进展就换方法或地点，不重复索要同一凭据。能见面时常用“我找周映当面谈谈……”或“我对周映说……”等自然表达。不在场时先去找她。若需签字、确认或自然说法没有效果且确有合适的按钮，允许输出 {"option":从0开始的整数}，不在正文照写按钮命令。不要空等。"""


def write(name, obj, lines=False):
    data = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str)
    with (OUT / name).open("a" if lines else "w", encoding="utf8") as f:
        f.write(data + "\n")


def clock(s):
    return (s.day_index - 1) * 1440 + s.minute_of_day


def seen(x):
    s = x["world_state"]
    return dict(
        day=s["day_index"],
        minute=s["minute_of_day"],
        location=s.get("current_location_id"),
        attributes=s.get("entity_attributes"),
        factions=s.get("faction_states"),
        accounts=ledger(x),
        relationships=s.get("npc_relationships"),
        sizes={k: len(v) for k, v in s.items() if isinstance(v, (list, dict))},
    )


def opening(client):
    audit.phase = "blueprint"
    d = audit.post(
        client,
        "/api/worlds/blueprint",
        dict(
            prompt=WORLD,
            title=TITLE,
            identity="股权投资人",
            protagonist="林舟",
            guide="周映",
            location="澄浦会议室",
            archive="尽调资料室",
            organization="澄浦工业软件",
        ),
    )
    path = "/api/worlds/review/" + d["draft_id"]
    approved = audit.post(
        client,
        path + "/edit",
        dict(
            expected_revision_id=d["revision"]["revision_id"],
            world=d["candidates"]["equity_candidate"],
        ),
    )
    sid = audit.post(
        client,
        path + "/confirm",
        dict(expected_revision_id=approved["revision"]["revision_id"], confirmed=True),
    )["session_id"]
    current = audit.get(client, "/api/sessions/" + sid)
    assert current["turn_count"] == 0 and ledger(current)["cash"] == TOTAL
    write("opening.json", current)
    return sid


def advance(sid, goal, year):
    from app.repositories.sessions import get_session, append_turn
    from app.services.ui_actions import local_turn
    from app.services.state_engine import apply_state_delta
    from app.services.world_integration import apply_organization_tail

    info = get_session(sid)
    w = info["world"]
    s = info["world_state"]
    history = info["history"][:]
    start = clock(s)
    steps = 0
    if start > goal:
        raise RuntimeError("year exceeded")
    while clock(s) < goal:
        minutes = min(720, goal - clock(s))
        label = f"界面行动 {s.turn_index} 等待 {minutes}"
        turn, delta = local_turn(w, s, label)
        new, notes = apply_state_delta(w, s, delta, s.turn_index + 1)
        new = apply_organization_tail(w, s, new, scope=("saved", sid))
        assert clock(new) == clock(s) + minutes
        history = history[-19:] + [label]
        compact = []
        assert (
            append_turn(
                sid,
                label,
                turn,
                history,
                new,
                s.turn_index,
                runtime_metadata=info["runtime_metadata"],
                committed_compacted_state=compact,
            )
            == s.turn_index + 1
        )
        s = compact[-1] if compact else new
        steps += 1
        write(
            "calendar.jsonl",
            dict(
                year=year,
                revision=s.turn_index,
                minute=clock(s),
                delta=minutes,
                warnings=notes,
                events=[
                    e.model_dump(mode="json")
                    for e in s.events
                    if e.turn_index == s.turn_index
                    and not e.id.startswith("ui-action-")
                ],
            ),
            True,
        )
    check = get_session(sid)
    assert clock(check["world_state"]) == goal and check["turn_count"] == s.turn_index
    write(
        "years.jsonl",
        dict(
            year=year,
            start=start,
            target=goal,
            substeps=steps,
            revision=s.turn_index,
            state=check["world_state"].model_dump(mode="json"),
        ),
        True,
    )
    return steps


def run(client, result, target=500, planner=None):
    from app.database import create_database_backup, restore_database_backup

    OUT.mkdir(parents=True, exist_ok=True)
    target=int(os.getenv("STOP_AFTER",target))
    prior=None
    if (OUT/"resume.json").exists():
        prior=json.loads((OUT/"resume.json").read_text())
        restore_database_backup((OUT/"save.sqlite3").read_bytes())
        sid=prior["sid"]
    else:
        sid=opening(client)
    path = "/api/sessions/" + sid
    before = audit.get(client, path)
    start = (before["world_state"]["day_index"] - 1) * 1440 + before["world_state"][
        "minute_of_day"
    ]
    ask = planner or runner.player_planner(os.environ["LLM_API_KEY"])
    recent = []
    annual = []
    attempts = 0
    counts = Counter()
    starttime = time.monotonic()
    if prior:
        start=prior["start"]
        assert before["turn_count"]==prior["revision"]
        assert (before["world_state"]["day_index"]-1)*1440+before["world_state"]["minute_of_day"]==start+YEAR*(prior["n"]//10)
        counts.update(prior["counts"])
        recent,annual=prior["recent"],prior["annual"]
    for n in range(counts["committed"]+1, target + 1):
        y = (n - 1) // 10
        i = (n - 1) % 10
        focus = FOCUS[y % len(FOCUS)]
        if n == 500:
            focus = "回顾一生，查清现在的资产和权益，安排余生"
        last = None
        pending = None
        for trial in range(6):
            attempts += 1
            if attempts > 6*target or time.monotonic() - starttime > 19400:
                raise RuntimeError("time or attempt limit")
            rev = before["turn_count"]
            options = runner.shortlist(
                audit.read_ordinary_options(client, path, rev),
                audit.get(
                    client, path + "/ui-actions?institutions=true&opportunities=true"
                ),
            )
            if pending:
                options.insert(0, pending)
            menu = [x[0] for x in options]
            b = before["world_state"]
            loc = next(
                (
                    x["name"]
                    for x in before["world"]["world_bible"]["locations"]
                    if x["id"] == b["current_location_id"]
                ),
                "",
            )
            ctx = dict(
                opening=WORLD,
                year=2018 + y,
                topic=focus,
                step=i + 1,
                where=loc,
                scene=runner.visible_scene(before["current_turn"]),
                recent=recent[-4:],
                past=annual[-3:],
                failure=last,
                options=menu,
            )
            t = time.monotonic()
            offset = len(audit.CALLS)
            audit.phase = f"player-{n}-{trial}"
            try:
                if pending and trial:
                    label, body = pending
                elif trial>=2:
                    label,body="",{}
                else:
                    pred = ask(SYSTEM, ctx, 2048)
                    label, body = runner.pick(pred, options)
                    if "text" in pred and label.startswith(
                        (
                            "权益 ",
                            "组织治理 ",
                            "组织关系 ",
                            "界面行动 ",
                            "机制 ",
                            "行动 ",
                        )
                    ):
                        raise ValueError("reserved input")
            except Exception as ex:
                write(
                    "plans.jsonl", dict(n=n, trial=trial, error=type(ex).__name__), True
                )
                if audit.RESULT.get("estimate_limit_reached"):
                    raise
                label = f"我找周映当面谈谈{focus.split('、')[0]}，想听听她的看法。"
                body = {"player_action": label}
            if trial >= 2 and not pending:
                label = (
                    f"我对周映说：「咱们聊聊{focus.split('、')[0]}吧，你有什么打算？」"
                    if trial == 2
                    else f"我找周映谈谈{focus}，请她说说最近的变化。"
                )
                body = {"player_action": label}
                if trial >= 4 and options:
                    allowed = [
                        x
                        for x in options
                        if "structured_action" in x[1] or x[0].startswith("前往")
                    ]
                    if allowed:
                        label, body = allowed[(n+trial) % len(allowed)]
            mode = (
                "button"
                if "structured_action" in body or any(body == o[1] for o in options)
                else "natural"
            )
            body = dict(
                body,
                request_id=f"life-{n}-{trial}",
                director_style="natural_simulation",
            )
            audit.phase = f"turn-{n}-{trial}"
            resp = client.post(path + "/turns", json=body)
            after = audit.get(client, path)
            data = resp.json() if resp.status_code == 200 else {}
            evidence = classify_saved(before, after, resp.status_code, data)
            calls = audit.CALLS[offset:]
            story = data.get("model") == audit.MODELS[
                audit.BASE + "/chat/completions"
            ] and any(
                x.get("model_match")
                and x.get("task_type") == "story_turn"
                and x.get("story_shape") == "pass"
                for x in calls
            )
            s = after["world_state"]
            row = dict(
                n=n,
                year=y + 2018,
                trial=trial,
                scripted_retry=trial>=2 and not pending,
                focus=focus,
                action=label,
                mode=mode,
                menu=menu,
                http=resp.status_code,
                outcome=evidence.kind,
                cause=evidence.reason,
                story=story,
                seconds=round(time.monotonic() - t, 3),
                revision=after["turn_count"],
                reply=data.get("turn"),
                response={
                    k: v
                    for k, v in data.items()
                    if k
                    not in (
                        "world",
                        "world_state",
                        "turn",
                        "history",
                        "runtime_metadata",
                    )
                },
                state=seen(after),
                events=[
                    e for e in s["events"] if e["turn_index"] == after["turn_count"]
                ],
                calls=[
                    {
                        k: r.get(k)
                        for k in (
                            "phase",
                            "task_type",
                            "status",
                            "model_match",
                            "requested_model",
                            "story_shape",
                            "usage",
                            "route_choice",
                            "route_confidence",
                            "finish_reason",
                            "request_bytes",
                        )
                    }
                    for r in calls
                ],
            )
            if mode == "button":
                row["button"] = body
            if resp.status_code != 200:
                row["error"] = resp.text[:1000]
            write("attempts.jsonl", row, True)
            counts[evidence.kind] += 1
            if evidence.kind == "committed":
                assert after["turn_count"] == rev + 1
                turn = after["current_turn"]
                write(
                    "story.jsonl",
                    dict(
                        n=n,
                        year=2018 + y,
                        action=label,
                        mode=mode,
                        turn=turn,
                        revision=rev + 1,
                    ),
                    True,
                )
                recent.append(
                    dict(
                        action=label,
                        reply=turn["dialogue"][:240],
                        result=turn["narration"][:150],
                    )
                )
                counts[mode] += 1
                counts["live_story"] += int(story)
                before = after
                break
            if after["turn_count"] != rev or evidence.kind in ("invalid", "timeline"):
                raise RuntimeError("unverified save change")
            offer = data.get("confirmation_option") or {}
            pending = (
                (offer["label"], {"structured_action": offer["selection"]})
                if (offer.get("selection") or {}).get("revision") == rev
                else None
            )
            last = dict(
                action=label,
                reason=data.get("reason_code", evidence.kind),
                message=data.get("message", ""),
                try_different=True,
            )
            before = after
        else:
            raise RuntimeError("six attempts without progress")
        if n % 10 == 0:
            annual.append(dict(year=2018 + y, topic=focus, last=recent[-1]))
            steps = advance(sid, start + YEAR * (y + 1), y + 1)
            before = audit.get(client, path)
            if n % 50 == 0 or n == 10:
                backup = create_database_backup()
                tmp = OUT / "save.part"
                tmp.write_bytes(backup)
                tmp.replace(OUT / "save.sqlite3")
                restore_database_backup(backup)
                restored = audit.get(client, path)
                assert (
                    restored["world_state"] == before["world_state"]
                    and restored["current_turn"] == before["current_turn"]
                )
                before = restored
                counts["restores"] += 1
                write("resume.json",dict(sid=sid,n=n,start=start,revision=before["turn_count"],counts=counts,recent=recent[-5:],annual=annual,cost=(prior or {}).get("cost",0)+sum(runner.rate_cost(r) for r in audit.CALLS)))
            write(
                "summary.json",
                dict(
                    n=n,
                    steps=steps,
                    day=before["world_state"]["day_index"],
                    counts=counts,
                    cost=sum(runner.rate_cost(r) for r in audit.CALLS),
                ),
            )
            print(
                "YEAR",
                n,
                steps,
                counts["natural"],
                counts["live_story"],
                len(audit.CALLS),
                round(sum(runner.rate_cost(r) for r in audit.CALLS), 4),
                flush=True,
            )
    return counts["committed"] == target and counts["live_story"] > 0


def play(client, result):
    try:
        return run(client, result)
    except Exception as exc:
        write(
            "failure.json",
            dict(
                kind=type(exc).__name__,
                message=str(exc)[:350],
                stack=[
                    (Path(f.filename).name, f.lineno, f.name)
                    for f in traceback.extract_tb(exc.__traceback__)
                ],
            ),
        )
        raise
    finally:
        from app.database import create_database_backup

        if not (OUT/"save.sqlite3").exists() or not (OUT/"resume.json").exists() or json.loads((OUT/"resume.json").read_text())["n"]!=int(os.getenv("STOP_AFTER","500")):
            (OUT / "last.sqlite3").write_bytes(create_database_backup())
        write(
            "cost.json",
            dict(
                calls=len(audit.CALLS),
                estimated=sum(runner.rate_cost(r) for r in audit.CALLS),
            ),
        )


if __name__ == "__main__":
    spent=json.loads((OUT/"resume.json").read_text())["cost"] if (OUT/"resume.json").exists() else 0
    if spent>=4:raise SystemExit(2)
    raise SystemExit(probe.main(play, 4.0-spent, 850))
