"""One real single-call smoke through Project Eden's public game endpoints."""
import json
import os
import tempfile
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

MODEL = "deepseek/deepseek-v4.1-flash"
BASE = "https://api.commandcode.ai/provider/v1"
MODEL_NAMES = {MODEL, "deepseek-v4.1-flash"}
CALLS = []
RESULTS = {}
ACTIVE = None
LIVE = os.getenv("EDEN_ASSISTANT_SMOKE_LIVE") == "1"
HTTP_POST = httpx.AsyncClient.post


def shape(payload):
    if not isinstance(payload, dict):
        return "invalid-envelope"
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return "no-choice"
    item = choices[0]
    if item.get("finish_reason") == "length":
        return "length"
    msg = item.get("message")
    if not isinstance(msg, dict):
        return "no-message"
    c = msg.get("content")
    if not isinstance(c, str):
        return "non-text"
    if c.lstrip().startswith("```"):
        return "fenced-json"
    try:
        return "json-object" if isinstance(json.loads(c), dict) else "non-object"
    except ValueError:
        return "blank" if not c.strip() else "not-json"


async def post(self, url, *, json, headers):
    assert LIVE and len(CALLS) < 1
    assert ACTIVE == "saved_help"
    assert not any(row["lane"] == ACTIVE for row in CALLS)
    assert url == BASE + "/chat/completions" and json["model"] == MODEL
    assert json["max_tokens"] <= 600
    row = {"lane": ACTIVE, "status": "started"}
    CALLS.append(row)
    t = time.monotonic()
    try:
        response = await HTTP_POST(self, url, json=json, headers=headers)
        row["status"] = response.status_code
        if response.status_code == 200:
            payload = response.json()
            row["output"] = shape(payload)
            if row["output"] == "json-object":
                answer = __import__("json").loads(payload["choices"][0]["message"]["content"])
                intent = answer.get("proposal_intent")
                row["proposal_intent"] = intent if intent in ("observe","confirm_move",None) else "unexpected"
                row["has_option"] = bool(answer.get("option"))
                row["has_destination"] = bool(answer.get("destination_key"))
            name = payload.get("model") if isinstance(payload, dict) else None
            row["reported_model"] = name if isinstance(name, str) and name in MODEL_NAMES else (
                "missing" if not name else "unexpected")
        return response
    except (httpx.HTTPError, TimeoutError) as err:
        row["status"] = type(err).__name__
        raise
    finally:
        row["seconds"] = round(time.monotonic() - t, 2)


def ok(response):
    assert response.status_code == 200
    return response.json()


def ordinary(client):
    assert client.post("/api/worlds/construction", json={
        "task_id": "a" * 32, "prompt": "旧构筑对照"}).status_code == 410
    draft = ok(client.post("/api/worlds/blueprint", json={"prompt": "新世界短测：核对案卷"}))
    opened = client.post("/api/worlds/review/" + draft["draft_id"] + "/confirm", json={
        "confirmed": True, "expected_revision_id": draft["revision"]["revision_id"]})
    sid = ok(opened)["session_id"]
    path = "/api/sessions/" + sid
    opt = next(item for item in ok(client.get(path + "/action-options"))["options"]
               if item["selection"]["action_id"] == "inspect")
    ok(client.post(path + "/turns", json={"structured_action": opt["selection"], "request_id": "smoke-inspect"}))
    after = ok(client.get(path))
    assert after["turn_count"] == 1
    assert after["world_state"]["entity_attributes"]["character:player"]["progress"] == 1
    assert not CALLS
    RESULTS["ordinary"] = {"opened": True, "turns_committed": 1, "assistant_calls": 0, "retired_endpoint": 410}
    return path


def record_attempt(row, attempts):
    if len(attempts) == 1:
        a = attempts[0]
        row["ledger"] = {k:a[k] for k in (
            "charged_usd","input_tokens","output_tokens","outcome","game_outcome")}
        assert a["model"] == MODEL and a["provider"] == "primary"


def saved_help(client, path, recent_attempts):
    row = RESULTS["saved_help"] = {"checkpoints":[]}
    initial_response = client.get(path)
    initial = ok(initial_response)
    rev = initial_response.headers["X-Eden-View-Revision"]
    response = client.post(path + "/assistant",json={
        "text":"我想现在去案牍房，但找不到移动入口。如果当前可以去，就请给出可以确认的移动建议，先不要替我执行。",
        "request_id":"live-help-20261213-01","max_cost_usd":"0.02","expected_view_revision":rev})
    row["assistant_http"] = response.status_code
    record_attempt(row, recent_attempts("saved", path.rsplit("/", 1)[-1]))
    assert ok(client.get(path)) == initial
    row["checkpoints"].append("no_save_change_after_asking")
    if response.status_code != 200:
        return
    data = response.json()
    row["checkpoints"].append("validated_model_answer")
    offer = data.get("offer") or {}
    row["category"] = data["category"]
    row["proposal_status"] = data.get("proposal_status")
    if row["proposal_status"] != "offered" or offer.get("label") != "案牍房":
        row["failure"] = "no_correct_native_move_suggestion"
        return
    req = {"accepted":False,"offer":offer["token"],"expected_view_revision":rev}
    assert client.post(path + "/assistant/execute",json=req).status_code == 409
    assert ok(client.get(path)) == initial
    row["checkpoints"].append("no_move_without_consent")
    output = ok(client.post(path + "/assistant/execute",json={**req,"accepted":True}))
    assert output["status"] == "committed" and output["turn"] == 2
    assert output["location"] == "案牍房" and output["receipt"] == "turn-2-ui-action-2"
    after = ok(client.get(path))
    elapsed = after["world_state"]["minute_of_day"] - initial["world_state"]["minute_of_day"]
    assert elapsed == 45 and after["world_state"]["current_location_id"] == "archive"
    replay = client.post(path + "/assistant/execute",json={**req,"accepted":True})
    assert replay.status_code == 409 and ok(client.get(path)) == after
    row.update(ok=True, minutes=elapsed, turn=after["turn_count"], receipt=output["receipt"], replay_blocked=True)
    row["checkpoints"].append("confirmed_move_and_save_readback")


def main():
    global ACTIVE
    with tempfile.TemporaryDirectory(prefix="eden-assistant-smoke-") as root:
        os.environ.update({
            "EDEN_DATABASE_PATH":str(Path(root) / "smoke.sqlite"),
            "LLM_BASE_URL":BASE,"LLM_MODEL":MODEL,"LLM_TIMEOUT_SECONDS":"30",
            "LLM_CHAT_COMPLETIONS_PATH":"/chat/completions",
            "EDEN_BUDGET_ENABLED":"true","EDEN_SESSION_BUDGET_USD":"0.10",
            "EDEN_PRIMARY_MAX_OUTPUT_TOKENS":"600",
            "EDEN_PRIMARY_INPUT_USD_PER_MILLION":"0.30",
            "EDEN_PRIMARY_CACHED_INPUT_USD_PER_MILLION":"0.006",
            "EDEN_PRIMARY_OUTPUT_USD_PER_MILLION":"1.20",
            "JEV_ENABLED":"false","JEV_API_KEY":"",
        })
        if LIVE and not os.getenv("LLM_API_KEY","").strip():
            print("EDEN_ASSISTANT_SMOKE " + json.dumps({"status":"test_key_missing"}))
            return 2
        from app.database import invalidate_database_generation
        from app.main import app
        from app.services.model_attempts import recent_attempts
        invalidate_database_generation()
        httpx.AsyncClient.post = post
        with TestClient(app) as client:
            path = ordinary(client)
            if LIVE:
                for lane, fn in [
                    ("saved_help",lambda:saved_help(client,path,recent_attempts)),
                ]:
                    ACTIVE = lane
                    try:
                        fn()
                    except Exception as err:
                        RESULTS.setdefault(lane,{})["test_error"] = type(err).__name__
        if LIVE and any(
            not RESULTS.get(lane,{}).get("ok")
            or not any(x["lane"] == lane and x["status"] == 200 and x.get("reported_model") in MODEL_NAMES for x in CALLS)
            for lane in ("saved_help",)
        ):
            return 1
        return 0


if __name__ == "__main__":
    status = 2
    try:
        status = main()
    finally:
        print("EDEN_ASSISTANT_SMOKE " + json.dumps({
            "mode":"live" if LIVE else "offline","exit_status":status,"results":RESULTS,"provider_calls":CALLS,
        },ensure_ascii=True))
    raise SystemExit(status)
