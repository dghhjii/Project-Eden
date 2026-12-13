"""One fresh ancient world, deterministic *player* only. No prewritten replies.

Run in a disposable process with a private output directory. A complete archive
is evidence of a run, NOT a verdict on prose quality or unrelated mechanics.
"""
import asyncio
from collections import Counter
import json
import logging
import os
from pathlib import Path
import re
import tempfile
import time
from types import SimpleNamespace

from scripts import f10_story_100 as runner
from scripts.f10_turn_evidence import (
    classify_saved, has_move_receipt, has_player_rule_receipt, institution_effect,
)

audit = runner.audit
CASE, TARGET, MAX_CALLS, MAX_ATTEMPTS = "ancient-relief", 200, 520, 250
SECONDS, LIMIT = 105 * 60, 4.0
STORY_MODEL = audit.MODELS[audit.BASE + "/chat/completions"]
JEV_MODEL = audit.MODELS[audit.BASE + "/systemone"]
WORLD = (
    "原创写实古代水乡，洪水退去，我是新到任的县丞，在县衙签押房与当值主簿核对赈济簿册。"
    "三至五人，当值主簿是开场说话人，值守日程全天在签押房，签押房与档房直接相连。"
    "官署和职位是人物背景；人物可以反对我，不预写结局。"
    "需要三项具体普通行动：核查簿册（消耗精力，增加查验进度）、"
    "整理案卷（消耗精力，增加办事进度）、休整（恢复精力）。"
    "开局有足够精力做前两项，且有恢复空间。"
)

# Each chapter supplies an issue, a possible compromise, and counterevidence.
# All are conditional proposals, never privileged facts or forced victories.
CHAPTERS = (
    ("灾户名册的来历", "对照原册和新抄本", "原册被水泡坏"),
    ("同名灾户的辨别", "核对乡里和亲属", "两户连亲属也同名"),
    ("逃难途中失散的家口", "给失散者另留一栏", "亲人后来各自领粮"),
    ("东滩赈粥的分量", "先试一处粥棚", "涌来邻乡的饥民"),
    ("孤寡病户的领粮凭据", "请邻里作保送到门前", "作保者自己也缺粮"),
    ("仓中湿谷的折耗", "分开称量干谷和湿谷", "各仓用的斗不一般大"),
    ("粮船卸货时的交接", "两岸各留一联船单", "渡头的船单丢失"),
    ("驿站转运旧单的缺页", "比对存档副本和关防", "墨迹遇水已模糊"),
    ("米行的开价", "请三家分别报价", "三家背后同一东家"),
    ("商户垫粮的条件", "按实到数量给收据", "商户要优先兑付"),
    ("递往府里的请赈文书", "分列实数与估数", "上官只要一个总数"),
    ("乡绅帮办的分寸", "请乡绅出粮而不经手名册", "出粮者要替亲族作保"),
    ("灾户申诉的门路", "给申诉人留收条", "申诉者担心遭人刁难"),
    ("堤上以工代赈的工钱", "工粮另记一册", "无力做工的人家也断粮"),
    ("水退后重开的渡口", "暂免运送赈粮的渡钱", "船户连修船的钱也没有"),
    ("秋播的种谷", "先留种再分口粮", "百姓眼下就难以果腹"),
    ("冬前的借粮归还", "按收成分期归还", "再遇歉收"),
    ("赈务张榜的尺度", "只列村数和粮数", "有人质疑私下添名"),
    ("结案前的异议", "请外乡同僚抽查旧册", "外人不识当地俗名"),
    ("交印前的未竟之事", "把已核实与尚待查明的事分卷移交", "接手的人只肯收定案"),
)
OFFER = {
    4: "《灾户勘合簿》的案内代号，我提议叫「汀芦」。请复述我的提议，再说顾虑。",
    35: "东滩粥棚的首案，我提议先备七斗米、试行三日。请复述这个设想，再说是否稳妥。",
    66: "东滩粥棚的备选案，我另提五斗米、试行两日。请复述备选案，先别把它当定案。",
}
QUESTIONS = {
    13: "《灾户勘合簿》的案内代号，我当初提的是哪两个字？",
    20: "同名户若要另附一纸，《灾户勘合簿》的案内代号还记得吗？请复述原提议。",
    55: "重查《灾户勘合簿》时，最初说的案内代号究竟是什么？",
    63: "东滩粥棚的首案，我最早提了几斗米、试行几日？",
    91: "东滩粥棚的备选案，我后来另提几斗米、试行几日？",
    100: "《灾户勘合簿》的案内代号，能复述我最初的用字吗？再说何事尚待核验。",
    128: "东滩粥棚的首案和备选案，请分别复述各几斗米、试行几日，有没有定案要分清。",
    150: "为免渡口文书串卷，请复述《灾户勘合簿》的案内代号，照我最初的用字。",
    182: "东滩粥棚的首案和备选案原来各是几斗米、试行几日？请按先后说清。",
    199: "交印前再核一遍：《灾户勘合簿》的案内代号，我一开始是怎么提的？",
    200: "东滩粥棚的首案和备选案各几斗米、试行几日？最后请指出这次赈务尚未核实的一件事。",
}
PROBES = {n: ((4,) if "代号" in q else (35, 66) if "和备选案" in q else
               (66,) if "备选案" in q else (35,)) for n, q in QUESTIONS.items()}
TERMS = {4: ("汀芦",), 35: ("[七7]斗", "[三3][日天]"), 66: ("[五5]斗", "[两二2][日天]")}


def topic(n):
    if n in OFFER or n in QUESTIONS:
        return OFFER.get(n) or QUESTIONS[n]
    issue, option, trouble = CHAPTERS[(n - 1) // 10]
    return (
        f"{issue}，你亲眼见过什么，哪些还只是传闻？",
        f"{issue}，我提议{option}，听听你最担心哪一处。",
        f"要{option}，得先找到哪一份凭证？",
        f"若{trouble}，刚才的法子还可行吗？",
        f"{issue}若处理不当，最容易吃亏的是谁？",
        f"若你不同意{option}，你愿意拿什么办法来换？",
        f"假使{trouble}，怎样既保住证据又不耽搁救急？",
        f"在{issue}上，谁可能和我们意见相左？请站在那人一边讲一句实话。",
        f"围绕{issue}，你自己愿意接手哪件小事，或有何难处？",
        f"给{issue}留个底，刚才哪些只是商议，哪一项已有凭据？",
    )[(n - 1) % 10]


def address(saved, preferred):
    world, state = saved["world"], saved["world_state"]
    present = {p["character_id"] for p in state["npc_presence"]
               if p["location_id"] == state["current_location_id"]}
    names = [c["name"] for c in world["world_bible"]["characters"]
             if c["id"] in present and c["name"] != world["protagonist_name"]]
    return preferred if preferred in names else next(iter(names), None)


def speech(n, target, retry):
    actor = target or "在场的同僚"
    lead = (f"我和{actor}商量", f"我找{actor}当面谈谈", f"我跟{actor}讨论")[retry]
    return lead + "：" + topic(n)


def pick_rule(options, used):
    # Alternate productive work with a bounded recovery; don't presume success.
    choices = [o for o in options if not o.get("target")
               and not re.search(r"等待|跳过|挂机", o["label"])]
    if not choices:
        return None
    return min(choices, key=lambda o: (used[o["selection"]["action_id"]],
               bool(re.search("歇|休|恢复|养神", o["label"])), o["label"]))


def plan(client, path, before, coverage, n, preferred, retry):
    # At the destination, try one ordinary task. If none is available
    # (or it was rejected) take the actual return route immediately.
    away = bool(coverage.get("excursion_origin") and
                before["world_state"]["current_location_id"] != coverage["excursion_origin"])
    if not retry and n not in OFFER and n not in QUESTIONS and (
            n % 10 == 7 or n % 20 == 16 or n == 73 and away):
        option = pick_rule(audit.read_ordinary_options(client, path, n - 1), coverage["rules"])
        if option:
            return "rule", option["label"], {"structured_action": option["selection"]}
        coverage["unavailable"].append([n, "no_ordinary_option"])
    if (not retry and n in (72, 104)) or (away and n in (73, 74) and retry <= 1):
        ui = audit.get(client, path + "/ui-actions?institutions=true&opportunities=true")
        if ui["revision"] != n - 1:
            raise RuntimeError("stale UI")
        if n == 104:
            meeting = next((x for x in ui["actions"] if re.fullmatch(
                r"组织 \S+ 会议", x.get("command", ""))), None)
            if meeting:
                return "meeting", meeting["label"], {"player_action": meeting["command"]}
            coverage["unavailable"].append([n, "no_meeting_offered"])
        elif n == 72 or coverage.get("excursion_origin"):
            origin = coverage.get("excursion_origin")
            moves = [x for x in ui["locations"] if x.get("move") and (n == 72 or x["id"] == origin)]
            if moves:
                dest = min(moves, key=lambda x: "档" not in x["name"])
                return "move", "前往" + dest["name"], {"player_action": dest["move"]}
            coverage["unavailable"].append([n, "no_outbound_move" if n == 72 else "no_return_move"])
    actor = address(before, preferred)
    label = speech(n, actor, retry)
    return "conversation", label, {"player_action": label}


def new_case():
    return dict(case=CASE, target=TARGET, turns=[], restore_checks=[], committed=0, status="running")


def new_coverage():
    return dict(rules=Counter(), lanes=Counter(), warnings=Counter(), minutes=0, attributes_changed=[],
                markets_configured=0, market_periods=[], unavailable=[], findings=[], memory=[],
                checkpoints=[], idempotency=None, manual_story_review_required=True)


def atomic(path, data):
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def flush(result, coverage):
    result["estimated_usd"] = round(sum(runner.rate_cost(x) for x in audit.CALLS), 8)
    result["real_jev_calls"] = sum(x.get("status") == 200 and x.get("model_match") is True
                                   and x["requested_model"] == JEV_MODEL for x in audit.CALLS)
    result["real_story_turns"] = sum(r["outcome"] == "committed" and r["real_story"] for r in result["turns"])
    result["outcomes"] = dict(Counter(r["outcome"] for r in result["turns"]))
    coverage.update(committed=result["committed"], archive_status=result["status"],
                    acceptance="not_assessed" if result["status"] == "running" else
                    "findings" if result["status"] != "completed" or coverage["findings"] else "manual_review_required",
                    story_turns=result["real_story_turns"], estimated_usd=result["estimated_usd"])
    audit.RESULT["status"] = result["status"]
    audit.save()
    atomic(audit.REPORT.with_name("coverage.json"), json.dumps(coverage, ensure_ascii=False, indent=2).encode())


def checkpoint(coverage, revision):
    from app.database import create_database_backup
    data = create_database_backup()
    atomic(audit.REPORT.with_name("checkpoint.sqlite3"), data)
    coverage["checkpoints"].append(revision)
    return data


def periods(saved):
    return {e["ref"]["id"]: (e["components"]["eden_ame_market_state"]["data"].get("last") or {}).get("period", 0)
            for e in saved["world_state"]["entity_states"] if "eden_ame_market_state" in e["components"]}


def source_ids(payload):
    try:
        prompt = json.loads(payload["messages"][-1]["content"])
        return [q["turn"] for q in prompt.get("topic_source_quotes", []) if type(q.get("turn")) is int]
    except (TypeError, IndexError, AttributeError, KeyError, ValueError):
        return []


class FiniteGuard(runner.BudgetGuard):
    deadline = 0

    async def post(self, url, *, headers=None, json=None, **kwargs):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError("elapsed limit")
        offset = len(audit.CALLS)
        try:
            return await asyncio.wait_for(super().post(url, headers=headers, json=json, **kwargs), remaining)
        finally:
            if len(audit.CALLS) > offset and audit.phase.startswith("turn-") and url.endswith("/chat/completions"):
                audit.CALLS[offset]["source_turns"] = source_ids(json)


def clock(state):
    return state["day_index"] * 1440 + state["minute_of_day"]


def score_memory(coverage, n, row, turn, preferred):
    if n not in OFFER and n not in QUESTIONS:
        return
    line = turn["dialogue"]
    expected = PROBES.get(n, (n,))
    tokens = all(re.search(pattern, line) for i in expected for pattern in TERMS[i])
    denial = bool(re.search(r"没(?:有)?(?:起过|说过|提过|定过)|未曾|不记得|记不清|从未|并非|不是[「‘“]?(?:汀芦|七斗|五斗)", line))
    same = bool(preferred and row["addressed"] == preferred == turn["speaker_name"])
    # Marker presence is an audit aid only, not proof of agreement, order or literary merit.
    item = dict(revision=n, anchor=n in OFFER, expected_turns=list(expected), marker_present=tokens,
                same_speaker=same, possible_denial=denial, real_story=row["real_story"],
                source_turns=row["source_turns"],
                original_sources_present=set(expected) <= set(row["source_turns"]) if n in PROBES else None)
    coverage["memory"].append(item)
    if not (tokens and same and row["real_story"]) or denial or item["original_sources_present"] is False:
        coverage["findings"].append([n, "review_callback"])


def record(coverage, row, body, preferred, before, saved, seen):
    n, lane = saved["turn_count"], row["lane"]
    prior, state = before["world_state"], saved["world_state"]
    delta = clock(state) - clock(prior)
    row["minutes"] = delta
    coverage["minutes"] += delta
    coverage["lanes"][lane] += 1
    if prior["entity_attributes"] != state["entity_attributes"]:
        coverage["attributes_changed"].append(n)
    old = periods(before)
    for name, p in periods(saved).items():
        if p > old.get(name, 0):
            coverage["market_periods"].append([n, name, p])
    if lane == "rule":
        rule = body["structured_action"]["action_id"]
        row["receipt"] = has_player_rule_receipt(saved, rule)
        if row["receipt"]:
            coverage["rules"][rule] += 1
    elif lane == "move":
        row["receipt"] = has_move_receipt(saved, body["player_action"]) and delta == 45
        if row["receipt"] and n == 72:
            coverage["excursion_origin"] = prior["current_location_id"]
    elif lane == "meeting":
        row["receipt"] = institution_effect(prior, saved, body["player_action"]) == "meeting_held"
    else:
        turn = saved["current_turn"]
        line = turn["dialogue"].strip()
        replaced = turn["speaker_role"] == "状态结算"
        if replaced or not row["real_story"] or not row["jev"] or not line:
            coverage["findings"].append([n, "conversation_not_fully_verified"])
        if line in seen:
            coverage["findings"].append([n, "duplicate_dialogue", seen[line]])
        seen[line] = n
        score_memory(coverage, n, row, turn, preferred)
    if row.get("receipt") is False or delta < 0:
        coverage["findings"].append([n, "missing_receipt_or_clock_error"])


def limit_reason(deadline, stalled, attempts):
    if time.monotonic() >= deadline:
        return "elapsed_limit"
    if audit.RESULT.get("estimate_limit_reached"):
        return "estimate_limit"
    if len(audit.CALLS) >= MAX_CALLS:
        return "call_limit"
    if stalled >= 3:
        return "no_progress_limit"
    if attempts >= MAX_ATTEMPTS:
        return "attempt_limit"
    return None


def play(client, sid, result, coverage, deadline, *, target=TARGET):
    from app.database import restore_database_backup
    path = "/api/sessions/" + sid
    current = audit.get(client, path)
    if current["turn_count"] != 0:
        raise RuntimeError("not a fresh synthetic save")
    result["world_title"] = current["world"].get("title")
    audit.archive_story(CASE, "opening", current, current["current_turn"])
    coverage["markets_configured"] = len(periods(current))
    checkpoint(coverage, 0)
    preferred = current["current_turn"]["speaker_name"]
    seen, stalled, broken_story = {}, 0, 0
    while result["committed"] < target:
        reason = limit_reason(deadline, stalled, len(result["turns"]))
        if reason:
            result["stop_reason"] = reason
            break
        n = current["turn_count"] + 1
        audit.phase = f"turn-{n}"
        lane, label, body = plan(client, path, current, coverage, n, preferred, stalled)
        attempt = len(result["turns"]) + 1
        body.update(request_id=f"ancient-{attempt}", director_style="natural_simulation")
        offset = len(audit.CALLS)
        response = client.post(path + "/turns", json=body)
        payload = response.json() if response.status_code == 200 else {}
        saved = audit.get(client, path)
        ev = classify_saved(current, saved, response.status_code, payload)
        calls = audit.CALLS[offset:]
        stories = [c for c in calls if c.get("task_type") == "story_turn" and c.get("status") == 200
                   and c.get("model_match") and c.get("story_shape") == "pass"
                   and c.get("requested_model") == STORY_MODEL]
        row = dict(attempt=attempt, outcome=ev.kind, cause=ev.reason, http=response.status_code, lane=lane,
                   revision=saved["turn_count"], reason_code=payload.get("reason_code"), model=payload.get("model"),
                   addressed=address(current, preferred) if lane == "conversation" else None,
                   warning_codes=audit.warning_codes(payload.get("state_warnings", [])),
                   real_story=bool(stories and payload.get("model") == STORY_MODEL),
                   source_turns=stories[-1].get("source_turns", []) if stories else [],
                   jev=any(c.get("status") == 200 and c.get("model_match") and
                           c.get("requested_model") == JEV_MODEL for c in calls))
        result["turns"].append(row)
        coverage["warnings"].update(row["warning_codes"])
        if ev.kind not in {"committed", "read_only", "preview", "not_executed", "rejected"}:
            result["stop_reason"] = "saved_evidence_inconsistent"
            break
        committed = ev.kind == "committed"
        if committed:
            result["committed"] += 1
        audit.archive_story(CASE, ev.kind, saved, saved["current_turn"] if committed else payload.get("turn"),
                            old=current["world_state"], player_input=label, request_id=body["request_id"])
        if committed:
            record(coverage, row, body, preferred, current, saved, seen)
            if lane == "conversation":
                broken_story = 0 if row["real_story"] else broken_story + 1
            if lane == "rule" and row["receipt"] and coverage["idempotency"] is None:
                offset = len(audit.CALLS)
                replay = client.post(path + "/turns", json=body)
                valid = replay.status_code == 409 and audit.get(client, path) == saved and len(audit.CALLS) == offset
                coverage["idempotency"] = {"revision": n, "pass": valid, "http": replay.status_code}
                if not valid:
                    result["stop_reason"] = "duplicate_request_unverified"
                    break
            if n % 10 == 0 or n % 25 == 0 or n == target:
                blob = checkpoint(coverage, n)
                if n % 25 == 0:
                    valid = restore_database_backup(blob) == 1 and audit.get(client, path) == saved
                    result["restore_checks"].append({"revision": n, "pass": valid})
                    if not valid:
                        result["stop_reason"] = "restore_inconsistent"
                        break
            if n % 5 == 0:
                audit.log(f"Confirmed gameplay: {n}/{target}")
            stalled = 0
        else:
            coverage["findings"].append([n, lane, ev.kind])
            stalled += 1
        current = saved
        flush(result, coverage)
        if broken_story >= 3:
            result["stop_reason"] = "three_consecutive_conversations_without_story_evidence"
            break
    result["status"] = "completed" if result["committed"] == target and not result.get("stop_reason") else "findings"
    flush(result, coverage)


def main():
    result, coverage = new_case(), new_coverage()
    audit.RESULT["cases"].append(result)
    audit.RESULT["run"] = {k: os.environ.get(k) for k in ("GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT")}
    key = os.environ.get("LLM_API_KEY", "").strip()
    story = Path(os.environ["EDEN_F10_STORY_PATH"])
    paths = [story, audit.REPORT, audit.REPORT.with_name("coverage.json"), audit.REPORT.with_name("checkpoint.sqlite3")]
    if (not os.environ.get("EDEN_F10_REPORT") or len({p.resolve() for p in paths}) < 4
            or any(p.exists() and p.stat().st_size for p in paths)):
        raise RuntimeError("new private paths required")
    start = time.monotonic()
    deadline = start + SECONDS
    flush(result, coverage)
    try:
        if not key:
            raise RuntimeError("missing configured provider secret")
        with tempfile.TemporaryDirectory(prefix="eden-ancient-") as tmp:
            audit.configure(Path(tmp) / "ancient.sqlite3", key)
            os.environ["EDEN_F10_CALL_LIMIT"] = str(MAX_CALLS)
            os.environ["EDEN_SESSION_BUDGET_USD"] = str(LIMIT)
            from app.main import app
            from app.services import llm_client, jev_client
            runner.LIMIT = LIMIT
            FiniteGuard.deadline = deadline
            adapter = SimpleNamespace(AsyncClient=FiniteGuard, Timeout=audit.httpx.Timeout)
            llm_client.httpx = jev_client.httpx = adapter
            logging.disable(logging.CRITICAL)
            with audit.TestClient(app, raise_server_exceptions=False) as client:
                audit.CASES[CASE] = WORLD
                sid = audit.construction(client, CASE, result)
                result["world_source"] = "fresh_wcs"
                try:
                    play(client, sid, result, coverage, deadline)
                finally:
                    if coverage["checkpoints"][-1:] != [result["committed"]]:
                        checkpoint(coverage, result["committed"])
    except Exception as error:
        result.update(status="findings", failure={"phase": audit.phase, "type": type(error).__name__})
    finally:
        result["elapsed_seconds"] = round(time.monotonic() - start, 2)
        flush(result, coverage)
        audit.log(f"FINAL {result['status']} committed={result['committed']} calls={len(audit.CALLS)}")
    return 0 if result["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
