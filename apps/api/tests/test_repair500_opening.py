"""R1 first vertical slice: reviewed opening capabilities, no provider."""
import copy
import pytest

from app.schemas import WorldDefinition, WorldState
from app.services.blueprint_requirements import opening_checks, requested
from app.services.oae_organization import policies
from app.services.oae2_governance import records
from app.services.urs_rights import configurations, direct_fraction, EntityRef
from app.services.ui_actions import catalogue
from scripts.repair500_goal_evidence import load_cases
from test_local_npc_behavior import offline
from test_eden_assistant import preview, confirm
from test_blueprint_equity_dialogue import apply_proposal
from test_oae2_opportunity import case as work_case


def test_B01_original_investor_opening_is_reviewable_and_has_no_transfer(offline):
    prompt = load_cases()["B01"]["input"]
    draft = preview(offline, prompt=prompt)
    assert not draft["world"].get("initial_accounts")
    candidate = draft["candidates"]["equity_candidate"]
    assert "尚无认购方案" in candidate["opening_narration"]
    assert confirm(offline, draft).status_code == 409
    assert not offline.get("/api/sessions").json()["sessions"]
    reviewed = apply_proposal(offline, prompt=prompt)
    response = confirm(offline, reviewed)
    assert response.status_code == 200, response.text
    saved = offline.get("/api/sessions/" + response.json()["session_id"]).json()
    world = WorldDefinition.model_validate(saved["world"])
    state = WorldState.model_validate(saved["world_state"])
    attrs = state.entity_attributes
    assert attrs["character:player"]["money"] == 300_000_000
    assert attrs["faction:office"]["money"] == 0
    assert direct_fraction(world, state, EntityRef(kind="character",id="player"),
                           EntityRef(kind="faction",id="office"), "ownership") == 0
    assert all("player" not in p.assignments for p in policies(world).values())
    assert configurations(world)
    from app.services.urs_transactions import _read
    assert not any(_read(world, state)[2].values())
    assert state.turn_index == 0
    assert all(e.turn_index == 0 and e.source_action_id is None for e in state.events)


@pytest.mark.parametrize("prompt", [
    "我要和社员推选新社长。",
    "我想与门人选举新的负责人。",
    "我希望与官员一起改选主持议事的人。",
    "我准备和团队成员推选新负责人。",
])
def test_B03_nonshare_election_candidate_uses_visible_native_governance(offline, prompt):
    draft = preview(offline, prompt=prompt)
    assert draft["candidates"]["wcs_readiness"]["status"] == "needs_edit"
    assert confirm(offline, draft).status_code == 409
    assert not offline.get("/api/sessions").json()["sessions"]
    candidate = draft["candidates"]["governance_candidate"]
    assert not candidate.get("initial_accounts")
    assert not configurations(WorldDefinition.model_validate(candidate))
    response = offline.post("/api/worlds/review/" + draft["draft_id"] + "/edit", json={
        "expected_revision_id": draft["revision"]["revision_id"], "world": candidate})
    assert response.status_code == 200, response.text
    revised = response.json()
    assert confirm(offline, draft).status_code == 409
    assert revised["candidates"]["wcs_readiness"]["status"] == "ready", revised["candidates"]["wcs_readiness"]
    response = confirm(offline, revised)
    assert response.status_code == 200, response.text
    path = "/api/sessions/" + response.json()["session_id"]
    saved = offline.get(path).json()
    world = WorldDefinition.model_validate(saved["world"])
    state = WorldState.model_validate(saved["world_state"])
    assert not configurations(world)
    assert not records(state)
    menu = catalogue(world, state, institutions=True)
    command = next(a["command"] for a in menu["actions"]
                   if a["command"].startswith("组织治理 交接 "))
    r = offline.post(path + "/turns", json={"player_action": command,
                                           "request_id": "repair500-election"})
    assert r.status_code == 200, r.text
    after = WorldState.model_validate(offline.get(path).json()["world_state"])
    motions = records(after)
    assert len(motions) == 1 and motions[0].kind == "motion"
    assert motions[0].actor == "player"
    assert motions[0].motion.electorate == {"guide": 1, "player": 1}


def test_B02_original_requirements_survive_manual_premise_edit(offline):
    draft = preview(offline, prompt=load_cases()["B02"]["input"])
    readiness = draft["candidates"]["wcs_readiness"]
    assert {row["capability"] for row in readiness["gameplay_requirements"]} == {
        "autonomous_work", "organization_competition", "market_exchange"}
    assert readiness["status"] == "needs_edit"
    replacement = copy.deepcopy(draft["world"])
    replacement["premise"] = "只核对档案"
    replacement["world_bible"]["central_premise"] = "只核对档案"
    response = offline.post("/api/worlds/review/" + draft["draft_id"] + "/edit", json={
        "expected_revision_id": draft["revision"]["revision_id"], "world": replacement})
    assert response.status_code == 200, response.text
    revised = response.json()
    assert revised["candidates"]["wcs_readiness"]["status"] == "needs_edit"
    assert confirm(offline, draft).status_code == 409
    assert confirm(offline, revised).status_code == 409
    assert not offline.get("/api/sessions").json()["sessions"]


@pytest.mark.parametrize("prompt", [
    "我不需要竞争对手，只想讲故事。",
    "如果将来需要改选，再考虑。",
    "我暂时不要自治团队。",
    "我想核对档案，顺便和同伴聊天。",
])
def test_optional_or_negated_requests_do_not_invent_required_setup(offline, prompt):
    assert not requested(prompt)
    draft = preview(offline, prompt=prompt)
    assert draft["candidates"]["wcs_readiness"]["status"] == "ready"
    assert not draft["candidates"].get("governance_candidate")
    assert confirm(offline, draft).status_code == 200


@pytest.mark.parametrize("genre", ["现代企业", "古代朝堂", "修仙宗门", "学校社团"])
def test_existing_work_policy_probe_is_pure_and_not_an_execution_receipt(genre):
    world, state = work_case(genre)
    old_world, old_state = world.model_dump_json(), state.model_dump_json()
    result = opening_checks(world, state, "我希望组织成员自主工作。")
    assert len(result) == 1 and result[0]["capability"] == "autonomous_work"
    assert result[0]["status"] == "candidate_present", result
    assert result[0]["execution_verified"] is False
    assert world.model_dump_json() == old_world and state.model_dump_json() == old_state


def test_B04_removing_representative_binding_invalidates_old_review(offline):
    # No fixed terms are required to negotiate. Removing the sole authorized
    # representative from the pool is a valid detached definition, but it
    # must not still be advertised as a usable investment opening.
    draft = apply_proposal(offline, prompt=load_cases()["B01"]["input"])
    replacement = copy.deepcopy(draft["world"])
    from app.services.urs_rights import CONFIG
    pool = next(e for e in replacement["world_bible"]["entities"]
                if CONFIG in e["components"])
    pool["components"][CONFIG]["data"]["representatives"] = {}
    response = offline.post("/api/worlds/review/" + draft["draft_id"] + "/edit", json={
        "expected_revision_id": draft["revision"]["revision_id"], "world": replacement})
    assert response.status_code == 200, response.text
    revised = response.json()
    assert revised["revision"]["revision_id"] != draft["revision"]["revision_id"]
    assert revised["candidates"]["wcs_readiness"]["status"] == "needs_edit"
    assert "equity_negotiation" in {gap["code"] for gap in revised["candidates"]["wcs_readiness"]["gaps"]}
    assert confirm(offline, draft).status_code == 409
    assert confirm(offline, revised).status_code == 409
    assert not offline.get("/api/sessions").json()["sessions"]
