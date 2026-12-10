"""One natural-language WCS reproduction through the actual product endpoint."""
import json, os, tempfile, uuid, logging
from pathlib import Path
from types import SimpleNamespace
import f10_real_player as audit

PROMPT="我是一个 2026 年的经济学博士，因为意外穿越回了 1992 年的中国，准备利用超前的知识来建立商业帝国。"
report={"prompt":PROMPT,"source_text_empty":True,"status":"running","diagnostics":[]}
audit.RESULT["cases"].append(report)
key=os.environ.get("LLM_API_KEY","").strip()
def diag(name, fn):
    def wrapped(*args,**kwargs):
        try:
            value=fn(*args,**kwargs)
            report["diagnostics"].append({"call":len(audit.CALLS),"boundary":name,"status":"pass"})
            return value
        except Exception as e:
            from pydantic import ValidationError
            row={"call":len(audit.CALLS),"boundary":name,"status":"failed","error_type":type(e).__name__}
            if isinstance(e,ValidationError):
                row["issues"]=[{"loc":[str(x)[:100] for x in i["loc"]],"type":i["type"]} for i in e.errors(include_input=False,include_url=False)[:20]]
            elif isinstance(e,json.JSONDecodeError):
                row["json_position"]=e.pos
            elif str(e) in {"unknown or repeated supplied unit","unit identity or coordinates mismatch","candidate outside supplied unit","candidate differs from literal supplied text","duplicate candidate occurrence","Model response did not contain a JSON object","Model gateway truncated output at token limit","Model gateway returned empty content"}:
                row["reason"]=str(e)
            report["diagnostics"].append(row);audit.save();audit.log("VALIDATION "+json.dumps(row,ensure_ascii=False))
            raise
    return wrapped

try:
    if not key: raise RuntimeError("missing configured secret")
    with tempfile.TemporaryDirectory(prefix="eden-wcs-1992-") as tmp:
        audit.configure(Path(tmp)/"wcs.sqlite3",key)
        os.environ["EDEN_F10_CALL_LIMIT"]="7"
        from app.main import app
        from app.services import llm_client,wcs_tasks,wcs_pipeline
        llm_client.httpx=SimpleNamespace(AsyncClient=audit.Guard,Timeout=audit.httpx.Timeout)
        # Observe the actual validators; do not repair or substitute their result.
        llm_client.parse_completion_response=diag("completion_envelope",llm_client.parse_completion_response)
        wcs_tasks.parse_json_content=diag("json_parse",wcs_tasks.parse_json_content)
        wcs_tasks.bind_extraction=diag("literal_source_binding",wcs_tasks.bind_extraction)
        wcs_pipeline.accept=diag("stage_product_accept",wcs_pipeline.accept)
        wcs_pipeline.candidate=diag("final_candidate",wcs_pipeline.candidate)
        logging.disable(logging.CRITICAL)
        audit.phase="wcs"
        tid=uuid.uuid4().hex
        path="/api/worlds/construction/"+tid
        with audit.TestClient(app,raise_server_exceptions=False) as client:
            response=client.post("/api/worlds/construction",json={"task_id":tid,"prompt":PROMPT,"source_text":"","source_name":""})
            report["start_http"]=response.status_code
            task=client.get(path)
            report["get_http"]=task.status_code
            if task.status_code!=200: raise RuntimeError("construction task unavailable")
            data=task.json()
            report["construction"]={k:data[k] for k in ("status","budget","error","stages")}
            report["status"]=data["status"]
            if data["status"]=="completed":
                review=client.post(path+"/review",json={})
                report["review_http"]=review.status_code
                if review.status_code==200:
                    draft=review.json()
                    world=draft["world"]
                    report["world"]={k:world.get(k) for k in ("title","premise","setting","protagonist_name","protagonist_role","opening_narration","opening_line")}
                    report["world_bible"]=world["world_bible"]
                else: report["status"]="review_failed"
            report["sessions_created"]=len(client.get("/api/sessions").json().get("sessions",[]))
            audit.log("WCS_RESULT "+json.dumps({"status":report["status"],"error":data["error"],"stages":[{"number":x["number"],"status":x["status"]} for x in data["stages"]],"budget":data["budget"],"review_http":report.get("review_http")},ensure_ascii=False))
except Exception as e:
    report["status"]="diagnostic_error"
    report["error_type"]=type(e).__name__
    audit.log("DIAGNOSTIC_ERROR "+type(e).__name__)
finally:
    audit.RESULT["status"]=report["status"];audit.save()
raise SystemExit(0 if report["status"]=="completed" and report.get("review_http")==200 else 1)
