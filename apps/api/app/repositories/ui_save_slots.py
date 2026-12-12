"""UI05/06: bounded committed history and independent, conservative save slots.

No model calls. Copy only when the original has no session-bound audited
history/checkpoints; do not relabel trusted replay evidence as a new session.
"""
import json
import uuid
from app.database import get_connection,get_database_generation
from app.repositories.sessions import get_session,_now,_json
from app.schemas import StoryTurn
from app.services.ure_recipe_preview_usage import saved_turn_lease,load_pending
from app.services.turn_state_commitment import build_state_commitment


class SlotConflict(ValueError):
    pass


def _title(title):
    if not isinstance(title,str) or not title.strip() or len(title.strip())>80:
        raise SlotConflict("存档名称必须为1至80个字符。")
    return title.strip()


def history_page(sid,before=None,limit=30):
    limit=max(1,min(limit,50))
    with get_connection(read_only=True) as con:
        con.execute("BEGIN")
        row=con.execute("SELECT turn_count FROM game_sessions WHERE id=?",(sid,)).fetchone()
        if row is None:
            raise KeyError(sid)
        revision=int(row[0])
        rows=con.execute("SELECT turn_index,player_action,turn_json FROM session_turns WHERE session_id=? AND turn_index<? ORDER BY turn_index DESC LIMIT ?",
                         (sid,min(before if before is not None else revision+1,revision+1),limit+1)).fetchall()
        page=[{"turn_index":int(i),"action":action,"turn":StoryTurn.model_validate_json(raw).model_dump(mode="json")}
              for i,action,raw in rows[:limit]]
        return {"revision":revision,"entries":page,"next_before":page[-1]["turn_index"] if len(rows)>limit else None}


def rename(sid,title):
    title=_title(title)
    with get_connection() as con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("UPDATE game_sessions SET title=? WHERE id=?",(title,sid)).rowcount!=1:
            raise KeyError(sid)
    return {"session_id":sid,"title":title}


def _copy_rows(con,table,source,dest,skip=(),overrides=None):
    # Fixed, internal table names only. Copy all existing schema columns,
    # including source indices and portrait blobs; allocate new SQL row IDs.
    columns=[r[1] for r in con.execute("PRAGMA table_info("+table+")") if r[1] not in skip]
    overrides=overrides or {}
    values=[];expressions=[]
    for key in columns:
        if key=="session_id":
            expressions.append("?");values.append(dest)
        elif key in overrides:
            expressions.append("?");values.append(overrides[key])
        else:
            expressions.append('"'+key+'"')
    con.execute("INSERT INTO "+table+" ("+",".join('"'+x+'"' for x in columns)+") SELECT "+",".join(expressions)+" FROM "+table+" WHERE session_id=?",(*values,source))


def snapshot(sid,title,expected_revision):
    title=_title(title)
    with saved_turn_lease(sid,exclusive=True):
        session=get_session(sid,read_only=True)
        if session is None:
            raise KeyError(sid)
        if expected_revision!=session["turn_count"]:
            raise SlotConflict("存档回合已变化，请重新载入后保存。")
        _,journal=load_pending(sid,session)
        if journal is not None:
            raise SlotConflict("存在未结算的配方预览用量，请先完成一个正常回合。")
        state=session["world_state"]
        world=session["world"]
        new="session-"+uuid.uuid4().hex[:16]
        now=_now()
        with get_connection() as con:
            con.execute("BEGIN IMMEDIATE")
            if get_database_generation()!=session["database_generation"]:
                raise SlotConflict("数据库已恢复或替换，请重新载入。")
            row=con.execute("SELECT * FROM game_sessions WHERE id=?",(sid,)).fetchone()
            if row is None or row["turn_count"]!=expected_revision:
                raise SlotConflict("存档已变化。")
            if con.execute("SELECT 1 FROM legacy_recovery_upgrades WHERE session_id=?",(sid,)).fetchone():
                raise SlotConflict("该存档包含不可转移的升级凭证，请使用完整数据库备份。")
            # A copied audit's original replay scope cannot be changed without
            # invalidating its samples and chained commitments. Fail closed.
            from app.repositories.graded_audits import _graded_events
            if _graded_events(world,state):
                raise SlotConflict("该存档含会话绑定的检定审计，请使用完整数据库备份。")
            audit_columns=[x[1] for x in con.execute("PRAGMA table_info(session_turns)") if "_audit_" in x[1]]
            if audit_columns and con.execute("SELECT 1 FROM session_turns WHERE session_id=? AND ("+" OR ".join('"'+x+'" IS NOT NULL' for x in audit_columns)+") LIMIT 1",(sid,)).fetchone():
                raise SlotConflict("该存档含会话绑定的检定/对抗/组合审计，不能创建独立副本；请使用完整数据库备份。")
            for table in ("npl3_checkpoints","npl3_rewound_requests","npl3_rewind_runtime"):
                if con.execute("SELECT 1 FROM "+table+" WHERE session_id=? LIMIT 1",(sid,)).fetchone():
                    raise SlotConflict("该存档含会话绑定的时间回溯记录，请使用完整数据库备份。")
            con.execute("""INSERT INTO game_sessions
              (id,world_id,title,current_turn_json,history_json,turn_count,world_state_json,created_at,updated_at,runtime_metadata_json)
              VALUES (?,?,?,?,?,?,?,?,?,?)""",(new,row["world_id"],title,row["current_turn_json"],row["history_json"],expected_revision,
                row["world_state_json"],now,now,row["runtime_metadata_json"]))
            # Historical plain-turn state digests cannot be reconstructed from
            # bounded history. Preserve the actual narrative rows, not fictional
            # digests for the new scope. Source rows remain entirely untouched.
            _copy_rows(con,"session_turns",sid,new,skip=("id",),overrides={"accepted_state_commitment":None})
            if expected_revision:
                updated=con.execute("UPDATE session_turns SET accepted_state_commitment=? WHERE session_id=? AND turn_index=?",
                    (build_state_commitment(world.id,new,expected_revision,state),new,expected_revision))
                if updated.rowcount!=1:
                    raise SlotConflict("缺少当前回合证据，无法复制。")
            for table,skip in (("source_documents",()),("source_chunks",("id",)),("session_appearances",())):
                _copy_rows(con,table,sid,new,skip)
            # Validate new-scope authority before committing any copy.
            from app.repositories.contest_audits import validate_contest_history
            from app.repositories.composition_audits import validate_composition_history
            from app.repositories.npl3_checkpoints import validate_loop_binding
            validate_loop_binding(con,new,world,state)
            validate_contest_history(con,new,world,session["world_review"],state,expected_revision)
            validate_composition_history(con,new,world,session["world_review"],state,expected_revision,full=False)
        return {"session_id":new,"title":title,"turn_count":expected_revision}
