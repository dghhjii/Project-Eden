"""Required WCS gameplay is tested at the final saved HTTP boundary."""
import json

from scripts.f10_turn_evidence import has_player_rule_receipt
from test_wcs_tasks import fake, start, wcs


def review(client):
    task = start(client)
    assert task["status"] == "completed"
    r = client.post(f"/api/worlds/construction/{task['task_id']}/review", json={})
    assert r.status_code == 200, r.text
    return task, r.json()


def confirm(client, draft, **more):
    return client.post(f"/api/worlds/review/{draft['draft_id']}/confirm", json={
        "expected_revision_id":draft["revision"]["revision_id"], "confirmed":True, **more})


def edit(client, draft, world):
    response = client.post(f"/api/worlds/review/{draft['draft_id']}/edit", json={
        "expected_revision_id": draft["revision"]["revision_id"], "world":world})
    assert response.status_code == 200, response.text
    return response.json()


def test_missing_required_market_requires_explicit_degraded_confirm_for_current_revision(fake):
    client, calls, options = fake
    options["requirements"] = [
        {"description":"有可运行粮食市场","capability":"market","required":True},
        {"description":"可能出现借贷","capability":"finance","required":False},
    ]
    task, draft = review(client)
    url = f"/api/worlds/construction/{task['task_id']}"
    rejected = confirm(client, draft)
    assert rejected.status_code == 409
    missing = rejected.json()["detail"]
    assert missing["code"] == "required_gameplay_missing"
    assert missing["gaps"] == [{"description":"有可运行粮食市场","capability":"market","action_id":None,
                                "status":"missing"}]
    assert confirm(client, draft, accept_missing_required="true").status_code == 422
    assert client.get("/api/sessions").json()["sessions"] == []
    assert client.get(url).json()["status"] == "completed"
    assert client.post(url+"/review", json={}).json()["revision"] == draft["revision"]

    # A permission flag never overrides stale-revision fencing.
    revised = edit(client, draft, draft["world"])
    assert confirm(client, draft, accept_missing_required=True).status_code == 409
    assert client.get("/api/sessions").json()["sessions"] == []
    assert confirm(client, revised).status_code == 409
    outcome = confirm(client, revised, accept_missing_required=True)
    assert outcome.status_code == 200, outcome.text
    saved = outcome.json()
    assert saved["accepted_missing_required"] == missing["gaps"]
    assert not saved["world"]["world_bible"]["entities"]
    assert client.get(url).json()["status"] == "confirmed"
    assert confirm(client, revised, accept_missing_required=True).status_code == 409
    assert len(calls) == 7 and len(client.get("/api/sessions").json()["sessions"]) == 1


def _supply_ordinary_candidate(options, monkeypatch):
    options["requirements"] = [
        {"description":"入门需要可以打坐","capability":None,"action_id":"meditate","required":True},
    ]
    old_port = wcs.OpenAICompatibleClient
    class Port(old_port):
        async def complete(self, messages, *, max_tokens):
            ans = await super().complete(messages, max_tokens=max_tokens)
            raw = json.loads(ans.content)
            if "factions" in raw:
                raw.update(mechanics={}, design={
                    "attributes":{"skill":{"label":"修为","kind":"integer","default":0,"minimum":0,"maximum":10}},
                    "actions":{"meditate":{"label":"打坐","minutes":10,"gains":{"skill":1}}}})
                ans.content = json.dumps(raw)
            return ans
    monkeypatch.setattr(wcs, "OpenAICompatibleClient", Port)


def test_pending_candidate_needs_application_then_required_rule_runs_at_the_opening(fake, monkeypatch):
    client, calls, options = fake
    _supply_ordinary_candidate(options, monkeypatch)
    _task, draft = review(client)
    proposals = draft["candidates"]["wcs_proposals"]
    assert proposals["gameplay_requirements"][0]["status"] == "candidate_present"
    # The detached candidate cannot satisfy the actual confirmation.
    missing = confirm(client, draft)
    assert missing.status_code == 409
    assert missing.json()["detail"]["gaps"][0]["action_id"] == "meditate"
    world = draft["world"]
    world["world_bible"]["mechanics"].update(proposals["mechanics"])
    revised = edit(client, draft, world)
    created = confirm(client, revised)
    assert created.status_code == 200, created.text
    saved = created.json()
    assert "accepted_missing_required" not in saved
    url = f"/api/sessions/{saved['session_id']}"
    option = next(o for o in client.get(url+"/action-options").json()["options"]
                  if o["selection"]["action_id"] == "meditate")
    turn = client.post(url+"/turns",json={"structured_action":option["selection"],"request_id":"required-meditate"})
    assert turn.status_code == 200 and turn.json()["execution_status"] == "accepted"
    assert has_player_rule_receipt(client.get(url).json(), "meditate")
    assert len(calls) == 7


def test_present_required_ordinary_rules_with_empty_real_opening_do_not_silently_confirm(fake, monkeypatch):
    client, calls, options = fake
    _supply_ordinary_candidate(options, monkeypatch)
    _task, draft = review(client)
    world = draft["world"]
    world["world_bible"]["mechanics"].update(draft["candidates"]["wcs_proposals"]["mechanics"])
    world["world_bible"]["mechanics"]["actions"]["meditate"]["conditions"] = [
        {"attribute":"skill","op":"gte","value":3},
    ]
    revised = edit(client, draft, world)
    assert revised["candidates"]["wcs_readiness"]["gameplay_requirements"][0]["status"] == "candidate_present"
    rejected = confirm(client, revised)
    assert rejected.status_code == 409
    assert rejected.json()["detail"]["gaps"][0]["status"] == "no_initial_action"
    assert client.get("/api/sessions").json()["sessions"] == []
    assert len(calls) == 7


def test_optional_only_world_does_not_require_an_ordinary_action(fake):
    client, _, options = fake
    options["requirements"] = [{"description":"也许有市场","capability":"market","required":False}]
    _task, draft = review(client)
    result = confirm(client, draft)
    assert result.status_code == 200 and "accepted_missing_required" not in result.json()
