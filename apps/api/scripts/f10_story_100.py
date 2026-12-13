"""Bounded live narrative run in one disposable, reviewed synthetic session."""
import os
import asyncio
import json
import logging
import tempfile
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from scripts import f10_real_player as audit
from scripts.f10_turn_evidence import classify_saved, has_player_rule_receipt

TARGET = 100
MAX_ATTEMPTS = 160
MAX_CALLS = 420
LIMIT = 7.0  # Conservative estimate, not a provider invoice.
CASE = "eden-story-100"
SYSTEM = (
    "你是游戏玩家，不是旁白、导演或裁判。目标是从一场小生意开始，"
    "和已出场角色建立合作并做成一项可信的经营项目。只知道题面和主角亲历信息。"
    "延续上一场未解决的问题；如果同一请求被设为只读、拒绝、或没有合适对象，不重复，"
    "换成另一项具体可行的行动。优先发起具体的当面说话、商量、协作，使用『我找某人谈谈某个具体议题』这类现在时；"
    "角色必须在场，不能替对方答应、创造钱货或要求系统改变规则。必要时才用普通规则或移动。"
    "不要用反复等待、泛泛观察、抄录或相同动作凑数。"
    "仅输出 JSON：直接行动用 {\"text\":\"不超过150个字的角色行动\"}，"
    "从当前确实可用的选项选一个用 {\"option\":0}。"
)


def rate_cost(row):
    usage = row.get("usage") or {}
    i = usage.get("prompt_tokens", usage.get("input_tokens"))
    o = usage.get("completion_tokens", usage.get("output_tokens"))
    if type(i) is not int or type(o) is not int:
        i = row.get("request_bytes", 0) + 512
        o = row.get("max_tokens") or 24576
    if row.get("requested_model") == audit.MODELS[audit.BASE + "/systemone"]:
        return i * 0.042 / 1e6
    return (i * 0.30 + o * 1.20) / 1e6

 
def payload_size(payload):
    return len(json.dumps(payload, ensure_ascii=False).encode())


class BudgetGuard(audit.Guard):
    async def post(self, url, *, headers=None, json=None, **kwargs):
        if url not in audit.MODELS or not isinstance(json, dict) or json.get("model") != audit.MODELS[url]:
            raise RuntimeError("provider allowlist")
        reserve = rate_cost({"requested_model": audit.MODELS[url], "max_tokens": json.get("max_tokens"),
                             "request_bytes": payload_size(json)})
        if sum(rate_cost(c) for c in audit.CALLS) + reserve > LIMIT:
            audit.RESULT["estimate_limit_reached"] = True
            raise RuntimeError("estimated cost limit")
        return await super().post(url, headers=headers, json=json, **kwargs)


def player_planner(key):
    def ask(system, data, max_tokens):
        async def run():
            from app.services.completion_port import parse_completion_response
            from app.services.llm_client import parse_json_content
            url = audit.BASE + "/chat/completions"
            async with BudgetGuard(timeout=audit.httpx.Timeout(100)) as port:
                response = await port.post(url,
                    headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"},
                    json={"model":audit.MODELS[url], "max_tokens":max_tokens,
                          "messages":[{"role":"system","content":system},
                                      {"role":"user","content":json.dumps(data,ensure_ascii=False)}],
                          "temperature":0.35})
                response.raise_for_status()
                return parse_json_content(parse_completion_response(response.json(),audit.MODELS[url]).content)
        return asyncio.run(run())
    return ask


def shortlist(ordinary, ui):
    out = []
    for row in ordinary:
        out.append((row["label"], {"structured_action": row["selection"]}))
    for row in ui.get("locations", []):
        if isinstance(row.get("move"), str) and row["move"]:
            out.append((f"前往{row['name']}", {"player_action": row["move"]}))
    for row in ui.get("actions", []):
        command = row.get("command")
        if isinstance(command, str) and command and not command.startswith(("机制 ", "轮回", "自定义", "界面行动 ")):
            out.append((row.get("label") or command, {"player_action": command}))
    return out[:46]


def pick(answer, menu):
    if isinstance(answer, dict) and set(answer) == {"option"} and type(answer["option"]) is int:
        i = answer["option"]
        if 0 <= i < len(menu):
            label, body = menu[i]
            return label, dict(body)
    if isinstance(answer, dict) and set(answer) == {"text"} and isinstance(answer["text"], str):
        s = answer["text"].strip()
        if 0 < len(s) <= 150 and not s.startswith(("机制 ", "轮回", "自定义", "界面行动 ")):
            return s, {"player_action": s}
    raise ValueError("invalid plan or special command")


def visible_scene(turn):
    return {k: turn.get(k) for k in ("chapter", "narration", "speaker_name", "dialogue")} | {
        "choices": [x.get("label") for x in turn.get("choices", []) if isinstance(x,dict)]}


def initial_save(client, result, *, require_generated=False):
    # One real WCS attempt. Never replace or restart an existing saved world.
    from scripts.f10_enterprise_300 import reviewed_world
    audit.CASES[CASE] = ("原创现代商业故事，玩家是刚接手一家小企业的经理，"
        "从公司办公室开局，围绕一笔新订单和同事开展工作。人物3至5位、精简场景，"
        "有真实的研究、经营与精力恢复规则，至少两个开局可执行的行动。"
        "保持题材写实与人物意愿独立，不预写结局。")
    try:
        sid = audit.construction(client, CASE, result)
        result["world_source"] = "fresh_wcs"
        return sid
    except Exception as error:
        result["fresh_wcs_failure"] = {"phase": audit.phase, "type": type(error).__name__}
        if require_generated:
            raise
        sessions = audit.get(client, "/api/sessions")["sessions"]
        if len(sessions) == 1 and result.get("confirm_http") == 200:
            result["world_source"] = "fresh_wcs_with_opening_findings"
            return sessions[0]["session_id"]
        if sessions:
            raise RuntimeError("unexpected additional save")
    # This is marked as a fixed start, not counted as successful WCS.
    audit.phase = "reviewed_fixture"
    key = os.environ.pop("LLM_API_KEY")
    try:
        draft = audit.post(client, "/api/worlds/review/compile", {"prompt": "虚构企业连续实玩验收"})
    finally:
        os.environ["LLM_API_KEY"] = key
    world = reviewed_world()
    world.id = draft["world"]["id"]
    path = "/api/worlds/review/" + draft["draft_id"]
    edited = audit.post(client, path + "/edit", {"expected_revision_id": draft["revision"]["revision_id"],
        "world": world.model_dump(mode="json")})
    saved = audit.post(client, path + "/confirm", {"expected_revision_id": edited["revision"]["revision_id"],
        "confirmed": True})
    result["world_source"] = "explicit_reviewed_fixture_after_failed_wcs"
    return saved["session_id"]


def play(client, sid, result, ask, *, target=TARGET, max_attempts=MAX_ATTEMPTS, seconds=6300):
    from app.database import create_database_backup, restore_database_backup
    path = "/api/sessions/" + sid
    current = audit.get(client, path)
    if current["turn_count"] != 0:
        raise RuntimeError("not a fresh synthetic save")
    case = result["case"]
    audit.archive_story(case, "opening", current, current["current_turn"])
    result["world_title"] = current["world"].get("title")
    recent = []
    last = None
    pending = None
    stalled = 0
    deadline = time.monotonic() + seconds
    while result["committed"] < target and len(result["turns"]) < max_attempts:
        if time.monotonic() >= deadline or stalled >= 10 or len(audit.CALLS) >= MAX_CALLS:
            result["stop_reason"] = ("elapsed_limit" if time.monotonic() >= deadline else
                                     "no_progress_limit" if stalled >= 10 else "call_limit")
            break
        current_state = current["world_state"]
        revision = current["turn_count"]
        audit.phase = "player-plan-" + str(revision + 1)
        menu = shortlist(audit.read_ordinary_options(client, path, revision),
                         audit.get(client, path+"/ui-actions?institutions=true&opportunities=true"))
        if pending is not None:
            menu.insert(0,pending)
        data = {"scene": visible_scene(current["current_turn"]), "recent": recent[-6:],
                "last_non_progress": last, "turn": revision, "world": result["world_title"],
                "history_anchor": recent[::12][-6:], "options": [label for label, _ in menu]}
        try:
            label, body = pick(ask(SYSTEM, data, 4096), menu)
        except Exception as error:
            result["turns"].append({"outcome":"uncovered", "reason":type(error).__name__, "phase":"player_plan"})
            stalled += 1
            last = {"outcome":"planning_failed", "instruction":"change strategy; use exact option number if unsure"}
            audit.save()
            continue
        number = len(result["turns"]) + 1
        body["request_id"] = "story100-" + str(number)
        body["director_style"] = "natural_simulation"
        audit.phase = "turn-" + str(revision + 1)
        first_call = len(audit.CALLS)
        response = client.post(path + "/turns", json=body)
        payload = response.json() if response.status_code == 200 else None
        saved = audit.get(client, path)
        evidence = classify_saved(current, saved, response.status_code, payload)
        row = {"attempt":number, "outcome":evidence.kind, "cause":evidence.reason,
               "http":response.status_code, "model":(payload or {}).get("model"),
               "reason_code":(payload or {}).get("reason_code"),
               "warning_codes":audit.warning_codes((payload or {}).get("state_warnings", []))}
        row["real_story"] = bool(
            row["model"] == audit.MODELS[audit.BASE+"/chat/completions"]
            and any(call.get("task_type") == "story_turn" and call.get("status") == 200
                    and call.get("model_match") and call.get("story_shape") == "pass"
                    for call in audit.CALLS[first_call:]))
        pending = None
        if evidence.kind == "committed":
            result["committed"] += 1
            row["revision"] = saved["turn_count"]
            rule = body.get("structured_action", {}).get("action_id")
            if rule:
                row["rule_receipt"] = has_player_rule_receipt(saved, rule)
            if result["committed"] % 25 == 0:
                restored = restore_database_backup(create_database_backup())
                check = restored == 1 and audit.get(client,path) == saved
                result["restore_checks"].append({"revision": saved["turn_count"], "pass":check})
            scene = visible_scene(saved["current_turn"])
            recent.append({"turn":saved["turn_count"], "action":label, "scene":scene})
            stalled = 0
            last = None
        elif evidence.kind in {"read_only", "preview", "not_executed", "rejected"}:
            stalled += 1
            offer = (payload or {}).get("confirmation_option")
            if (isinstance(offer,dict) and isinstance(offer.get("selection"),dict)
                    and offer["selection"].get("revision")==revision and isinstance(offer.get("label"),str)):
                pending = ("确认：" + offer["label"], {"structured_action": offer["selection"]})
            last = {"outcome":evidence.kind, "action":label,
                    "reply":visible_scene((payload or {}).get("turn") or {}),
                    "confirmation":((payload or {}).get("confirmation_option") or {}).get("label")}
        result["turns"].append(row)
        if evidence.kind in {"committed", "read_only", "preview", "not_executed", "rejected"}:
            audit.archive_story(case,evidence.kind,saved,
                saved["current_turn"] if evidence.kind=="committed" else (payload or {}).get("turn"),
                old=current_state, player_input=label, request_id=body["request_id"])
        audit.save()
        current=saved
        if evidence.kind in {"unknown","invalid"} or any(not x["pass"] for x in result["restore_checks"]):
            result["stop_reason"] = "evidence_or_restore_inconsistent"
            break
        if result["committed"] and result["committed"] % 5 == 0 and evidence.kind == "committed":
            audit.log(f"Confirmed gameplay: {result['committed']}/{target}")
    result["real_story_turns"] = sum(r.get("outcome")=="committed" and r.get("real_story") is True for r in result["turns"])
    result["outcomes"] = dict(Counter(x["outcome"] for x in result["turns"]))
    result["status"] = "completed" if result["committed"]==target and not result.get("stop_reason") else "findings"
    audit.save()


def main():
    result = {"case":CASE, "target":TARGET, "turns":[], "restore_checks":[], "committed":0, "status":"running"}
    audit.RESULT["cases"].append(result)
    audit.RESULT["run"] = {k:os.environ.get(k) for k in ("GITHUB_SHA","GITHUB_RUN_ID","GITHUB_RUN_ATTEMPT")}
    audit.save()
    try:
        key=os.environ.get("LLM_API_KEY", "").strip()
        if not key:
            raise RuntimeError("missing configured provider secret")
        with tempfile.TemporaryDirectory(prefix="eden-story100-") as tmp:
            audit.configure(Path(tmp)/"story.sqlite3",key)
            os.environ["EDEN_F10_CALL_LIMIT"]=str(MAX_CALLS)
            os.environ["EDEN_SESSION_BUDGET_USD"]=str(LIMIT)
            from app.main import app
            from app.services import llm_client,jev_client
            audit.Guard=BudgetGuard
            adapter=SimpleNamespace(AsyncClient=BudgetGuard,Timeout=audit.httpx.Timeout)
            llm_client.httpx=adapter
            jev_client.httpx=adapter
            logging.disable(logging.CRITICAL)
            with audit.TestClient(app,raise_server_exceptions=False) as client:
                sid=initial_save(client,result)
                play(client,sid,result,player_planner(key))
    except Exception as error:
        result["status"]="findings"
        result["failure"]={"phase":audit.phase,"type":type(error).__name__}
    finally:
        result["real_jev_calls"]=sum(x.get("status")==200 and x.get("model_match") and x["requested_model"].startswith("typesafe") for x in audit.CALLS)
        result["estimated_usd"]=round(sum(rate_cost(x) for x in audit.CALLS),8)
        audit.RESULT["status"]=result["status"]
        audit.save()
        audit.log(f"FINAL {result['status']} committed={result['committed']} calls={len(audit.CALLS)}")
    return 0 if result["status"]=="completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
