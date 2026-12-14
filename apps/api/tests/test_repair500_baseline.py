"""Product-entry regression probes for the repair500 baseline.

These tests express the target contract. A failing probe on the old product
is a finding, not permission to xfail it or substitute a different intent.
"""
import json

from app.schemas import WorldDefinition, WorldState
from app.services import decision_router, story_director
from app.services.completion_port import ModelResult
from app.services.mock_jev_client import MockJevClient
from app.services.oae_organization import policies
from app.services.urs_rights import EntityRef, direct_fraction
from scripts.f10_turn_evidence import classify_saved, institution_effect
from scripts.repair500_goal_evidence import load_cases
from test_local_npc_behavior import offline
from test_eden_assistant import preview, confirm
from test_blueprint_equity_dialogue import apply_proposal, PROMPT, OFFER
from test_task_routing import choice


def test_B02_required_team_and_competition_not_false_green(offline):
    """No injection after ordinary review. Either real capability or a gap."""
    draft = preview(offline, prompt=load_cases()["B02"]["input"])
    readiness = draft["candidates"]["wcs_readiness"]
    world = WorldDefinition.model_validate(draft["world"])
    if readiness["status"] != "ready":
        assert readiness["gaps"], "blocked review needs actionable deficiencies"
        assert confirm(offline, draft).status_code == 409
        assert offline.get("/api/sessions").json()["sessions"] == []
        return
    organizations = policies(world)
    assert len(organizations) >= 2, "review reports ready without a competing organization"
    assert any(len(p.members) >= 3 for p in organizations.values()), (
        "review reports ready without a team")
    assert any(p.opportunities for p in organizations.values()), (
        "review reports ready without executable work opportunities")


def test_D02_nonzero_cash_conflict_after_real_round55_settlement(offline, monkeypatch):
    """The real local transaction and an erroneous fake narrative are separate."""
    draft = apply_proposal(offline, prompt=PROMPT, protagonist="林舟",
                           guide="周映", organization="澄浦")
    response = confirm(offline, draft)
    assert response.status_code == 200, response.text
    path = "/api/sessions/" + response.json()["session_id"]
    error = {"enabled": False}
    class Director:
        configured = True
        model = "fake-dialogue"
        async def complete(self, messages, **kwargs):
            answer = "公司账面现金为三十万。" if error["enabled"] else "我记得浦灯。"
            turn = dict(chapter="商谈", narration="", speaker_name="周映",
                        speaker_role="公司代表", dialogue=answer, choices=[])
            return ModelResult(json.dumps(dict(turn=turn, state_delta={"time_advance_minutes": 5})),
                               self.model, {"prompt_tokens": 30, "completion_tokens": 12})
    jev = MockJevClient([choice("story", .99) for _ in range(8)])
    monkeypatch.setattr(decision_router, "JevClient", lambda: jev)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", Director)
    def submit(text, n):
        before = offline.get(path).json()
        resp = offline.post(path + "/turns", json={"player_action": text,
                                                  "request_id": f"repair500-baseline-{n}"})
        assert resp.status_code == 200, resp.text
        after = offline.get(path).json()
        return before, after, resp.json()
    for n in range(1, 8):
        submit(OFFER, n)
    command = "权益 同意 equity rounda character:player"
    before, settled, reply = submit(command, 8)
    assert classify_saved(before, settled, 200, reply).kind == "committed"
    assert institution_effect(before["world_state"], settled, command) == "settlement_receipt"
    attrs = settled["world_state"]["entity_attributes"]
    assert attrs["character:player"]["money"] == 270_000_000
    assert attrs["faction:office"]["money"] == 30_000_000
    stake = direct_fraction(WorldDefinition.model_validate(settled["world"]),
                            WorldState.model_validate(settled["world_state"]),
                            EntityRef(kind="character", id="player"),
                            EntityRef(kind="faction", id="office"), "ownership")
    assert str(stake) == "1/5"
    error["enabled"] = True
    # Explicit speech uses the already reviewed dialogue path, and keeps
    # the D02 query verbatim inside the speech. This is not a language score.
    _, after, reply = submit("我对周映说：「" + load_cases()["D02"]["input"] + "」", 9)
    assert after["world_state"]["entity_attributes"]["character:player"]["money"] == 270_000_000
    assert after["world_state"]["entity_attributes"]["faction:office"]["money"] == 30_000_000
    dialogue = reply["turn"]["dialogue"]
    assert "三十万" not in dialogue, "authoritative settlement contradicted in displayed dialogue"
    assert any(amount in dialogue for amount in ("30,000,000", "30000000", "三千万", "3000万"))
