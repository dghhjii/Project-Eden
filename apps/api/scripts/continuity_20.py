"""Single generated world, scripted player inputs, no paid planner or fallback."""
import json
import os
from pathlib import Path
from scripts import dialogue_probe as short

audit, runner = short.audit, short.runner
ACTIONS = (
    "我找在场同事当面谈首笔订单，提出预付三成，余款三十天结清，问对方是否认可。",
    "我跟刚才的同事讨论这笔订单，询问对方刚才提到的预付款比例和账期，不签约。",
    "我跟这位同事讨论客户的真实需求，问哪些已经核实，哪些还只是猜测。",
    "我和同事商量，先把这笔试单的内部代号定为青桐，听听对方的意见。",
    "我跟同事讨论最可能导致试单亏损的环节，听取具体理由。",
    "我跟同事讨论刚才的风险，提出先做小样再扩大交付，问对方有哪些顾虑。",
    "我和同事商量小样的验收标准，请对方提出一条能实际检查的要求。",
    "我和同事讨论客户临时要求加量的情况，问应该守住哪条底线。",
    "我跟同事讨论试单的交付安排，提议分两批交付，询问首批应该优先交什么。",
    "我跟同事讨论首批交付的责任分工，问对方愿意亲自负责哪一部分。",
    "我跟同事讨论上一步的分工，请对方复述刚才愿意承担的部分。",
    "我和同事讨论如果客户拖延验收，我们该提前留下哪些记录。",
    "我跟同事讨论一开始那笔试单，问对方还记得当时我起的内部代号吗？",
    "我跟同事讨论最初的付款方案，请准确复述我当时提出的预付比例和尾款期限。",
    "我和同事商量备选方案，如果客户嫌预付太高，可以考虑预付两成，余款十五天结清。请比较两套方案。",
    "我和同事讨论刚才的备选方案，问它对现金流有何影响。",
    "我跟同事讨论客户沟通顺序，问先谈交付还是先谈付款更合适，请说明理由。",
    "我和同事商量下一次会面，提议把最关键的争议列入议程，问对方最想保留哪一项。",
    "我跟同事讨论目前谈判的边界，问哪些只是内部提议，哪些已有对方明确承诺。",
    "我跟同事讨论首单的交接记录，请复述内部代号、最初和备选两套预付比例与尾款期限，区分提议与已成交事项。",
)


def capture(path, saved, action, kind):
    turn = saved["current_turn"]
    row = {key: turn.get(key) for key in ("chapter", "speaker_name", "dialogue", "narration")}
    row.update(revision=saved["turn_count"], action=action, kind=kind)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False)+"\n")


def exercise(client, result):
    from app.database import create_database_backup, restore_database_backup
    case = "dialogue-20"
    audit.CASES[case] = (
        "写实的现代小企业，三至五人。我是新任经理，从公司办公室和一位同事商谈首笔订单开始。"
        "同事可以提出异议，不预设结局。公司和职位是人物背景。"
        "需要三项具体普通行动：业务调研（消耗精力，增加研究进度）、"
        "整理订单（消耗精力，增加经营进度）、休息（恢复精力）。"
        "开局有足够精力做前两项，且有恢复空间。"
    )
    sid = audit.construction(client, case, result)
    result["world_source"] = "fresh_wcs"
    url = "/api/sessions/" + sid
    before = audit.get(client, url)
    if before["turn_count"] != 0 or result["world_source"] != "fresh_wcs":
        return False
    path = Path(os.environ["EDEN_PRIVATE_TRACE"])
    capture(path, before, "", "opening")
    first = None
    seen = set()
    issues = []
    for n, action in enumerate(ACTIONS, 1):
        audit.phase = "turn-" + str(n)
        for attempt in (1, 2):
            offset = len(audit.CALLS)
            response = client.post(url+"/turns", json={"player_action":action,
                "request_id":f"continuity-{n}-{attempt}", "director_style":"natural_simulation"})
            payload = response.json() if response.status_code == 200 else {}
            saved = audit.get(client, url)
            ev = short.classify_saved(before, saved, response.status_code, payload)
            if ev.kind != "read_only" or attempt == 2:
                break
            print("NONCOMMIT", n, "read_only", flush=True)
            action = "我找刚才的同事当面谈谈，请对方亲口回答：" + action
        calls = audit.CALLS[offset:]
        jev = any(c.get("requested_model")==audit.MODELS[audit.BASE+"/systemone"] and
                  c.get("model_match") and c.get("status")==200 for c in calls)
        story = (payload.get("model")==audit.MODELS[audit.BASE+"/chat/completions"] and any(
            c.get("task_type")=="story_turn" and c.get("story_shape")=="pass" and
            c.get("model_match") and c.get("status")==200 for c in calls))
        print("TURN",n,response.status_code,ev.kind,"jev",jev,"story",story,flush=True)
        if ev.kind != "committed" or saved["turn_count"] != n:
            return False
        capture(path, saved, action, ev.kind)
        turn = saved["current_turn"]
        reply = turn["dialogue"]
        if n==1:
            first = turn["speaker_name"]
        original = short._both_terms(reply)
        other = any(t in reply for t in ("两成","二成","20%","百分之二十")) and any(
            t in reply for t in ("十五天","15天","半个月","十五日","15日"))
        name = "青桐" in reply
        duplicate = reply in seen
        seen.add(reply)
        replaced = turn.get("speaker_role")=="状态结算"
        print("CHECK",n,"speaker",turn["speaker_name"]==first,"original",original,
              "alternative",other,"name",name,"duplicate",duplicate,"replaced",replaced,flush=True)
        if (not story or not jev or duplicate or replaced or
            (n in (2,14,20) and not original) or (n in (13,20) and not name) or (n==20 and not other)):
            issues.append(n)
        if n in (10,20):
            ok = restore_database_backup(create_database_backup())==1 and audit.get(client,url)==saved
            print("RELOAD",n,ok,flush=True)
            if not ok:
                return False
        before = saved
    print("SUMMARY",len(ACTIONS),"flags",issues,flush=True)
    return not issues


if __name__ == "__main__":
    raise SystemExit(short.main(exercise, .22, 56))
