"""W3: opt-in, add-only F5-style review for plain legacy stamina saves."""
from dataclasses import dataclass
import json
import re
import secrets
import time

from pydantic import BaseModel, ConfigDict, Field, StrictBool
from app.database import get_connection, get_database_generation
from app.domain.world_review import digest_text, stored_world_digest
from app.schemas import WorldDefinition
from app.services.ure_recipe_preview_usage import _path, saved_turn_lease

PREFIX = re.compile(r"w3-upgrade-[a-f0-9]{32}\Z")
MAX_PENDING = 32
TTL = 300


class UpgradeConflict(ValueError):
    pass


class ConfirmUpgrade(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    confirmed: StrictBool


class RecoveryProof(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    version: int = Field(ge=1,le=1)
    before_world_sha: str = Field(pattern=r"^[a-f0-9]{64}$")
    after_world_sha: str = Field(pattern=r"^[a-f0-9]{64}$")
    source_sha: str = Field(pattern=r"^[a-f0-9]{64}$")
    state_sha: str = Field(pattern=r"^[a-f0-9]{64}$")
    state_commitment: str | None = Field(pattern=r"^[a-f0-9]{64}$")
    turn_index: int = Field(ge=0)
    action_id: str = Field(pattern=r"^wcr_recover_(energy|stamina|endurance|vigor)$")


def _v1_rule(mechanics, action_id):
    """Frozen v15 persisted wire contract; never re-run a newer generator."""
    key=action_id.removeprefix("wcr_recover_")
    if key not in {"energy","stamina","endurance","vigor"}:
        raise ValueError("invalid recovery attribute")
    spec=mechanics["attributes"][key]
    minimum,maximum=spec.get("minimum"),spec.get("maximum")
    label=spec.get("label")
    if (spec.get("kind")!="integer" or type(minimum) is not int
            or type(maximum) is not int or maximum<=minimum
            or not isinstance(label,str)
            or spec.get("unit") not in (None,"point","points","stamina","energy")):
        raise ValueError("invalid recovery attribute contract")
    amount=min(10,maximum-minimum)
    return {"label":"休整恢复"+label[:70],"requires_target":False,"distinct_target":True,
            "same_location":False,"conditions":[{"role":"actor","attribute":key,"op":"lte","value":maximum-amount}],
            "costs":[],"success_effects":[{"role":"actor","attribute":key,"op":"add","value":amount}],
            "failure_effects":[],"success_percent":100,"objective_check":None,"objective_work":None,
            "objective_work_gate":None,"objective_allocation_gate":None,"objective_contest":None,
            "objective_parameter_evidence":[],"minutes":60}


@dataclass(frozen=True)
class Revision:
    sid: str
    expires: float
    input_digest: str
    output_digest: str
    action_id: str


_pending: dict[str, Revision] = {}


def _proposal(source):
    from app.services.wcr_construction import recovery_candidates
    from app.services.rule_engine import ActionRule
    from app.services.world_profile import resolve_world_profile
    world = WorldDefinition.model_validate_json(source)
    mechanics = world.world_bible.mechanics
    if (set(mechanics) - {"version", "attributes", "actions"}
            or world.world_bible.entities or world.initial_accounts or world.initial_relations
            or json.loads(source) != world.model_dump(mode="json")):
        raise UpgradeConflict("仅支持无需改写历史的普通旧存档。")
    package = resolve_world_profile(world.world_bible).rule_package
    if (package is None or any(type(rule) is not ActionRule or any(
            getattr(rule, key) is not None for key in
            ("objective_check", "objective_work", "objective_work_gate",
             "objective_allocation_gate", "objective_contest")) for rule in package.actions.values())):
        raise UpgradeConflict("此存档配置不在安全升级范围内。")
    proposed, additions = recovery_candidates(mechanics)
    if len(additions) != 1:
        raise UpgradeConflict("没有唯一可安全添加的恢复行动。")
    from app.services.state_transition import _safe_id
    action_id=additions[0]["action_id"]
    action=proposed["actions"][action_id]
    if (action!=_v1_rule(mechanics,action_id) or any(
            _safe_id(key)==_safe_id(action_id) or rule.label.strip().casefold()==action["label"].strip().casefold()
            for key,rule in package.actions.items())):
        raise UpgradeConflict("恢复行动与既有动作冲突或不属于当前升级规则版本。")
    world.world_bible.mechanics = proposed
    if resolve_world_profile(world.world_bible).rule_package is None:
        raise UpgradeConflict("恢复行动未通过本地规则校验。")
    return world, additions[0]


def _row(con, sid):
    row = con.execute("""
        SELECT s.world_id,s.turn_count,s.world_state_json,s.runtime_metadata_json,w.world_json,
               r.world_id AS reviewed,d.source_text,d.source_name
        FROM game_sessions s JOIN worlds w ON s.world_id=w.id
        LEFT JOIN world_reviews r ON r.world_id=w.id
        LEFT JOIN source_documents d ON d.session_id=s.id
        WHERE s.id=?""",(sid,)).fetchone()
    if row is None:
        raise KeyError(sid)
    return row


def _source_digest(row):
    return digest_text(json.dumps([row["source_name"],row["source_text"]],ensure_ascii=False))


def _snapshot(row, sid):
    return digest_text(json.dumps([sid,get_database_generation(),row["world_id"],row["turn_count"],
        row["world_state_json"],row["runtime_metadata_json"],stored_world_digest(row["world_json"]),
        _source_digest(row)],ensure_ascii=False))


def _eligible(con, row, sid):
    if row["reviewed"] is not None or _path(sid).exists() or con.execute(
            "SELECT 1 FROM legacy_recovery_upgrades WHERE session_id=?", (sid,)).fetchone():
        raise UpgradeConflict("已审核、已升级或含未结算使用记录的存档不支持此项升级。")
    for name in ("npl3_checkpoints","npl3_rewound_requests","npl3_rewind_runtime"):
        if con.execute(f"SELECT 1 FROM {name} WHERE session_id=? LIMIT 1",(sid,)).fetchone():
            raise UpgradeConflict("含回溯记录的存档不支持此项升级。")
    audits = tuple(f"{kind}_audit_{column} IS NOT NULL"
                   for kind in ("graded","contest","composition")
                   for column in ("json","action_id","commitment"))
    if con.execute("SELECT 1 FROM session_turns WHERE session_id=? AND ("+
                   " OR ".join(audits)+") LIMIT 1",(sid,)).fetchone():
        raise UpgradeConflict("含特殊求解审计的存档不支持此项升级。")
    from app.compat.legacy_runtime import decode_runtime_snapshot, project_runtime_metadata_to_legacy_state
    from app.services.state_transition import migrate_world_state
    payload,metadata,changed=decode_runtime_snapshot(row["world_state_json"],row["runtime_metadata_json"])
    if metadata is None or changed:
        raise UpgradeConflict("请先在普通流程中读取并完成旧存档规范化。")
    current_world=WorldDefinition.model_validate_json(row["world_json"])
    state,migrated=migrate_world_state(current_world,payload)
    if migrated or project_runtime_metadata_to_legacy_state(state,metadata)!=state:
        raise UpgradeConflict("请先在普通流程中读取并完成旧存档规范化。")
    if (row["runtime_metadata_json"] is None or state.turn_index != row["turn_count"]
            or state.entity_states or state.ure_progress_checkpoints_json
            or state.ure_evolution_checkpoints_json):
        raise UpgradeConflict("存档含未规范化或与规则版本绑定的状态。")
    if row["turn_count"]:
        from app.services.turn_state_commitment import build_state_commitment
        recorded=con.execute("""SELECT accepted_state_commitment FROM session_turns
            WHERE session_id=? AND turn_index=?""",(sid,row["turn_count"])).fetchone()
        logical_id=WorldDefinition.model_validate_json(row["world_json"]).id
        if not recorded or recorded[0]!=build_state_commitment(logical_id,sid,row["turn_count"],state):
            raise UpgradeConflict("当前回合缺少可核验的状态承诺。")
    return state


def _check_consumer(world, state, action_id):
    from app.services.structured_actions import catalogue_page, resolve_selection
    scope=("w3-legacy-review","detached")
    page=0
    while page is not None:
        ordinary,_,page=catalogue_page(world,state,scope,page=page,query=action_id)
        for option in ordinary:
            if option.selection.action_id==action_id:
                route=resolve_selection(world,state,option.selection,scope)
                if route and route.binding and route.binding.consumer_id=="f2.rule_package_action_handler":
                    return
    raise UpgradeConflict("当前状态无法绑定新增恢复行动。")


def preview(sid):
    with saved_turn_lease(sid,exclusive=True), get_connection(read_only=True) as con:
        con.execute("BEGIN")
        row=_row(con,sid)
        state=_eligible(con,row,sid)
        world,action=_proposal(row["world_json"])
        _check_consumer(world,state,action["action_id"])
        now=time.monotonic()
        for key in tuple(_pending):
            if _pending[key].expires<=now or _pending[key].sid==sid:
                del _pending[key]
        if len(_pending)>=MAX_PENDING:
            raise UpgradeConflict("待审核方案过多，请稍后再试。")
        rev=secrets.token_hex(16)
        _pending[rev]=Revision(sid,now+TTL,_snapshot(row,sid),
                              stored_world_digest(world.model_dump_json()),action["action_id"])
        return {"revision_id":rev,"status":"pending_review","expires_in_seconds":TTL,
                "turn_index":row["turn_count"],"action":action,"writes_gameplay_state":False}


def confirm(sid, request):
    if request.confirmed is not True:
        raise UpgradeConflict("必须由玩家明确确认。")
    with saved_turn_lease(sid,exclusive=True), get_connection() as con:
        con.execute("BEGIN IMMEDIATE")
        rev=_pending.get(request.revision_id)
        if rev is None or rev.sid!=sid or rev.expires<=time.monotonic():
            raise UpgradeConflict("审核版本已过期或不属于当前存档。")
        row=_row(con,sid)
        if rev.input_digest!=_snapshot(row,sid):
            raise UpgradeConflict("存档已变化，请重新预览。")
        state=_eligible(con,row,sid)
        world,action=_proposal(row["world_json"])
        raw=world.model_dump_json()
        if action["action_id"]!=rev.action_id or stored_world_digest(raw)!=rev.output_digest:
            raise UpgradeConflict("审核规则已变化，请重新预览。")
        _check_consumer(world,state,rev.action_id)
        from app.repositories.sessions import _now
        target="w3-upgrade-"+secrets.token_hex(16)
        now=_now()
        con.execute("INSERT INTO worlds VALUES (?,?,?,?,?)",(target,world.title,raw,now,now))
        updated=con.execute("""UPDATE game_sessions SET world_id=? WHERE id=? AND world_id=?
            AND turn_count=? AND world_state_json=? AND runtime_metadata_json=?""",
            (target,sid,row["world_id"],row["turn_count"],row["world_state_json"],row["runtime_metadata_json"]))
        if updated.rowcount!=1:
            raise UpgradeConflict("存档已变化，请重新预览。")
        prior_commitment=con.execute("SELECT accepted_state_commitment FROM session_turns WHERE session_id=? AND turn_index=?",(sid,row["turn_count"])).fetchone()
        proof={"version":1,"state_commitment":digest_text(prior_commitment[0]) if prior_commitment else None,"before_world_sha":stored_world_digest(row["world_json"]),
               "after_world_sha":rev.output_digest,"source_sha":_source_digest(row),
               "state_sha":digest_text(row["world_state_json"]),"turn_index":row["turn_count"],
               "action_id":rev.action_id}
        con.execute("INSERT INTO legacy_recovery_upgrades VALUES (?,?,?)",(sid,target,json.dumps(proof)))
        validate_loaded(con,sid,target,raw)
    # Consuming the in-memory offer after the SQL commit allows a safe retry
    # after a storage fault without allowing another successful upgrade.
    _pending.pop(request.revision_id,None)
    return {"status":"confirmed","session_id":sid,"action_id":rev.action_id,"turn_index":proof["turn_index"]}


def validate_loaded(con,sid,world_id,raw):
    from app.services.turn_state_commitment import parse_state_commitment, state_digest
    record=con.execute("SELECT world_id,receipt_json FROM legacy_recovery_upgrades WHERE session_id=?",
                       (sid,)).fetchone()
    if not PREFIX.fullmatch(world_id):
        if record is not None:
            raise ValueError("upgrade proof belongs to an unrelated world")
        return
    payload=json.loads(raw)
    if not isinstance(payload,dict):
        raise ValueError("upgraded world data is not an object")
    if payload.get("id")==world_id:
        if record is not None:
            raise ValueError("upgrade proof refers to an unrelated legacy world")
        return
    if record is None or record[0]!=world_id:
        raise ValueError("missing legacy upgrade proof")
    if con.execute("SELECT COUNT(*) FROM game_sessions WHERE world_id=?",(world_id,)).fetchone()[0]!=1:
        raise ValueError("upgraded world must belong to exactly one save")
    p=RecoveryProof.model_validate_json(record[1]).model_dump()
    row=_row(con,sid)
    if (p["turn_index"]>row["turn_count"]
            or p["after_world_sha"]!=stored_world_digest(raw)
            or p["source_sha"]!=_source_digest(row) or row["reviewed"] is not None):
        raise ValueError("legacy upgrade proof mismatch")
    try:
        prior=payload
        mechanics=prior["world_bible"]["mechanics"]
        added=mechanics["actions"].pop(p["action_id"])
        prior_raw=json.dumps(prior,ensure_ascii=False)
        valid_added=added==_v1_rule(mechanics,p["action_id"])
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ValueError("invalid legacy recovery rule proof") from None
    if p["before_world_sha"]!=stored_world_digest(prior_raw) or not valid_added:
        raise ValueError("legacy upgrade differs from add-only rule")
    if p["turn_index"]==row["turn_count"] and p["state_sha"]!=digest_text(row["world_state_json"]):
        raise ValueError("legacy upgrade changed the accepted state")
    if p["turn_index"]:
        original=con.execute("SELECT accepted_state_commitment FROM session_turns WHERE session_id=? AND turn_index=?",
                             (sid,p["turn_index"])).fetchone()
        if not original or type(original[0]) is not str or digest_text(original[0])!=p["state_commitment"]:
            raise ValueError("legacy upgrade lost its accepted boundary")
        commitment=parse_state_commitment(original[0])
    elif p["state_commitment"] is not None:
        raise ValueError("opening upgrade has no committed turn")
    if p["turn_index"]==row["turn_count"] and p["turn_index"]:
        state_payload=json.loads(row["world_state_json"])
        if (commitment["state_schema"]!=state_payload.get("schema_version")
                or commitment["digest"]!=state_digest(prior["id"],sid,p["turn_index"],state_payload)):
            raise ValueError("legacy upgrade state commitment mismatch")


def validate_saved(con):
    import sqlite3
    original_factory=con.row_factory
    con.row_factory=sqlite3.Row
    try:
        if con.execute("""SELECT 1 FROM legacy_recovery_upgrades u
            LEFT JOIN game_sessions s ON s.id=u.session_id
            LEFT JOIN worlds w ON w.id=u.world_id
            WHERE s.id IS NULL OR w.id IS NULL OR s.world_id<>u.world_id LIMIT 1""").fetchone():
            raise ValueError("orphaned legacy recovery proof")
        for sid,wid,raw in con.execute("""SELECT s.id,s.world_id,w.world_json FROM game_sessions s
            JOIN worlds w ON w.id=s.world_id LEFT JOIN legacy_recovery_upgrades u ON u.session_id=s.id
            WHERE u.session_id IS NOT NULL OR s.world_id LIKE 'w3-upgrade-%'"""):
            validate_loaded(con,sid,wid,raw)
    finally:
        con.row_factory=original_factory
