"""One bounded W1 real-provider smoke test; no user saves or credential output."""
from __future__ import annotations
import logging
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
import httpx
from fastapi.testclient import TestClient
import f10_real_player as audit


def run_native_cases(client,rows):
    from app.repositories.sessions import create_session,get_session
    from app.services.native_intent import quoted_rights_alias
    from app.services.ui_actions import catalogue
    from app.services.npl3_configuration import panel
    from app.services.urs_rights import direct_fraction
    from test_urs_rights import world_case,ref,pool
    from test_oae_operations import OPENING
    from test_npl3_mechanism import case as mechanism_case,OPENING as MECHANISM_OPENING,balance

    def run(name,fn):
        audit.phase="wp1-"+name
        row={"case":name,"status":"running"}
        rows.append(row)
        start=len(audit.CALLS)
        try:
            fn(row)
            row["status"]="pass"
        except Exception as exc:
            row["status"]="finding"
            row["failure_type"]=type(exc).__name__
        finally:
            row["provider_calls"]=len(audit.CALLS)-start
            audit.save()
            audit.log("WP1 "+name+" "+row["status"]+" calls="+str(row["provider_calls"]))

    def rights_case(row):
        from app.services.director_system_context import known_settlement_stages
        from app.services.event_semantics import retained_event_semantics
        world=world_case()
        next(c for c in world.world_bible.characters if c.id=="mira").simulation_tier="core"
        hero,mira,guild=ref("character","hero"),ref("character","mira"),ref("faction","guild")
        world.world_bible.entities=[pool("equity",guild,[(hero,40),(mira,60)],
            ["ownership","vote"],transfer_rule="consent",cash_attribute="money",
            terms={"sale":{"operation":"transfer","source":hero.model_dump(mode="json"),
            "recipient":mira.model_dump(mode="json"),"units":5,"cash":3,"npc_values":{"mira":100}}})]
        sid=create_session(world,OPENING)["session_id"]
        before=get_session(sid)["world_state"]
        path=f"/api/sessions/{sid}/turns"
        detail=next(t for t in catalogue(world,before,institutions=True,focus="rights:equity")["terms"]
                    if t["command"]=="权益 同意 equity sale character:hero")
        phrase=quoted_rights_alias(detail)
        assert phrase
        wrong=client.post(path,json={"player_action":phrase.replace("金额3","金额300"),"request_id":"wrong"})
        row["wrong_amount_http"]=wrong.status_code
        assert get_session(sid)["world_state"]==before
        response=client.post(path,json={"player_action":phrase,"request_id":"correct"})
        row["http"]=response.status_code
        assert response.status_code==200
        after=get_session(sid)["world_state"]
        assert after.turn_index==before.turn_index+1
        assert direct_fraction(world,before,hero,guild,"ownership")==direct_fraction(world,after,hero,guild,"ownership")
        assert before.entity_attributes==after.entity_attributes
        stages=known_settlement_stages(world,after,retained_event_semantics(world,after))
        assert any(s["stage"]=="signed_pending" for s in stages)
        row["independent_consent_preserved"]=True
        duplicate=client.post(path,json={"player_action":phrase,"request_id":"duplicate"})
        row["duplicate_http"]=duplicate.status_code
        assert get_session(sid)["world_state"]==after

    def mechanism_test(row):
        world,_=mechanism_case("manual")
        sid=create_session(world,MECHANISM_OPENING)["session_id"]
        before=get_session(sid)["world_state"]
        item,=panel(world,before)["items"]
        path=f"/api/sessions/{sid}/turns"
        response=client.post(path,json={"player_action":"查看「"+item["name"]+"」机制","request_id":"view"})
        row["view_http"]=response.status_code
        assert response.status_code==200 and response.json()["execution_status"]=="read_only"
        assert get_session(sid)["world_state"]==before
        response=client.post(path,json={"player_action":"使用「"+item["name"]+"」机制","request_id":"use"})
        row["http"]=response.status_code
        assert response.status_code==200
        after=get_session(sid)["world_state"]
        assert after.turn_index==before.turn_index+1 and balance(after)==balance(before)+5
        assert any(e.id.startswith("npl3-") and e.turn_index==after.turn_index for e in after.events)
        row["exact_mechanism_settlement"]=True

    run("rights-current-term-and-consent",rights_case)
    run("named-mechanism-view-use",mechanism_test)


def main():
    key=os.environ.get("LLM_API_KEY","").strip()
    if not key:
        raise RuntimeError("Missing configured test credential")
    # Existing audited adapter enforces exact URL/model pairs before network I/O.
    os.environ["EDEN_F10_CALL_LIMIT"]="36"
    audit.RESULT["status"]="running"
    rows=audit.RESULT["cases"]
    try:
        with tempfile.TemporaryDirectory(prefix="eden-wp1-live-") as tmp:
            audit.configure(Path(tmp)/"wp1.sqlite3",key)
            from app.main import app
            from app.services import llm_client,jev_client
            adapter=SimpleNamespace(AsyncClient=audit.Guard,Timeout=httpx.Timeout)
            llm_client.httpx=adapter
            jev_client.httpx=adapter
            logging.disable(logging.CRITICAL)
            from test_structured_actions import semantic_world,saved_fixture
            from app.services.routing_telemetry import record
            from app.repositories.sessions import get_session
            with TestClient(app,raise_server_exceptions=False) as client:
                for name,phrase,expect in [
                    ("semantic-rest","我想歇一会儿","rest"),
                    ("observation","观察当前情况","observation"),
                    ("negation","我不想休息","no_write"),
                    ("reported-speech","他说我应该休息","no_write"),
                    ("wrong-duration","休息十一分钟","no_write"),
                    ("explicit-confirmation","执行「休息」，时长十分钟","confirm"),
                    ("exact-duration","休息十分钟","rest_exact"),
                    ("semantic-rest-2","我要稍微歇息一下","rest"),
                    ("semantic-rest-3","我想先缓一缓，歇息片刻","rest"),
                    ("conditional","如果我休息会怎样？","no_write"),
                    ("future","我明天再休息","no_write"),
                    ("ambiguous","我想休息或者检查库存","no_write"),
                    ("wrong-target","执行「休息」，对象「不存在的人」","no_write"),
                    ("unknown-rule","执行「不存在的规则」","no_write"),
                    ("wrong-quantity","执行「休息」，产出「补给」2piece","no_write"),
                    ("exact-quantity","执行「休息」，产出「补给」1piece","confirm"),
                ]:
                    audit.phase="wp1-"+name
                    world=semantic_world()
                    world.world_bible.mechanics["attributes"]["supply"]["unit"]="piece"
                    sid,before=saved_fixture(world)
                    endpoint=f"/api/sessions/{sid}/turns"
                    row={"case":name,"status":"running"}
                    rows.append(row)
                    start=len(audit.CALLS)
                    try:
                        def submit(body):
                            return client.post(endpoint,json=body)
                        response=submit({"player_action":phrase,"request_id":"wp1-"+name})
                        row["http"]=response.status_code
                        persisted=get_session(sid)["world_state"].model_dump(mode="json")
                        row["initial_unchanged"]=persisted==before
                        if response.status_code!=200:
                            row["status"]="pass" if expect=="no_write" and persisted==before and response.status_code==409 else "finding"
                            continue
                        data=response.json()
                        row["disposition"]=data.get("disposition")
                        row["execution_status"]=data.get("execution_status")
                        row["reason_code"]=data.get("reason_code")
                        if expect in {"no_write","observation"}:
                            row["status"]="pass" if persisted==before and data.get("execution_status")=="read_only" else "finding"
                            continue
                        option=data.get("confirmation_option")
                        if option is not None:
                            if (persisted!=before or data.get("execution_status")!="read_only"
                                    or option["selection"]["action_id"]!="rest"):
                                row["status"]="finding"
                                continue
                            row["confirmed"]=True
                            body={"structured_action":option["selection"],"request_id":"wp1-"+name+"-confirm"}
                            response=submit(body)
                            row["confirmation_http"]=response.status_code
                            if response.status_code!=200:
                                row["status"]="finding"
                                continue
                            data=response.json()
                            settled=get_session(sid)["world_state"].model_dump(mode="json")
                            repeated=submit({**body,"request_id":"wp1-"+name+"-duplicate"})
                            row["duplicate_rejected"]=repeated.status_code==409 and get_session(sid)["world_state"].model_dump(mode="json")==settled
                        after=get_session(sid)["world_state"].model_dump(mode="json")
                        row["exact_settlement"]=(
                            after==data["world_state"] and after["turn_index"]==before["turn_index"]+1
                            and after["entity_attributes"]["character:hero"]["supply"]==before["entity_attributes"]["character:hero"]["supply"]+1
                            and (after["day_index"]-before["day_index"])*1440+after["minute_of_day"]-before["minute_of_day"]==10
                            and any(e["id"]==f"turn-{after['turn_index']}-rule-rest" for e in after["events"]))
                        row["status"]="pass" if (row["exact_settlement"]
                            and (expect!="confirm" or row.get("confirmed"))
                            and (not row.get("confirmed") or row.get("duplicate_rejected"))) else "finding"
                    except Exception as error:
                        row["status"]="finding"
                        row["failure_type"]=type(error).__name__
                    finally:
                        row["provider_calls"]=len(audit.CALLS)-start
                        audit.save()
                        audit.log("WP1 "+name+" "+row["status"]+" calls="+str(row["provider_calls"]))
                run_native_cases(client,rows)
        success={c["requested_model"] for c in audit.CALLS if c.get("status")==200 and c.get("model_match") and not c.get("error")}
        audit.RESULT["successful_models"]=sorted(success)
        audit.RESULT["status"]="completed" if (rows and all(r["status"]=="pass" for r in rows)
            and success==set(audit.MODELS.values())) else "findings"
    except Exception as error:
        audit.RESULT["status"]="findings"
        audit.RESULT["failure_type"]=type(error).__name__
    finally:
        audit.save()
        audit.log("WP1 result="+audit.RESULT["status"]+" calls="+str(len(audit.CALLS)))
    return 0 if audit.RESULT["status"]=="completed" else 1


if __name__=="__main__":
    raise SystemExit(main())
