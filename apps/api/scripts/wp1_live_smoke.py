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


def main():
    key=os.environ.get("LLM_API_KEY","").strip()
    if not key:
        raise RuntimeError("Missing configured test credential")
    # Existing audited adapter enforces exact URL/model pairs before network I/O.
    os.environ["EDEN_F10_CALL_LIMIT"]="12"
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
                ]:
                    audit.phase="wp1-"+name
                    sid,before=saved_fixture(semantic_world())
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
