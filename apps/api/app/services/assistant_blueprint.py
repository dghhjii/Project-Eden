"""Local, reviewed world starter. No provider or seven-stage task is needed."""
from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, field_validator, model_validator

from app.schemas import WorldCompileRequest, WorldDefinition

VERSION = 1
DAY = Annotated[StrictInt, Field(ge=0, le=6)]
Caption = Annotated[StrictStr, Field(min_length=1, max_length=80)]


class Blueprint(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: Caption = "未完的账册"
    identity: Caption = "档案经办人"
    protagonist: Caption = "主角"
    guide: Caption = "当值记录员"
    location: Caption = "议事厅"
    archive: Caption = "案牍房"
    organization: Caption = "议事处"
    meeting_required: StrictBool = False
    weekdays: list[DAY] = Field(default_factory=list, max_length=7)

    @field_validator("weekdays")
    @classmethod
    def unique_days(cls, values):
        if len(set(values)) != len(values):
            raise ValueError("重复的排班日")
        return values


class BlueprintPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: Caption | None = None
    identity: Caption | None = None
    protagonist: Caption | None = None
    guide: Caption | None = None
    location: Caption | None = None
    archive: Caption | None = None
    organization: Caption | None = None
    meeting_required: StrictBool | None = None
    weekdays: list[DAY] | None = Field(default=None, max_length=7)


class Start(Blueprint, WorldCompileRequest):
    """Non-provider start; only explicit form fields may change native configuration."""
    draft_id: str | None = Field(default=None,pattern=r"^[a-f0-9]{32}$")
    expected_revision_id: str | None = Field(default=None,pattern=r"^[a-f0-9]{32}$")

    @model_validator(mode="after")
    def paired(self):
        if (self.draft_id is None)!=(self.expected_revision_id is None):
            raise ValueError("需要明确指定要修改的草稿与版本")
        return self


def world(blueprint: Blueprint, request: WorldCompileRequest, world_id: str, *, propose=False, propose_governance=False) -> WorldDefinition:
    if blueprint.protagonist == blueprint.guide or blueprint.location == blueprint.archive:
        raise ValueError("开局人物或地点名称不能重名。")
    from app.services.wcs_design_compiler import compile_design
    organizations = []
    if blueprint.meeting_required:
        organizations.append({
            "faction_id": "office",
            "offices": {"chair":{"title":"主持人","actions":["internal_reform"],"rank":75},
                        "clerk":{"title":"记录员","actions":["other"],"rank":50}},
            "members":{"player":"chair","guide":"clerk"},
        })
    if propose_governance:
        if not organizations:
            organizations.append({
                "faction_id": "office",
                "offices": {"chair":{"title":"负责人","actions":["internal_reform"],"rank":75},
                            "member":{"title":"成员","actions":["other"],"rank":20}},
                "members":{"guide":"chair","player":"member"},
            })
        organizations[0]["governance"] = {"mode":"vote","autonomous":False,
                                           "default_weight":1,"offices":["chair"]}
    design = {
        "attributes": {
            "energy":{"label":"精力","kind":"integer","default":8,"minimum":0,"maximum":10},
            "progress":{"label":"档案进度","kind":"integer","default":0,"minimum":0,"maximum":100},
        },
        "actions": {
            "inspect":{"label":"核对账册","minutes":5,"requirements":{"energy":1},"max_before":{"progress":99},
                       "costs":{"energy":1},"gains":{"progress":1}},
            "organize":{"label":"整理案卷","minutes":5,"requirements":{"energy":1},"max_before":{"progress":98},
                        "costs":{"energy":1},"gains":{"progress":2}},
            "rest":{"label":"短暂休整","minutes":5,"max_before":{"energy":9},"gains":{"energy":1}},
        },
        "organizations":organizations,
    }
    from app.services.blueprint_equity import configure
    note = configure(design, request.prompt, blueprint) if propose else ""
    investment = bool(design.get("rights"))
    mechanics, entities, accounts = compile_design(design)
    if investment:
        from app.services.oae_organization import CONFIG
        mechanics[CONFIG]["organizations"]["office"]["owner_briefings"] = True
        note += "直接持股后可向在场公司代表核对认购账户余额和当日工作汇总。"
    membership = ["office"] if organizations else []
    premise = request.prompt.strip() or "先核对手上的两份档案，再决定接下来怎么做。"
    return WorldDefinition(
        id=world_id,initial_accounts=accounts,title=blueprint.title,tagline="本地审核蓝图",premise=premise,
        setting=premise,protagonist_name=blueprint.protagonist,protagonist_role=blueprint.identity,
        opening_narration=note or ("待审核的成员制组织：成员各有一票，负责人职位交接需通过表决；尚未提出议案、投票或产生任命。"
                                if propose_governance else f"{blueprint.protagonist}来到{blueprint.location}。桌上有两份等待核对的档案。"),
        opening_line=("先核对尽调资料，认购和到账以实际回执为准。" if investment else
                      "先核对成员资格和章程，再决定是否依法提出议案。" if propose_governance else
                      "我们先核对这两份记录，再决定接下来怎么办。"),
        opening_location_id="hall",opening_speaker_id="guide",opening_present_ids=["player","guide"],
        choices=[{"id":"ask","label":"询问两份记录的来历"}],
        world_bible={
            **({"genre":"现代企业"} if investment else {}),
            "central_premise":premise,
            "locations": [
                {"id":"region","name":"辖区","description":"玩家目前所在的辖区。","location_level":"region"},
                {"id":"hall","name":blueprint.location,"description":"最初处理档案和商谈的地点。",
                 "location_level":"building","parent_location_id":"region","connections":["archive"]},
                {"id":"archive","name":blueprint.archive,"description":"存放和查阅案卷。","location_level":"building",
                 "parent_location_id":"region","connections":["hall"]},
            ],
            "characters":[
                {"id":"player","name":blueprint.protagonist,"role":blueprint.identity,"faction_ids":[] if investment else membership},
                {"id":"guide","name":blueprint.guide,"role":"创始人兼公司代表" if investment else "负责人" if propose_governance and not blueprint.meeting_required else "记录员","faction_ids":membership,
                 "daily_schedule":[{"id":"opening-watch","start_minute":480,"end_minute":720,"location_id":"hall",
                                    "activity":"核对尽调材料" if investment else "值班核对档案","weekdays":blueprint.weekdays}]},
            ],
            "factions":[{"id":"office","name":blueprint.organization,"goal":"核对真实记录后再议。"}] if organizations else [],
            "mechanics":mechanics, "entities":entities,
        },
    )


def readiness(world: WorldDefinition, blueprint: Blueprint, state=None, *, prompt=None) -> dict:
    from app.services.oae_management import can_convene_opening_meeting
    from app.services.state_engine import create_initial_world_state
    from app.services.state_transition import resolve_npc_presence
    from app.services.wcs_pipeline import opening_rule_preview
    state = state if state is not None else create_initial_world_state(world)
    original = opening_rule_preview(world, state=state)
    gaps = []
    if original["count"] < 2:
        gaps.append({"code":"ordinary_options", "detail":"开局少于两项可执行的普通行动。"})
    checks = []
    if blueprint.meeting_required:
        # An 08:00 story placement is not a shift. At 08:01/08:05 use
        # the same native presence/meeting predicate as the live game.
        for offset in (0, 1, 5):
            minute = state.minute_of_day + offset
            projected = state.model_copy(update={
                "minute_of_day":minute,
                "npc_presence":resolve_npc_presence(world,state.day_index,minute,state.npc_travel,life_state=state),
            })
            checks.append({"minute":minute,"available":can_convene_opening_meeting(world,projected)})
        if not all(row["available"] for row in checks):
            gaps.append({"code":"meeting_shift", "detail":"必需会议未通过开场后排班或权限校验。"})
    from app.services.blueprint_requirements import opening_checks
    requirements = opening_checks(world, state, world.premise if prompt is None else prompt)
    gaps.extend({"code": row["capability"], "detail": row["detail"]}
                for row in requirements if row["status"] != "candidate_present")
    return {"status":"ready" if not gaps else "needs_edit","opening_rule_preview":original,
            "meeting_checks":checks,"gaps":gaps,
            "gameplay_requirements": requirements,
            "capability_coverage": requirements}


def candidates(world, request, blueprint, previous=None, *, editable=True):
    from app.services.compilation_source import build_compilation_source_input
    from app.services.source_evidence import classify_world_provenance
    from app.services.world_review import build_world_review_candidates
    source=build_compilation_source_input(request.source_text)
    bindings=classify_world_provenance(world,source)
    proposal = investment_candidate(blueprint, request, world)
    if not proposal:
        proposal = governance_candidate(blueprint, request, world)
    from app.services.blueprint_team import propose as propose_team
    base = proposal.get("equity_candidate") or proposal.get("governance_candidate")
    base_world = WorldDefinition.model_validate(base) if base else world
    # An optional proposal may fail native validation without making the
    # underlying ordinary draft unavailable. The original requirements still
    # block its confirmation, with no fabricated ready state.
    from app.services.state_engine import create_initial_world_state
    try:
        team = propose_team(base_world, blueprint, request.prompt)
        if team is not None:
            create_initial_world_state(team)
    except (ValueError, TypeError, KeyError):
        proposal["team_hint"] = "团队组合尚未通过本地配置校验；请修订成员、岗位、资源和市场条件。"
    else:
        if team is not None:
            proposal["team_candidate"] = team.model_dump(mode="json", exclude_none=True)
            from app.services.ame_market import configurations as markets
            proposal["team_has_market"] = bool(markets(team))
    return {
        **proposal,
        "provenance_bindings":[asdict(item) for item in bindings],
        "review_candidates":asdict(build_world_review_candidates(source,world)),
        "blueprint":{"version":VERSION,"fields":blueprint.model_dump(mode="json"),
                     "previous":previous,"editable":editable},
        "wcs_readiness":readiness(world,blueprint,prompt=request.prompt),
    }

def investment_candidate(blueprint, request, draft):
    # Keep the reviewed draft clean until the player explicitly applies this edit.
    from app.services.blueprint_equity import matches
    if not matches(request.prompt):
        return {}
    defaults = Blueprint()
    labels = dict(title="第一笔投资", identity="股权投资人", guide="创始人", location="公司会议室",
                  archive="尽调资料室", organization="目标企业")
    updates = {k:v for k,v in labels.items() if getattr(blueprint,k)==getattr(defaults,k)
               and v not in (blueprint.protagonist, blueprint.archive, blueprint.location)}
    proposed = world(blueprint.model_copy(update=updates), request, draft.id, propose=True)
    if proposed.initial_accounts:
        return {"equity_candidate": proposed.model_dump(mode="json", exclude_none=True)}
    if proposed.opening_narration != draft.opening_narration:
        return {"equity_hint": proposed.opening_narration}
    return {}


def governance_candidate(blueprint, request, draft):
    """An optional explicit, editable membership-vote design, never a grant.

    No shares, fabricated votes, predetermined winner or paid model call.
    It must be loaded as a new reviewed revision and confirmed normally.
    """
    from app.services.blueprint_equity import matches
    from app.services.blueprint_requirements import requested
    if matches(request.prompt) or not any(
            spec.capability == "governance_election" for spec in requested(request.prompt)):
        return {}
    defaults = Blueprint()
    labels = {"title":"组织议事", "identity":"参与成员",
              "guide":"现任负责人", "organization":"议事组织"}
    updates = {key: value for key, value in labels.items()
               if getattr(blueprint,key) == getattr(defaults,key)
               and value != blueprint.protagonist}
    proposed = world(blueprint.model_copy(update=updates), request, draft.id,
                     propose_governance=True)
    return {"governance_candidate": proposed.model_dump(mode="json", exclude_none=True)}
