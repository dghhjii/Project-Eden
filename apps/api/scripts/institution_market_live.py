"""One bounded, private, synthetic saved-game audit. No model owns settlement."""
import json
import logging
import os
import re
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

from scripts import ancient_200, f10_story_100 as runner
from scripts.f10_turn_evidence import classify_saved, institution_effect

audit = runner.audit
Guard = ancient_200.FiniteGuard
FRESH = "generated-institution-market"
CONTROL = "authored-institution-market-control"
USD, CALLS, SECONDS, CONSTRUCTION_SECONDS = .65, 50, 900, 390
PROMPT = (
    "原创现代小城粮行。玩家是粮行新任掌柜，从办公间开始，和一位全天值守且拥有日常经营权限的账房同场。"
    "必需可操作的组织和真实单品市场，市场不是背景。请用审核配置绑定粮行、掌柜和账房，"
    "包括真实组织岗位、经营会议权限与本地组织根；掌柜有内部管理权限，账房有日常活动和市场交易权限。"
    "只配置一个粮食市场，15分钟一期，有固定价格和现成有资金的市场及可供货的粮行，"
    "让一个具体在场的授权代表真实卖出粮食并让库存和资金变化，不引入外部流入。"
    "三项普通行动是检查库存、整理账目、休息。开局同时有可执行普通行动、已在场的另一名代表、实际可开的会议。"
    "不借贷、不写预设结果，不给玩家凭空发钱。"
)


def authored_world():
    """Reuse proven native test definitions; never presented as generated."""
    from app.schemas import NPCScheduleEntry
    from app.services.oae_organization import CONFIG
    from test_ame_market import case, base
    from test_urs_rights import pool, ref
    world, _ = case(base(traders=[dict(faction="guild", actor="worker", side="sell", quantity=10, limit_price=1)]))
    world.title = "合成对照：白栎粮行"
    world.protagonist_role = "新任掌柜"
    world.opening_narration = "粮行一早开门，账房带着货簿进了议事间。"
    world.opening_line = "今天先议库存和钱账。"
    world.opening_location_id = world.world_bible.locations[0].id
    world.opening_speaker_id = "worker"
    world.opening_present_ids = ["hero", "worker", "mira"]
    org = world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["offices"]["manager"]["actions"] = sorted(set(org["offices"]["manager"]["actions"] + ["other"]))
    org["offices"]["chair"] = {"title":"掌柜","rank":70,"actions":["internal_reform","trade"]}
    org["assignments"]["hero"] = "chair"
    for c in world.world_bible.characters:
        if c.id in {"worker", "mira"}:
            c.daily_schedule = [NPCScheduleEntry(id="opening-duty",start_minute=0,end_minute=1440,
                     location_id=world.opening_location_id,activity="在粮行值守")]
    hero, mira = ref("character","hero"), ref("character","mira")
    world.world_bible.entities.append(pool("fixture-equity",ref("faction","guild"),
        [(hero,40),(mira,60)],["ownership","vote","revenue"],transfer_rule="consent",
        cash_attribute="money",terms={"fixture-five":{"operation":"transfer",
            "source": hero.model_dump(mode="json"), "recipient": mira.model_dump(mode="json"),
            "units":5, "cash":3, "npc_values":{"mira":100}}}))
    return world


def reviewed_control(client):
    # F5's *initial detached draft only* must be offline. Temporarily disable
    # primary and JEV under disposable process scope, not in a player account.
    names = ("LLM_API_KEY","JEV_API_KEY")
    saved = {k: os.environ.pop(k, None) for k in names}
    try:
        draft = audit.post(client,"/api/worlds/review/compile",{"prompt":"粮行合成规则对照，无真实存档"})
    finally:
        os.environ.update({k:v for k,v in saved.items() if v is not None})
    world = authored_world()
    world.id = draft["world"]["id"]
    path = f"/api/worlds/review/{draft['draft_id']}"
    edited = audit.post(client,path+"/edit",{"expected_revision_id":draft["revision"]["revision_id"],
                                            "world":world.model_dump(mode="json")})
    return audit.post(client,path+"/confirm",{"expected_revision_id":edited["revision"]["revision_id"],
                                             "confirmed":True})["session_id"]


def result_case(case, source):
    result = {"case":case,"world_source":source,"status":"running","turns":[],"committed":0,"findings":[]}
    audit.RESULT["cases"].append(result)
    audit.save()
    return result


def take_turn(client, path, current, result, label, action):
    attempt = len(result["turns"]) + 1
    body = {"request_id":f"institution-{attempt}","player_action":action,"director_style":"natural_simulation"}
    audit.phase = f"turn-{current['turn_count'] + 1}"
    offset = len(audit.CALLS)
    response = client.post(path+"/turns", json=body)
    payload = response.json() if response.status_code == 200 else {}
    saved = audit.get(client,path)
    ev = classify_saved(current,saved,response.status_code,payload)
    calls = audit.CALLS[offset:]
    row = {"attempt":attempt,"outcome":ev.kind,"http":response.status_code,"revision":saved["turn_count"],
           "reason_code":payload.get("reason_code"),"warning_codes":audit.warning_codes(payload.get("state_warnings",[])),
           "real_story":payload.get("model") == ancient_200.STORY_MODEL and any(c.get("task_type")=="story_turn"
               and c.get("status")==200 and c.get("model_match") and c.get("story_shape")=="pass" for c in calls),
           "real_jev":any(c.get("requested_model")==ancient_200.JEV_MODEL and c.get("status")==200
                          and c.get("model_match") for c in calls)}
    result["turns"].append(row)
    if ev.kind == "committed":
        result["committed"] += 1
    if ev.kind in {"committed","read_only","preview","not_executed","rejected"}:
        audit.archive_story(result["case"],ev.kind,saved,saved["current_turn"] if ev.kind == "committed" else payload.get("turn"),
                            player_input=label,request_id=body["request_id"],old=current["world_state"])
    audit.save()
    return saved, row, body


def models(saved):
    from app.schemas import WorldDefinition, WorldState
    return WorldDefinition.model_validate(saved["world"]), WorldState.model_validate(saved["world_state"])


def market_evidence(before, after):
    """Persisted goods, cash, period/event, and native settlement replay."""
    from app.services import ame_market as ame
    world, old = models(before)
    _, state = models(after)
    ame.validate_continuation(world, old, state)
    evidence = []
    old_factions = {r.faction_id:r.resource_levels for r in old.faction_states}
    new_factions = {r.faction_id:r.resource_levels for r in state.faction_states}
    for key,(entity, spec, _, fp) in ame.configurations(world, state).items():
        pre, post = ame._pool(old,entity,spec,fp), ame._pool(state,entity,spec,fp)
        receipt = post.last
        if (not receipt or receipt.period <= (pre.last.period if pre.last else 0) or receipt.turn != state.turn_index
                or not spec.cash_attribute or receipt.external_cash or receipt.imports or receipt.exports):
            continue
        event_id = ame._event_id(world,entity,receipt.period)
        if not any(e.id == event_id and e.turn_index == state.turn_index for e in state.events):
            continue
        for faction,trade in receipt.trades.items():
            delta = receipt.changes.get(faction)
            k = "faction:"+faction
            if delta is None or faction not in old_factions or k not in old.entity_attributes or k not in state.entity_attributes:
                continue
            paid = state.entity_attributes[k][spec.cash_attribute] - old.entity_attributes[k][spec.cash_attribute]
            goods = new_factions[faction].get(spec.resource,0) - old_factions[faction].get(spec.resource,0)
            if not paid or goods != delta.goods or paid != delta.cash:
                continue
            # A positive priced movement, not merely a quote/production/tax.
            if not ((trade.side=="sell" and paid>0 and goods<=-trade.quantity) or
                    (trade.side=="buy" and paid<0 and goods>=trade.quantity)):
                continue
            if post.cash-pre.cash+sum(delta.cash for delta in receipt.changes.values()) != 0:
                continue
            evidence.append({"market":key,"period":receipt.period,"actor":trade.actor,"side":trade.side,
                             "units":trade.quantity,"faction_goods_delta":goods,"faction_cash_delta":paid,
                             "market_cash_delta":post.cash-pre.cash,"receipt_id":event_id})
    return evidence


def menu(client, path):
    return audit.get(client,path+"/ui-actions?institutions=true&opportunities=true")["actions"]


def verify_control_consent(client,path,current,result):
    from app.services import urs_rights as rights, urs_transactions as tx
    world, old = models(current)
    sign = next((a for a in menu(client,path) if a["command"] == "权益 同意 fixture-equity fixture-five character:hero"),None)
    if not sign:
        raise RuntimeError("fixture_consent_not_offered")
    def holding(state):
        return {h.holder.storage_key:h.units for h in rights.current_entries(world,state)["fixture-equity"][1].holders}
    def entries(state):
        return [r for r in tx._read(world,state)[2].get("fixture-equity",[]) if r.term=="fixture-five" and not r.reset]
    if holding(old)!={"character:hero":40,"character:mira":60} or any(r.actor=="hero" for r in entries(old)):
        raise RuntimeError("premature_transfer_or_player_consent")
    saved,row,_body = take_turn(client,path,current,result,sign["label"],sign["command"])
    effect = institution_effect(old.model_dump(mode="json"),saved,sign["command"])
    if row["outcome"]!="committed" or effect not in {"signature_receipt_only","settlement_receipt"}:
        raise RuntimeError("no_canonical_rights_signature")
    _, end = models(saved)
    if not any(r.settled for r in entries(end)):
        if holding(end) != holding(old):
            raise RuntimeError("pending_signature_changed_holdings")
        saved, wait, _body = take_turn(client,path,saved,result,"经过下一经营期以等待对方独立答复",
                                       f"界面行动 {saved['turn_count']} 等待 15")
        if wait["outcome"]!="committed":
            raise RuntimeError("rights_period_did_not_commit")
        _, end = models(saved)
    record = entries(end)
    if (holding(end)!={"character:hero":35,"character:mira":65} or len(record)!=2
            or {r.actor for r in record}!={"hero","mira"} or not any(r.settled for r in record)):
        raise RuntimeError("independent_counterpart_or_settlement_missing")
    account_delta = [end.entity_attributes[k]["money"] - old.entity_attributes[k]["money"]
                     for k in ("character:hero", "character:mira")]
    if account_delta != [3,-3]:
        raise RuntimeError("rights_cash_did_not_settle")
    result["rights"] = {"status":"independent_signatures_and_settlement","actors":["hero","mira"],
                        "holdings_before":[40,60],"holdings_after":[35,65],"units_conserved":True,
                        "cash_deltas":account_delta}
    return saved


def ready_menu(client, path, world, state):
    from app.services import ame_market as ame
    markets = ame.configurations(world,state)
    periods = [spec.period_minutes for _,spec,_,_ in markets.values() if spec.traders and spec.cash_attribute
               and spec.period_minutes <= 60]
    meeting = next((a for a in menu(client,path) if re.fullmatch(r"组织 \S+ 会议",a.get("command",""))),None)
    return meeting, periods


def play(client, sid, result, *, control=False, require_live=True):
    path = "/api/sessions/"+sid
    current = audit.get(client,path)
    if current["turn_count"]!=0:
        raise RuntimeError("not_a_fresh_save")
    audit.archive_story(result["case"],"opening",current,current["current_turn"])
    opening_partner = current["current_turn"]["speaker_name"]
    result["world_title"] = current["world"]["title"]
    world, state = models(current)
    meeting, periods = ready_menu(client,path,world,state)
    if not meeting or not periods:
        result["findings"].append("no_ready_meeting" if not meeting else "no_short_trade_market")
        return False
    observed,row,_ = take_turn(client,path,current,result,"只读观察当前场景","观察当前场景")
    if row["outcome"]!="read_only" or observed!=current:
        raise RuntimeError("inspection_changed_save")
    if control:
        blocked,negative,_ = take_turn(client,path,current,result,"对照：尝试未经授权的其他组织会议","组织 buyer 会议")
        if negative["outcome"] not in {"read_only","rejected","not_executed"} or blocked!=current:
            raise RuntimeError("unauthorized_meeting_changed_save")
        result["authority_negative"] = "no_commit_and_no_state_change"
    old = current
    current,row,meeting_body = take_turn(client,path,current,result,meeting["label"],meeting["command"])
    if row["outcome"]!="committed" or institution_effect(old["world_state"],current,meeting["command"])!="meeting_held":
        result["findings"].append("no_canonical_meeting_receipt")
        return False
    result["meeting"] = {"status":"authorized_assembled_meeting","revision":current["turn_count"]}
    result["market"] = market_evidence(old,current)
    if not result["market"]:
        old = current
        current,row,_ = take_turn(client,path,current,result,"显式走过一个市场期",
                                   f"界面行动 {current['turn_count']} 等待 {min(periods)}")
        if row["outcome"]!="committed":
            result["findings"].append("market_clock_not_committed")
            return False
        result["market"] = market_evidence(old,current)
    if not result["market"]:
        result["findings"].append("market_period_without_verified_paid_trade")
        return False
    if control:
        current = verify_control_consent(client,path,current,result)
    else:
        result["rights"] = {"status":"not_exercised"}
    # Only after mechanical evidence. A model speaks as a present character;
    # it cannot fabricate the audited meeting/settlement.
    before = current
    actor = ancient_200.address(current, opening_partner)
    story_committed = False
    result["story_verified"] = False
    if not actor:
        result["findings"].append("no_present_story_partner")
    else:
        for label in (f"我找{actor}当面谈谈：请说说开会后最该复核的账目，以及你自己的顾虑。",
                      f"我和{actor}商量：请提出一条不同于账面数字的经营顾虑。"):
            current,row,_=take_turn(client,path,before,result,label,label)
            if row["outcome"]=="committed":
                story_committed = True
                break
            if row["outcome"]!="read_only" or current!=before:
                break
        result["story_verified"] = story_committed and row["real_story"] and row["real_jev"] and (
            current["current_turn"]["speaker_role"] != "状态结算"
            and current["current_turn"]["speaker_name"] == actor) and bool(current["current_turn"]["dialogue"].strip())
    if not story_committed:
        result["findings"].append("story_did_not_commit")
    elif not result["story_verified"] and require_live:
        result["findings"].append("live_model_story_evidence_missing")
    path_save = audit.REPORT.with_name("checkpoint.sqlite3")
    snap = client.get("/api/system/backup")
    if snap.status_code!=200:
        raise RuntimeError("backup_failed")
    ancient_200.atomic(path_save,snap.content)
    loaded = client.post("/api/system/restore",content=snap.content)
    result["restore_verified"] = loaded.status_code == 200 and loaded.json().get("session_count") == 1 and audit.get(client,path)==current
    calls = len(audit.CALLS)
    again = client.post(path+"/turns",json=meeting_body)
    result["replay_verified"] = again.status_code == 409 and audit.get(client,path)==current and len(audit.CALLS)==calls
    return result["restore_verified"] and result["replay_verified"] and story_committed and (
        result["story_verified"] or not require_live)


def main():
    start = time.monotonic()
    deadline = start + SECONDS
    key = os.environ.get("LLM_API_KEY","").strip()
    if not key or not os.environ.get("EDEN_F10_REPORT") or not os.environ.get("EDEN_F10_STORY_PATH"):
        raise RuntimeError("credential and private output paths required")
    report_path, story_path = audit.REPORT, Path(os.environ["EDEN_F10_STORY_PATH"])
    paths = [report_path,story_path,report_path.with_name("checkpoint.sqlite3")]
    if len({p.resolve() for p in paths})!=len(paths) or any(p.exists() and p.stat().st_size for p in paths):
        raise RuntimeError("new private paths required")
    audit.RESULT["run"] = {k:os.environ.get(k) for k in ("GITHUB_SHA","GITHUB_RUN_ID","GITHUB_RUN_ATTEMPT")}
    audit.RESULT["authorization"] = {"call_limit":CALLS,"estimate_usd":USD,"seconds":SECONDS}
    runner.LIMIT = USD
    audit.RESULT["generated_probe"] = {}
    logging.disable(logging.CRITICAL)
    run_result = None
    control = False
    try:
        with tempfile.TemporaryDirectory(prefix="eden-institution-market-") as tmp:
            db = Path(tmp)/"generated.sqlite3"
            audit.configure(db,key)
            os.environ["EDEN_F10_CALL_LIMIT"] = str(CALLS)
            os.environ["EDEN_SESSION_BUDGET_USD"] = str(USD)
            from app.main import app
            from app.services import llm_client,jev_client
            adapter = SimpleNamespace(AsyncClient=Guard,Timeout=audit.httpx.Timeout)
            llm_client.httpx = jev_client.httpx = adapter
            with audit.TestClient(app,raise_server_exceptions=False) as client:
                audit.CASES[FRESH] = PROMPT
                Guard.deadline = start + CONSTRUCTION_SECONDS
                try:
                    sid = audit.construction(client,FRESH,audit.RESULT["generated_probe"])
                except Exception as exc:
                    audit.RESULT["generated_probe"]["failure"] = {"phase":audit.phase,"type":type(exc).__name__}
                    sid = None
                Guard.deadline = deadline
                if sid:
                    try:
                        path = "/api/sessions/"+sid
                        world,state = models(audit.get(client,path))
                        meeting,periods = ready_menu(client,path,world,state)
                        audit.RESULT["generated_probe"]["initial_meeting_offered"] = bool(meeting)
                        audit.RESULT["generated_probe"]["short_trade_periods"] = periods
                        if not (meeting and periods):
                            audit.RESULT["generated_probe"]["failure"] = {"phase":"initial_products","type":"no_ready_meeting_or_market"}
                            sid = None
                    except Exception as exc:
                        audit.RESULT["generated_probe"]["failure"] = {"phase":"initial_products","type":type(exc).__name__}
                        sid = None
                if sid:
                    generated = result_case(FRESH,"fresh_wcs")
                    run_result = generated
                    try:
                        generated["status"] = "completed" if play(client,sid,generated) else "findings"
                    except Exception as exc:
                        generated.update(status="findings",failure={"phase":audit.phase,"type":type(exc).__name__})
                # A distinct DB and result; never replace the generated game's
                # audited opening. No extra construction/model fixture calls.
                if (run_result is None or run_result["status"]!="completed") and (
                        time.monotonic() < deadline and len(audit.CALLS)<CALLS):
                    control = True
                    audit.RESULT["control_only_does_not_pass_generation"] = True
                    os.environ["EDEN_DATABASE_PATH"] = str(Path(tmp)/"authored.sqlite3")
                    audit.phase = "authored_review"
                    sid = reviewed_control(client)
                    run_result = result_case(CONTROL,"explicit_authored_reviewed_fixture")
                    run_result["status"] = "completed" if play(client,sid,run_result,control=True) else "findings"
    except Exception as exc:
        if run_result is not None and run_result["status"]=="running":
            run_result["status"]="findings"
        audit.RESULT["failure"] = {"phase":audit.phase,"type":type(exc).__name__}
    finally:
        audit.RESULT["estimated_usd"] = round(sum(runner.rate_cost(c) for c in audit.CALLS),8)
        audit.RESULT["elapsed_seconds"] = round(time.monotonic()-start,2)
        overall = "completed" if run_result and run_result["status"]=="completed" and not control else "findings"
        audit.RESULT["status"] = overall
        audit.save()
        audit.log(f"FINAL {overall} control={control} calls={len(audit.CALLS)}")
    return 0 if overall=="completed" else 1


if __name__=="__main__":
    raise SystemExit(main())
