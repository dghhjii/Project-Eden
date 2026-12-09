"""Explicit one-session rewind anchors, atomically bound to accepted SQLite history.

No second simulation timeline, no client snapshot input, no erasure of billed
provider usage. A bounded opt-in policy allows at most N restores and a bounded
turn distance. Rewound request IDs remain tombstones.
"""
import json,re
from typing import Literal
from pydantic import Field,StrictInt,StrictStr
from app.domain.entities import DomainModel
from app.schemas import StoryTurn,WorldDefinition,WorldState
from app.database import DATABASE_LOCK,get_connection,get_database_generation,invalidate_database_generation
from app.domain.runtime import load_persisted_runtime_metadata
from app.services.turn_state_commitment import build_state_commitment,verify_state_commitment

KIND="rewind_policy"
CONFIG="eden_npl3_rewind_policy"
MAX_BYTES=2*1024*1024
MAX_TOMBSTONES=1024
MAX_RUNTIME_PROOFS=32


class Policy(DomainModel):
    owner_id: StrictStr=Field(min_length=1,max_length=64)
    max_turn_distance: StrictInt=Field(default=32,ge=1,le=1024)
    max_restores: StrictInt=Field(default=1,ge=1,le=8)
    reset_trigger: Literal["owner_death","player_death","elapsed"]|None=None
    loop_after_minutes: StrictInt|None=Field(default=None,ge=1,le=5256000)
    memory_keepers: list[StrictStr]=Field(default_factory=list,max_length=8)


def policies(world):
    from app.services.npl3_mechanism import player
    rows=[e for e in world.world_bible.entities if e.ref.kind==KIND or CONFIG in e.components]
    if len(rows)>4:
        raise ValueError("rewind policy capacity")
    result={}
    for entity in rows:
        if (entity.ref.kind!=KIND or set(entity.components)!={CONFIG}
                or entity.components[CONFIG].schema_version!=1 or entity.attribute_schema
                or entity.provenance.source_kind!="creative_addition" or not entity.provenance.note.strip()
                or entity.ref.id in result or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",entity.ref.id)):
            raise ValueError("rewind policy must be reviewed")
        spec=Policy.model_validate(entity.components[CONFIG].data)
        if spec.reset_trigger is None:
            if spec.owner_id!=player(world) or spec.max_turn_distance>128 or spec.memory_keepers or spec.loop_after_minutes is not None:
                raise ValueError("manual rewind requires protagonist and original bounds")
        else:
            native={c.id for c in world.world_bible.characters if c.name!=world.protagonist_name}
            if (spec.owner_id not in native or spec.owner_id not in spec.memory_keepers
                    or not set(spec.memory_keepers)<=native
                    or len(set(spec.memory_keepers))!=len(spec.memory_keepers)
                    or (spec.reset_trigger=="elapsed")!=(spec.loop_after_minutes is not None)):
                raise ValueError("automatic loop requires reviewed NPC owner and NPC-only memory keepers")
            if spec.reset_trigger!="elapsed":
                from app.services.npl3_life import policy as life_policy
                subject=spec.owner_id if spec.reset_trigger=="owner_death" else player(world)
                if life_policy(world,subject) is None:
                    raise ValueError("death loop requires authoritative life policy")
        result[entity.ref.id]=spec
    if sum(p.reset_trigger is not None for p in result.values())>1:
        raise ValueError("only one reviewed opening loop policy per world")
    return result


def parse_command(text):
    match=re.fullmatch(r"机制 ([A-Za-z0-9_-]{1,64}) (锚定|回溯)",text.strip())
    return match.groups() if match else None


def _encode(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False)


def _fingerprint(world,sid,key,index,uses,raw):
    from app.services.npl3_mechanism import digest
    return digest([world.model_dump(mode="json"),sid,key,index,uses,raw])


def _runtime_not_erased(previous, current):
    """Prove retained call overlap and monotone cumulative charges."""
    added=current.total_calls-previous.total_calls
    if (added<0 or current.total_estimated_cost_usd<previous.total_estimated_cost_usd
            or current.unpriced_calls<previous.unpriced_calls
            or current.budget.spent_usd<previous.budget.spent_usd
            or current.budget.unpriced_calls<previous.budget.unpriced_calls):
        raise ValueError("rewind cannot erase runtime charges")
    if len(current.usage_ledger)!=min(500,len(previous.usage_ledger)+added):
        raise ValueError("rewind runtime ledger retention mismatch")
    if previous.budget.tracking_started_turn is not None and (
            current.budget.tracking_started_turn is None
            or current.budget.tracking_started_turn>previous.budget.tracking_started_turn):
        raise ValueError("rewind cannot reset budget tracking")
    overlap=max(0,min(len(previous.usage_ledger),len(current.usage_ledger)-added))
    if overlap and previous.usage_ledger[-overlap:]!=current.usage_ledger[:overlap]:
        raise ValueError("rewind runtime ledger overlap mismatch")
    if added==0 and previous.usage_ledger!=current.usage_ledger:
        raise ValueError("rewind cannot replace retained usage")


def _proof_table(connection):
    return int(connection.execute("PRAGMA user_version").fetchone()[0])>=13


def effective_commitment(connection,world,sid,index,historical):
    """Derive a runtime-only bridge from the immutable original commitment.

    Historical turn rows/audit bundles never change. A bridge is valid only
    if its original state proves the exact historical hash, and the newer
    ledger preserves historical charges. No bridge for turn zero is required.
    """
    if index<=0 or not _proof_table(connection):
        return historical
    row=connection.execute(
        "SELECT anchor_state_json,runtime_json FROM npl3_rewind_runtime WHERE session_id=? AND turn_index=?",
        (sid,index)).fetchone()
    if row is None:
        return historical
    if historical is None or any(type(raw) is not str or len(raw.encode("utf-8"))>MAX_BYTES for raw in row):
        raise ValueError("invalid rewind runtime proof envelope")
    from app.compat.legacy_runtime import runtime_metadata_from_legacy_state,project_runtime_metadata_to_legacy_state
    original=WorldState.model_validate_json(row[0])
    if original.turn_index!=index:
        raise ValueError("rewind runtime proof turn mismatch")
    verify_state_commitment(historical,world.id,sid,index,original)
    runtime=load_persisted_runtime_metadata(row[1])
    _runtime_not_erased(runtime_metadata_from_legacy_state(original),runtime)
    return build_state_commitment(world.id,sid,index,project_runtime_metadata_to_legacy_state(original,runtime))


def _read_snapshot(connection,world,sid,index,raw):
    from app.services.state_transition import migrate_world_state
    from app.compat.legacy_runtime import project_runtime_metadata_to_legacy_state
    if type(raw) is not str or len(raw.encode("utf-8"))>MAX_BYTES:
        raise ValueError("invalid rewind snapshot envelope")
    obj=json.loads(raw)
    if (type(obj) is not dict or set(obj)!={"state","turn","history","runtime","commitment"}
            or type(obj["history"]) is not list or len(obj["history"])>2000
            or any(type(v) is not str for v in obj["history"])):
        raise ValueError("invalid rewind snapshot fields")
    state,migrated=migrate_world_state(world,obj["state"])
    runtime=load_persisted_runtime_metadata(_encode(obj["runtime"]))
    turn=StoryTurn.model_validate(obj["turn"])
    if (migrated or state.turn_index!=index
            or project_runtime_metadata_to_legacy_state(state,runtime)!=state):
        raise ValueError("noncanonical rewind snapshot")
    verify_state_commitment(obj["commitment"],world.id,sid,index,state)
    if index:
        row=connection.execute("SELECT accepted_state_commitment,turn_json FROM session_turns WHERE session_id=? AND turn_index=?",(sid,index)).fetchone()
        if row is None or effective_commitment(connection,world,sid,index,row[0])!=obj["commitment"] or StoryTurn.model_validate_json(row[1])!=turn:
            raise ValueError("rewind anchor is not committed history")
    return obj,state,runtime


def _validate_row(connection,world,sid,key,index,raw,fp,uses,current):
    spec=policies(world).get(key)
    if (spec is None or type(index) is not int or not 0<=index<=current
            or type(uses) is not int or not 0<=uses<=spec.max_restores
            or fp!=_fingerprint(world,sid,key,index,uses,raw)):
        raise ValueError("invalid rewind policy or fingerprint")
    if spec.reset_trigger is not None and index!=0:
        raise ValueError("automatic loop anchor must be opening")
    if raw is None:
        if spec.reset_trigger is not None and uses<spec.max_restores:
            raise ValueError("missing automatic opening anchor")
        return None
    if uses>=spec.max_restores:
        raise ValueError("exhausted rewind anchor")
    return _read_snapshot(connection,world,sid,index,raw)


def validate_saved_checkpoints(connection):
    if _proof_table(connection):
        for sid,count in connection.execute("SELECT session_id,COUNT(*) FROM npl3_rewind_runtime GROUP BY session_id"):
            if count>MAX_RUNTIME_PROOFS:
                raise ValueError("rewind runtime proof capacity")
        for sid,index,raw_runtime,count,world_json,state_json,current_runtime in connection.execute(
                "SELECT p.session_id,p.turn_index,p.runtime_json,s.turn_count,w.world_json,s.world_state_json,s.runtime_metadata_json "
                "FROM npl3_rewind_runtime p JOIN game_sessions s ON s.id=p.session_id JOIN worlds w ON w.id=s.world_id"):
            if not 1<=index<=count or len(raw_runtime.encode("utf-8"))>MAX_BYTES:
                raise ValueError("invalid rewind runtime proof revision")
            world=WorldDefinition.model_validate_json(world_json)
            if not policies(world):
                raise ValueError("unreviewed rewind runtime proof")
            row=connection.execute("SELECT accepted_state_commitment FROM session_turns WHERE session_id=? AND turn_index=?",(sid,index)).fetchone()
            if row is None:
                raise ValueError("rewind runtime proof lacks historical turn")
            effective=effective_commitment(connection,world,sid,index,row[0])
            _runtime_not_erased(load_persisted_runtime_metadata(raw_runtime),load_persisted_runtime_metadata(current_runtime))
            if index==count:
                verify_state_commitment(effective,world.id,sid,index,WorldState.model_validate_json(state_json))
    for sid,key,index,raw,fp,uses,count,world_json in connection.execute(
        "SELECT c.session_id,c.policy_id,c.turn_index,c.snapshot_json,c.fingerprint,c.uses,s.turn_count,w.world_json "
        "FROM npl3_checkpoints c JOIN game_sessions s ON s.id=c.session_id JOIN worlds w ON w.id=s.world_id"):
        world=WorldDefinition.model_validate_json(world_json)
        _validate_row(connection,world,sid,key,index,raw,fp,uses,count)
    for sid,world_json,state_json in connection.execute(
            "SELECT s.id,w.world_json,s.world_state_json FROM game_sessions s JOIN worlds w ON w.id=s.world_id WHERE w.world_json LIKE '%reset_trigger%'"):
        world=WorldDefinition.model_validate_json(world_json)
        state=WorldState.model_validate_json(state_json)
        from app.services.npl3_loop_memory import validate_snapshot
        validate_snapshot(world,state)
        validate_loop_binding(connection,sid,world,state)
    for sid,count in connection.execute("SELECT session_id,COUNT(*) FROM npl3_rewound_requests GROUP BY session_id"):
        if count>MAX_TOMBSTONES:
            raise ValueError("rewind request tombstone capacity")
    if connection.execute("SELECT 1 FROM npl3_rewound_requests r JOIN session_turns t ON r.session_id=t.session_id AND r.request_id=t.request_id LIMIT 1").fetchone():
        raise ValueError("rewound request reused")


def panel(session):
    """Read the same reviewed policy/anchor authority used by execute."""
    from app.services.ure_recipe_preview_usage import load_pending
    from app.services.npl3_life import dead
    world=session["world"]
    configured=policies(world)
    if not configured:
        return []
    sid=session["session_id"]
    current=session["turn_count"]
    _,journal=load_pending(sid,session)
    result=[]
    with DATABASE_LOCK,get_connection() as con:
        row=con.execute("SELECT turn_count,world_state_json FROM game_sessions WHERE id=?",(sid,)).fetchone()
        if (row is None or row[0]!=current or session["database_generation"]!=get_database_generation()
                or WorldState.model_validate_json(row[1])!=session["world_state"]):
            raise ValueError("rewind panel snapshot changed")
        for key,spec in sorted(configured.items()):
            if spec.reset_trigger is not None:
                continue
            stored=con.execute("SELECT turn_index,snapshot_json,fingerprint,uses FROM npl3_checkpoints WHERE session_id=? AND policy_id=?",(sid,key)).fetchone()
            anchor=None
            uses=stored[3] if stored else 0
            if stored is not None and _validate_row(con,world,sid,key,*stored,current) is not None:
                anchor=stored[0]
            commands=[]
            if journal is None and uses<spec.max_restores:
                if not dead(world,session["world_state"]):
                    commands.append("锚定")
                if anchor is not None and 1<=current-anchor<=spec.max_turn_distance:
                    commands.append("回溯")
            entity=next(e for e in world.world_bible.entities if e.ref.kind==KIND and e.ref.id==key)
            result.append({"key":key,"name":entity.name,"anchor_turn":anchor,
                "remaining":spec.max_restores-uses,"max_turn_distance":spec.max_turn_distance,
                "pending_usage":journal is not None,"commands":commands})
    return result


def execute(sid,key,action,*,request_id=None):
    from app.repositories.sessions import get_session,_now,_check_turn_request,_request_hash
    from app.services.ure_recipe_preview_usage import load_pending
    from app.services.npl3_life import dead
    with DATABASE_LOCK:
        session=get_session(sid)
        if session is None:
            raise ValueError("unknown rewind session")
        world=session["world"]
        spec=policies(world).get(key)
        if spec is None or spec.reset_trigger is not None:
            raise ValueError("unknown player-owned reviewed rewind policy")
        _,journal=load_pending(sid,session)
        if journal is not None:
            raise ValueError("commit pending provider usage before rewind")
        current=session["turn_count"]
        state=session["world_state"]
        runtime=session["runtime_metadata"]
        with get_connection() as con:
            con.execute("BEGIN IMMEDIATE")
            row=con.execute("SELECT turn_count,world_state_json,current_turn_json,history_json,runtime_metadata_json FROM game_sessions WHERE id=?",(sid,)).fetchone()
            if (row is None or row[0]!=current or session["database_generation"]!=get_database_generation()
                    or WorldState.model_validate_json(row[1])!=state
                    or load_persisted_runtime_metadata(row[4])!=runtime):
                raise ValueError("rewind snapshot changed")
            if request_id is not None:
                _check_turn_request(con,sid,request_id,_request_hash(f"机制 {key} {action}"))
            stored=con.execute("SELECT turn_index,snapshot_json,fingerprint,uses FROM npl3_checkpoints WHERE session_id=? AND policy_id=?",(sid,key)).fetchone()
            uses=stored[3] if stored else 0
            if stored is not None:
                validated=_validate_row(con,world,sid,key,*stored,current)
            if uses>=spec.max_restores:
                raise ValueError("rewind uses exhausted")
            if action=="锚定":
                if dead(world,state):
                    raise ValueError("cannot anchor a dead actor")
                commitment=build_state_commitment(world.id,sid,current,state)
                raw=_encode({"state":json.loads(row[1]),"turn":json.loads(row[2]),
                    "history":json.loads(row[3]),"runtime":json.loads(row[4]),"commitment":commitment})
                _read_snapshot(con,world,sid,current,raw)
                fp=_fingerprint(world,sid,key,current,uses,raw)
                con.execute("INSERT INTO npl3_checkpoints VALUES(?,?,?,?,?,?) ON CONFLICT(session_id,policy_id) DO UPDATE SET turn_index=excluded.turn_index,snapshot_json=excluded.snapshot_json,fingerprint=excluded.fingerprint,uses=excluded.uses",(sid,key,current,raw,fp,uses))
                if request_id:
                    _remember_request(con,sid,request_id,current)
            elif action=="回溯":
                if stored is None or validated is None or not 1<=current-stored[0]<=spec.max_turn_distance:
                    raise ValueError("no eligible earlier rewind anchor")
                target=stored[0]
                obj,old_state,old_runtime=validated
                from app.compat.legacy_runtime import project_runtime_metadata_to_legacy_state
                _runtime_not_erased(old_runtime,runtime)
                retained=runtime.model_copy(deep=True)
                # The technical epoch must not postpone charges on the replayed
                # timeline. Preserve all spent/unpriced counters and call rows.
                if retained.budget.tracking_started_turn is not None:
                    retained.budget.tracking_started_turn=min(retained.budget.tracking_started_turn,target+1)
                restored=project_runtime_metadata_to_legacy_state(old_state,retained)
                if old_runtime!=retained and target:
                    row=con.execute("SELECT anchor_state_json FROM npl3_rewind_runtime WHERE session_id=? AND turn_index=?",(sid,target)).fetchone()
                    original=row[0] if row else _encode(obj["state"])
                    historical=con.execute("SELECT accepted_state_commitment FROM session_turns WHERE session_id=? AND turn_index=?",(sid,target)).fetchone()
                    if historical is None:
                        raise ValueError("missing rewind historical commitment")
                    verify_state_commitment(historical[0],world.id,sid,target,WorldState.model_validate_json(original))
                    if row is None and con.execute("SELECT COUNT(*) FROM npl3_rewind_runtime WHERE session_id=? AND turn_index<=?",(sid,target)).fetchone()[0]>=MAX_RUNTIME_PROOFS:
                        raise ValueError("rewind runtime proof capacity")
                    con.execute("INSERT INTO npl3_rewind_runtime VALUES(?,?,?,?) ON CONFLICT(session_id,turn_index) DO UPDATE SET runtime_json=excluded.runtime_json",
                        (sid,target,original,_encode(retained.model_dump(mode="json"))))
                    verify_state_commitment(effective_commitment(con,world,sid,target,historical[0]),world.id,sid,target,restored)
                con.execute("DELETE FROM npl3_rewind_runtime WHERE session_id=? AND turn_index>?",(sid,target))
                discarded=con.execute("SELECT request_id,turn_index FROM session_turns WHERE session_id=? AND turn_index>? AND request_id IS NOT NULL",(sid,target)).fetchall()
                for rid,index in discarded:
                    _remember_request(con,sid,rid,index)
                if request_id:
                    _remember_request(con,sid,request_id,current)
                con.execute("DELETE FROM session_turns WHERE session_id=? AND turn_index>?",(sid,target))
                # Later anchors are abandoned. A same-turn alternate anchor
                # with a superseded runtime commitment is also invalidated,
                # but its consumed uses are never refunded.
                for other,index,other_uses in con.execute(
                        "SELECT policy_id,turn_index,uses FROM npl3_checkpoints WHERE session_id=? "
                        "AND (turn_index>? OR (turn_index=? AND policy_id<>? AND ?))",
                        (sid,target,target,key,int(old_runtime!=retained))).fetchall():
                    fp=_fingerprint(world,sid,other,target,other_uses,None)
                    con.execute("UPDATE npl3_checkpoints SET turn_index=?,snapshot_json=NULL,fingerprint=? WHERE session_id=? AND policy_id=?",(target,fp,sid,other))
                uses+=1
                fp=_fingerprint(world,sid,key,target,uses,None)
                con.execute("UPDATE npl3_checkpoints SET turn_index=?,snapshot_json=NULL,fingerprint=?,uses=? WHERE session_id=? AND policy_id=?",(target,fp,uses,sid,key))
                changed=con.execute("UPDATE game_sessions SET turn_count=?,world_state_json=?,current_turn_json=?,history_json=?,runtime_metadata_json=?,updated_at=? WHERE id=? AND turn_count=?",
                    (target,_encode(restored.model_dump(mode="json")),_encode(obj["turn"]),_encode(obj["history"]),_encode(retained.model_dump(mode="json")),_now(),sid,current))
                if changed.rowcount!=1:
                    raise ValueError("rewind CAS failed")
                from app.repositories.contest_audits import validate_contest_history
                from app.repositories.composition_audits import validate_composition_history
                validate_contest_history(con,sid,world,session["world_review"],restored,target)
                validate_composition_history(con,sid,world,session["world_review"],restored,target,full=True)
            else:
                raise ValueError("unknown rewind action")
        if action=="回溯":
            invalidate_database_generation()
        return get_session(sid)


def _remember_request(con,sid,rid,index):
    if con.execute("SELECT COUNT(*) FROM npl3_rewound_requests WHERE session_id=?",(sid,)).fetchone()[0]>=MAX_TOMBSTONES:
        raise ValueError("rewind request capacity")
    con.execute("INSERT INTO npl3_rewound_requests VALUES(?,?,?)",(sid,rid,index))


def initialize_opening_loop(connection,world,sid,state,turn,runtime):
    """Freeze the actual accepted opening, including reviewed initialization."""
    for key,spec in policies(world).items():
        if spec.reset_trigger is None:
            continue
        if state.turn_index!=0:
            raise ValueError("loop anchor requires actual opening")
        raw=_encode({"state":state.model_dump(mode="json"),"turn":turn.model_dump(mode="json"),
            "history":[],"runtime":runtime.model_dump(mode="json"),
            "commitment":build_state_commitment(world.id,sid,0,state)})
        _read_snapshot(connection,world,sid,0,raw)
        fp=_fingerprint(world,sid,key,0,0,raw)
        connection.execute("INSERT INTO npl3_checkpoints VALUES(?,?,?,?,?,?)",(sid,key,0,raw,fp,0))


def validate_loop_binding(connection,sid,world,state):
    from app.services.npl3_loop_memory import _rows,_read
    for key,spec in policies(world).items():
        if spec.reset_trigger is None:
            continue
        row=connection.execute("SELECT turn_index,snapshot_json,fingerprint,uses FROM npl3_checkpoints WHERE session_id=? AND policy_id=?",(sid,key)).fetchone()
        if row is None:
            raise ValueError("missing opening loop anchor")
        index,raw,fp,uses=row
        if (index!=0 or not 0<=uses<=spec.max_restores
                or (raw is None)!=(uses==spec.max_restores)
                or fp!=_fingerprint(world,sid,key,index,uses,raw)):
            raise ValueError("invalid opening loop anchor")
        rows=_rows(state)
        if (not uses and rows or uses and (len(rows)!=1 or _read(rows[0]).completed_loops!=uses)):
            raise ValueError("loop memory and committed reset count mismatch")


def maybe_reset_after_accepted_turn(connection,sid,world,previous,accepted,runtime,now,review):
    """Atomically commit reset and the retained technical ledger after audits."""
    from app.services.npl3_loop_memory import inherit
    from app.services.npl3_life import dead
    from app.services.npl3_mechanism import player
    from app.services.opportunity_rules import clock
    from app.compat.legacy_runtime import project_runtime_metadata_to_legacy_state
    for key,spec in policies(world).items():
        if spec.reset_trigger is None:
            continue
        if spec.reset_trigger=="elapsed":
            deadline=480+spec.loop_after_minutes
            due=clock(previous)<deadline<=clock(accepted)
        else:
            subject=spec.owner_id if spec.reset_trigger=="owner_death" else player(world)
            due=not dead(world,previous,subject) and dead(world,accepted,subject)
        if not due:
            continue
        validate_loop_binding(connection,sid,world,accepted)
        index,raw,fp,uses=connection.execute(
            "SELECT turn_index,snapshot_json,fingerprint,uses FROM npl3_checkpoints WHERE session_id=? AND policy_id=?",
            (sid,key)).fetchone()
        if uses>=spec.max_restores or accepted.turn_index>spec.max_turn_distance:
            return False
        discarded=connection.execute("SELECT request_id,turn_index FROM session_turns WHERE session_id=? AND request_id IS NOT NULL",(sid,)).fetchall()
        tombstones=connection.execute("SELECT COUNT(*) FROM npl3_rewound_requests WHERE session_id=?",(sid,)).fetchone()[0]
        if tombstones+len(discarded)>MAX_TOMBSTONES:
            return False
        obj,opening,old_runtime=_validate_row(connection,world,sid,key,index,raw,fp,uses,accepted.turn_index)
        _runtime_not_erased(old_runtime,runtime)
        retained=runtime.model_copy(deep=True)
        if retained.budget.tracking_started_turn is not None:
            retained.budget.tracking_started_turn=min(retained.budget.tracking_started_turn,1)
        restored=inherit(world,accepted,opening,key,spec,uses+1)
        restored=project_runtime_metadata_to_legacy_state(restored,retained)
        from app.services.state_transition import migrate_world_state
        canonical,_=migrate_world_state(world,restored.model_dump(mode="json"))
        if canonical!=restored:
            raise ValueError("noncanonical loop restoration")
        for rid,revision in discarded:
            _remember_request(connection,sid,rid,revision)
        connection.execute("DELETE FROM session_turns WHERE session_id=?",(sid,))
        connection.execute("DELETE FROM npl3_rewind_runtime WHERE session_id=?",(sid,))
        for other,other_uses in connection.execute(
                "SELECT policy_id,uses FROM npl3_checkpoints WHERE session_id=? AND policy_id<>?",(sid,key)).fetchall():
            other_fp=_fingerprint(world,sid,other,0,other_uses,None)
            connection.execute("UPDATE npl3_checkpoints SET turn_index=0,snapshot_json=NULL,fingerprint=? WHERE session_id=? AND policy_id=?",
                (other_fp,sid,other))
        uses+=1
        kept_raw=raw if uses<spec.max_restores else None
        connection.execute("UPDATE npl3_checkpoints SET snapshot_json=?,fingerprint=?,uses=? WHERE session_id=? AND policy_id=?",
            (kept_raw,_fingerprint(world,sid,key,0,uses,kept_raw),uses,sid,key))
        changed=connection.execute(
            "UPDATE game_sessions SET turn_count=0,world_state_json=?,current_turn_json=?,history_json=?,runtime_metadata_json=?,updated_at=? WHERE id=? AND turn_count=?",
            (_encode(restored.model_dump(mode="json")),_encode(obj["turn"]),_encode(obj["history"]),
             _encode(retained.model_dump(mode="json")),now,sid,accepted.turn_index))
        if changed.rowcount!=1:
            raise ValueError("automatic reset CAS failed")
        from app.repositories.contest_audits import validate_contest_history
        from app.repositories.composition_audits import validate_composition_history
        validate_contest_history(connection,sid,world,review,restored,0)
        validate_composition_history(connection,sid,world,review,restored,0,full=True)
        validate_loop_binding(connection,sid,world,restored)
        return True
    return False
