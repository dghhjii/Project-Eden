"""One short synthetic run, no player planner, no transcript or secret in logs."""
import logging
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace

from scripts import f10_story_100 as runner
from scripts.f10_turn_evidence import classify_saved

audit = runner.audit


def _both_terms(text):
    return (any(t in text for t in ("三成","30%","百分之三十"))
            and any(t in text for t in ("三十天","30天","一个月")))


class ProbeGuard(runner.BudgetGuard):
    """Log fixed diagnostic booleans only. Keep the saved dialogue gate separate."""
    async def post(self, url, *, headers=None, json=None, **kwargs):
        response = await super().post(url, headers=headers, json=json, **kwargs)
        if audit.phase.startswith("turn-") and url == audit.BASE + "/chat/completions":
            from app.services.llm_client import parse_json_content
            try:
                context = parse_json_content(json["messages"][-1]["content"])
                history = context.get("recent_accepted_scene_history", [])
                raw = parse_json_content(response.json()["choices"][0]["message"]["content"])
                turn = raw.get("turn", raw)
                print("CONTEXT", audit.phase, "prior_offer",
                      any(_both_terms(row.get("action", "")) for row in history),
                      "raw_dialogue_terms", _both_terms(turn.get("dialogue", "")), flush=True)
            except (KeyError, ValueError, TypeError, AttributeError, IndexError):
                print("CONTEXT", audit.phase, "unavailable", flush=True)
        return response


def probe(client, result):
    sid = runner.initial_save(client, result, require_generated=True)
    path = "/api/sessions/" + sid
    before = audit.get(client, path)
    result["committed"] = 0
    for number, action in enumerate((
        "我找在场同事当面谈首笔订单，提出预付三成，余款三十天结清，问对方是否认可。",
        "我跟刚才的同事讨论这笔订单，询问对方刚才提到的预付款比例和账期，不签约。",
    ), 1):
        audit.phase = f"turn-{number}"
        offset = len(audit.CALLS)
        response = client.post(path + "/turns", json={"player_action": action,
            "request_id": f"short-dialogue-{number}", "director_style":"natural_simulation"})
        payload = response.json() if response.status_code == 200 else {}
        saved = audit.get(client, path)
        evidence = classify_saved(before, saved, response.status_code, payload)
        calls = audit.CALLS[offset:]
        story = any(c.get("task_type") == "story_turn" and c.get("model_match")
                    and c.get("story_shape") == "pass" and c.get("status") == 200 for c in calls)
        jev = any(c.get("requested_model") == audit.MODELS[audit.BASE+"/systemone"]
                  and c.get("model_match") and c.get("status") == 200 for c in calls)
        dialogue = saved["current_turn"].get("dialogue", "")
        recall = _both_terms(dialogue)
        story = story and payload.get("model") == audit.MODELS[audit.BASE+"/chat/completions"]
        print("TURN", number, response.status_code, evidence.kind, "jev", jev,
              "story", story, "both_terms_in_reply", recall,
              "settlement_replacement", saved["current_turn"].get("speaker_role") == "状态结算",
              "same_speaker", before["current_turn"].get("speaker_name") == saved["current_turn"].get("speaker_name"),
              flush=True)
        if evidence.kind != "committed" or not story or not jev or (number == 2 and not recall):
            return False
        result["committed"] += 1
        before = saved
    return result["world_source"] == "fresh_wcs"


def main(exercise=probe, limit=.12, call_limit=16):
    key = os.environ.get("LLM_API_KEY", "").strip()
    if not key:
        return 2
    logging.disable(logging.CRITICAL)
    runner.LIMIT = limit
    result = {}
    audit.log = lambda *_: None
    with tempfile.TemporaryDirectory() as tmp:
        audit.REPORT = Path(tmp)/"technical.json"
        audit.configure(Path(tmp)/"probe.sqlite3", key)
        os.environ.update(EDEN_F10_CALL_LIMIT=str(call_limit), EDEN_SESSION_BUDGET_USD=str(runner.LIMIT))
        from app.main import app
        from app.services import llm_client, jev_client
        adapter = SimpleNamespace(AsyncClient=ProbeGuard, Timeout=audit.httpx.Timeout)
        llm_client.httpx = jev_client.httpx = adapter
        try:
            with audit.TestClient(app, raise_server_exceptions=False) as client:
                return 0 if exercise(client, result) else 1
        except Exception as error:
            print("STOP", audit.phase, type(error).__name__)
            return 1
        finally:
            print("OPENING", result.get("world_source"), result.get("candidate_review_http"),
                  result.get("opening_options"), result.get("candidate_issue_types"),
                  result.get("review_reject_code"), result.get("organization_review_issue"), result.get("required_gaps"), result.get("fresh_wcs_failure"))
            print("CALLS", len(audit.CALLS), "estimate_usd", round(sum(
                runner.rate_cost(c) for c in audit.CALLS), 6))
            print("RESERVE_BLOCKED", bool(audit.RESULT.get("estimate_limit_reached")))
            task = result.get("construction", {})
            print("STAGES", task.get("status"), [(s["number"], s["status"])
                                                 for s in task.get("stages", [])])
            print("FAILURES", [(c.get("stage"), c.get("failure_code"), c.get("error_paths", []))
                               for c in task.get("budget", {}).get("charges", [])
                               if c.get("failure_code")])
            print("STATUS", [(c["phase"], c.get("wcs_stage"), c.get("status"),
                              c.get("shape_validation")) for c in audit.CALLS])


if __name__ == "__main__":
    raise SystemExit(main())
