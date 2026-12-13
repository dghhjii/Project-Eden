from __future__ import annotations

import os
import json
import logging
import sqlite3
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.compat.legacy_runtime import (
    decode_runtime_snapshot, runtime_metadata_from_legacy_payload,
)
from app.schemas import WorldDefinition, WorldState
from app.domain.source_provenance import validate_world_source_spans
from app.domain.world_review import WorldReviewReceipt, validate_review_snapshot

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATABASE_PATH = PROJECT_ROOT / ".eden" / "data" / "eden.db"
CURRENT_SCHEMA_VERSION = 15
MAX_DATABASE_BACKUP_BYTES = 100 * 1024 * 1024
DATABASE_LOCK = threading.RLock()
# Process-local epoch for the supported single-process local API. It is not
# stored in SQLite: restoring an older backup must never rewind this value.
_DATABASE_GENERATION = 0
REQUIRED_BACKUP_TABLES = {"worlds", "game_sessions", "session_turns"}


def get_database_path() -> Path:
    configured = os.getenv("EDEN_DATABASE_PATH", "").strip()
    path = Path(configured).expanduser() if configured else DEFAULT_DATABASE_PATH
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()



def get_database_generation() -> int:
    """Return the restore epoch under the database lifecycle lock."""
    with DATABASE_LOCK:
        return _DATABASE_GENERATION


def _ensure_schema(connection: sqlite3.Connection) -> None:
    current_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
    if current_version > CURRENT_SCHEMA_VERSION:
        raise RuntimeError("The local Eden database was created by a newer application version.")

    if current_version == 0:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS worlds (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                world_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS game_sessions (
                id TEXT PRIMARY KEY,
                world_id TEXT NOT NULL REFERENCES worlds(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                current_turn_json TEXT NOT NULL,
                history_json TEXT NOT NULL DEFAULT '[]',
                turn_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS session_turns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES game_sessions(id) ON DELETE CASCADE,
                turn_index INTEGER NOT NULL,
                player_action TEXT NOT NULL,
                turn_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(session_id, turn_index)
            );

            CREATE INDEX IF NOT EXISTS idx_game_sessions_updated_at
                ON game_sessions(updated_at DESC);

            CREATE INDEX IF NOT EXISTS idx_session_turns_session
                ON session_turns(session_id, turn_index);
            """
        )
        connection.execute("PRAGMA user_version = 1")
        current_version = 1

    if current_version < 2:
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(game_sessions)").fetchall()
        }
        if "world_state_json" not in columns:
            connection.execute(
                "ALTER TABLE game_sessions "
                "ADD COLUMN world_state_json TEXT NOT NULL DEFAULT '{}'"
            )
        connection.execute("PRAGMA user_version = 2")
        current_version = 2

    if current_version < 3:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS source_documents (
                session_id TEXT PRIMARY KEY REFERENCES game_sessions(id) ON DELETE CASCADE,
                source_name TEXT NOT NULL DEFAULT '',
                source_text TEXT NOT NULL,
                character_count INTEGER NOT NULL DEFAULT 0,
                chapter_count INTEGER NOT NULL DEFAULT 0,
                chunk_count INTEGER NOT NULL DEFAULT 0,
                indexed_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS source_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES source_documents(session_id) ON DELETE CASCADE,
                chunk_index INTEGER NOT NULL,
                chapter_title TEXT NOT NULL,
                char_start INTEGER NOT NULL,
                char_end INTEGER NOT NULL,
                content TEXT NOT NULL,
                UNIQUE(session_id, chunk_index)
            );

            CREATE INDEX IF NOT EXISTS idx_source_chunks_session
                ON source_chunks(session_id, chunk_index);
            """
        )
        connection.execute("PRAGMA user_version = 3")
        current_version = 3

    if current_version < 4:
        # The process-local lock cannot serialize other SQLite connections.
        # Acquire the database write lock before trusting the schema version.
        connection.execute("BEGIN IMMEDIATE")
        try:
            locked_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if locked_version > CURRENT_SCHEMA_VERSION:
                raise RuntimeError(
                    "The local Eden database was created by a newer application version."
                )
            if locked_version == 3:
                columns = {
                    row[1]
                    for row in connection.execute("PRAGMA table_info(session_turns)")
                }
                if {"request_id", "request_hash"} & columns:
                    raise sqlite3.DatabaseError(
                        "SQLite v3 has an incomplete request identity migration."
                    )
                connection.execute(
                    "ALTER TABLE session_turns ADD COLUMN request_id TEXT"
                )
                connection.execute(
                    "ALTER TABLE session_turns ADD COLUMN request_hash TEXT"
                )
                connection.execute(
                    "CREATE UNIQUE INDEX idx_session_turns_request_id "
                    "ON session_turns(session_id, request_id)"
                )
                connection.execute("PRAGMA user_version = 4")
            elif locked_version < 3:
                raise sqlite3.DatabaseError("Unexpected schema version during v4 migration.")
            # A competing connection may already have completed the migration.
            connection.commit()
        except Exception:
            connection.rollback()
            raise


    if current_version < 5:
        # NULL means a legacy snapshot still owns its runtime metadata. The
        # repository imports it on first load, not during schema-only DDL.
        connection.execute("BEGIN IMMEDIATE")
        try:
            locked_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if locked_version == 4:
                columns = {
                    row[1] for row in connection.execute("PRAGMA table_info(game_sessions)")
                }
                if "runtime_metadata_json" in columns:
                    raise sqlite3.DatabaseError(
                        "SQLite v4 has an incomplete runtime metadata migration."
                    )
                connection.execute(
                    "ALTER TABLE game_sessions ADD COLUMN runtime_metadata_json TEXT"
                )
                connection.execute("PRAGMA user_version = 5")
            elif locked_version not in range(5, CURRENT_SCHEMA_VERSION + 1):
                raise sqlite3.DatabaseError("Unexpected schema version during v5 migration.")
            connection.commit()
        except Exception:
            connection.rollback()
            raise


    if current_version < 6:
        # Review metadata is independent of WorldState and legacy worlds.
        # DDL and version advance share the same SQLite write transaction.
        connection.execute("BEGIN IMMEDIATE")
        try:
            locked_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if locked_version == 5:
                connection.execute(
                    "CREATE TABLE world_reviews ("
                    "world_id TEXT PRIMARY KEY REFERENCES worlds(id) ON DELETE CASCADE, "
                    "receipt_json TEXT NOT NULL)"
                )
                connection.execute("PRAGMA user_version = 6")
            elif locked_version not in range(6, CURRENT_SCHEMA_VERSION + 1):
                raise sqlite3.DatabaseError("Unexpected schema version during v6 migration.")
            connection.commit()
        except Exception:
            connection.rollback()
            raise


    if current_version < 7:
        # Private evidence belongs to the existing committed turn row. No
        # historic records are invented, no WorldState or ledger migration.
        connection.execute("BEGIN IMMEDIATE")
        try:
            locked_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if locked_version == 6:
                columns = {row[1] for row in connection.execute("PRAGMA table_info(session_turns)")}
                if {"graded_audit_json", "graded_audit_action_id", "graded_audit_commitment"} & columns:
                    raise sqlite3.DatabaseError("SQLite v6 has an incomplete graded audit migration.")
                for name in ("graded_audit_json", "graded_audit_action_id", "graded_audit_commitment"):
                    connection.execute(f"ALTER TABLE session_turns ADD COLUMN {name} TEXT")
                connection.execute("PRAGMA user_version = 7")
            elif locked_version not in range(7, CURRENT_SCHEMA_VERSION + 1):
                raise sqlite3.DatabaseError("Unexpected schema version during v7 migration.")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    columns = {row[1] for row in connection.execute("PRAGMA table_info(session_turns)")}
    if not {"graded_audit_json", "graded_audit_action_id", "graded_audit_commitment"} <= columns:
        raise sqlite3.DatabaseError("SQLite v7 is missing private audit columns.")

    # Separate private U05 evidence. All pre-v8 turns retain exact original
    # bytes and NULL new columns; no historical occurrence is invented.
    contest_columns = {"contest_audit_json", "contest_audit_action_id", "contest_audit_commitment"}
    if current_version < 8:
        connection.execute("BEGIN IMMEDIATE")
        try:
            locked_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if locked_version == 7:
                columns = {row[1] for row in connection.execute("PRAGMA table_info(session_turns)")}
                if contest_columns & columns:
                    raise sqlite3.DatabaseError("SQLite v7 has an incomplete contest audit migration.")
                for name in ("contest_audit_json", "contest_audit_action_id", "contest_audit_commitment"):
                    connection.execute(f"ALTER TABLE session_turns ADD COLUMN {name} TEXT")
                connection.execute("PRAGMA user_version = 8")
            elif locked_version not in range(8, CURRENT_SCHEMA_VERSION + 1):
                raise sqlite3.DatabaseError("Unexpected schema version during v8 migration.")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    columns = {row[1]: row for row in connection.execute("PRAGMA table_info(session_turns)")}
    for name in contest_columns:
        row = columns.get(name)
        if row is None or row[2].upper() != "TEXT" or row[3] or row[4] is not None or row[5]:
            raise sqlite3.DatabaseError("SQLite v8 has invalid private contest audit columns.")

    # Private U10 composition evidence. One bundle per accepted composed turn;
    # old rows keep exact original bytes and NULL new columns.
    composition_columns = {
        "composition_audit_json", "composition_audit_action_id",
        "composition_audit_commitment"}
    if current_version < 9:
        connection.execute("BEGIN IMMEDIATE")
        try:
            locked_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if locked_version == 8:
                columns = {row[1] for row in connection.execute(
                    "PRAGMA table_info(session_turns)")}
                if composition_columns & columns:
                    raise sqlite3.DatabaseError(
                        "SQLite v8 has an incomplete composition audit migration.")
                for name in ("composition_audit_json", "composition_audit_action_id",
                             "composition_audit_commitment"):
                    # TEXT, nullable, no default: identical shape to v7/v8.
                    connection.execute(f"ALTER TABLE session_turns ADD COLUMN {name} TEXT")
                connection.execute("PRAGMA user_version = 9")
            elif locked_version not in range(9, CURRENT_SCHEMA_VERSION + 1):
                raise sqlite3.DatabaseError(
                    "Unexpected schema version during v9 migration.")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    columns = {row[1]: row for row in connection.execute("PRAGMA table_info(session_turns)")}
    for name in composition_columns:
        row = columns.get(name)
        if row is None or row[2].upper() != "TEXT" or row[3] or row[4] is not None or row[5]:
            raise sqlite3.DatabaseError(
                "SQLite v9 has invalid private composition audit columns.")

    # Private U10 per-turn accepted post-state commitment. Every newly appended
    # turn writes one; pre-v10 rows keep NULL because no historical digest may be
    # invented for them.
    state_commitment_column = "accepted_state_commitment"
    if current_version < 10:
        connection.execute("BEGIN IMMEDIATE")
        try:
            locked_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if locked_version == 9:
                columns = {row[1] for row in connection.execute(
                    "PRAGMA table_info(session_turns)")}
                if state_commitment_column in columns:
                    raise sqlite3.DatabaseError(
                        "SQLite v9 has an incomplete state commitment migration.")
                # TEXT, nullable, no default: same atomic discipline as v7/v8/v9.
                connection.execute(
                    f"ALTER TABLE session_turns ADD COLUMN {state_commitment_column} TEXT")
                connection.execute("PRAGMA user_version = 10")
            elif locked_version not in range(10, CURRENT_SCHEMA_VERSION + 1):
                raise sqlite3.DatabaseError(
                    "Unexpected schema version during v10 migration.")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    columns = {row[1]: row for row in connection.execute("PRAGMA table_info(session_turns)")}
    row = columns.get(state_commitment_column)
    if row is None or row[2].upper() != "TEXT" or row[3] or row[4] is not None or row[5]:
        raise sqlite3.DatabaseError(
            "SQLite v10 has invalid state commitment column.")

    # F11 private presentation metadata, independent of accepted story snapshots.
    if current_version < 11:
        connection.execute("BEGIN IMMEDIATE")
        try:
            locked_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if locked_version == 10:
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS session_appearances ("
                    "session_id TEXT NOT NULL REFERENCES game_sessions(id) ON DELETE CASCADE,"
                    "character_id TEXT NOT NULL,"
                    "profile_json TEXT NOT NULL,"
                    "PRIMARY KEY (session_id, character_id))"
                )
                _validate_appearance_table(connection)
                connection.execute("PRAGMA user_version = 11")
            elif locked_version not in range(11,CURRENT_SCHEMA_VERSION+1):
                raise sqlite3.DatabaseError("Unexpected schema version during v11 migration.")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    _validate_appearance_table(connection)
    if current_version<12:
        connection.execute('BEGIN IMMEDIATE')
        try:
            locked_version=int(connection.execute('PRAGMA user_version').fetchone()[0])
            if locked_version==11:
                connection.execute('CREATE TABLE IF NOT EXISTS npl3_checkpoints (session_id TEXT NOT NULL REFERENCES game_sessions(id) ON DELETE CASCADE, policy_id TEXT NOT NULL, turn_index INTEGER NOT NULL, snapshot_json TEXT, fingerprint TEXT NOT NULL, uses INTEGER NOT NULL, PRIMARY KEY(session_id,policy_id))')
                connection.execute('CREATE TABLE IF NOT EXISTS npl3_rewound_requests (session_id TEXT NOT NULL REFERENCES game_sessions(id) ON DELETE CASCADE, request_id TEXT NOT NULL, turn_index INTEGER NOT NULL, PRIMARY KEY(session_id,request_id))')
                _validate_rewind_tables(connection)
                connection.execute('PRAGMA user_version = 12')
            elif locked_version not in range(12,CURRENT_SCHEMA_VERSION+1):
                raise sqlite3.DatabaseError('Unexpected v12 migration version')
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    _validate_rewind_tables(connection)
    if current_version < 13:
        connection.execute("BEGIN IMMEDIATE")
        try:
            locked_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if locked_version == 12:
                # Preserve a structurally valid existing proof table, as in v12.
                # The mandatory shape/FK validation still runs before version advance.
                connection.execute("CREATE TABLE IF NOT EXISTS npl3_rewind_runtime (session_id TEXT NOT NULL REFERENCES game_sessions(id) ON DELETE CASCADE, turn_index INTEGER NOT NULL, anchor_state_json TEXT NOT NULL, runtime_json TEXT NOT NULL, PRIMARY KEY(session_id,turn_index))")
                _validate_rewind_runtime_table(connection)
                connection.execute("PRAGMA user_version = 13")
            elif locked_version not in range(13,CURRENT_SCHEMA_VERSION+1):
                raise sqlite3.DatabaseError("Unexpected v13 migration version")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    _validate_rewind_runtime_table(connection)
    if current_version < 14:
        connection.execute("BEGIN IMMEDIATE")
        try:
            locked_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if locked_version == 13:
                connection.execute("CREATE TABLE IF NOT EXISTS wcs_tasks (id TEXT PRIMARY KEY NOT NULL, payload_json TEXT NOT NULL)")
                _validate_wcs_task_table(connection)
                connection.execute("PRAGMA user_version = 14")
            elif locked_version not in range(14,CURRENT_SCHEMA_VERSION+1):
                raise sqlite3.DatabaseError("Unexpected v14 migration version")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    _validate_wcs_task_table(connection)


    if current_version < 15:
        connection.execute("BEGIN IMMEDIATE")
        try:
            locked_version=int(connection.execute("PRAGMA user_version").fetchone()[0])
            if locked_version==14:
                connection.execute("""CREATE TABLE IF NOT EXISTS legacy_recovery_upgrades (
                    session_id TEXT PRIMARY KEY NOT NULL REFERENCES game_sessions(id) ON DELETE CASCADE,
                    world_id TEXT UNIQUE NOT NULL REFERENCES worlds(id) ON DELETE CASCADE,
                    receipt_json TEXT NOT NULL)""")
                _validate_legacy_recovery_table(connection)
                if connection.execute("SELECT 1 FROM legacy_recovery_upgrades LIMIT 1").fetchone():
                    raise sqlite3.DatabaseError("A pre-v15 database cannot contain accepted recovery proofs")
                connection.execute("PRAGMA user_version = 15")
            elif locked_version!=15:
                raise sqlite3.DatabaseError("Unexpected v15 migration version")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    _validate_legacy_recovery_table(connection)


def _validate_legacy_recovery_table(con):
    rows=con.execute("PRAGMA table_info(legacy_recovery_upgrades)").fetchall()
    expected=(("session_id","TEXT",1,1),("world_id","TEXT",1,0),("receipt_json","TEXT",1,0))
    if tuple((r[1],r[2].upper(),r[3],r[5]) for r in rows)!=expected or any(r[4] is not None for r in rows):
        raise sqlite3.DatabaseError("Invalid v15 recovery proof storage")
    owners={tuple(r[2:7]) for r in con.execute("PRAGMA foreign_key_list(legacy_recovery_upgrades)")}
    if owners!={("game_sessions","session_id","id","NO ACTION","CASCADE"),
               ("worlds","world_id","id","NO ACTION","CASCADE")}:
        raise sqlite3.DatabaseError("Invalid v15 recovery proof ownership")
    indices=con.execute("PRAGMA index_list(legacy_recovery_upgrades)").fetchall()
    if not any(r[2] and not r[4] and tuple(c[2] for c in con.execute(
            "SELECT * FROM pragma_index_info(?)",(r[1],)))==("world_id",) for r in indices):
        raise sqlite3.DatabaseError("Invalid v15 world proof uniqueness")


def _validate_wcs_task_table(connection):
    rows=connection.execute("PRAGMA table_info(wcs_tasks)").fetchall()
    if tuple((r[1],r[2].upper(),r[3],r[5]) for r in rows)!=(("id","TEXT",1,1),("payload_json","TEXT",1,0)):
        raise sqlite3.DatabaseError("Invalid WCS task storage")


def _validate_rewind_runtime_table(connection):
    rows = connection.execute("PRAGMA table_info(npl3_rewind_runtime)").fetchall()
    expected = (("session_id","TEXT",1,1),("turn_index","INTEGER",1,2),
                ("anchor_state_json","TEXT",1,0),("runtime_json","TEXT",1,0))
    if tuple((r[1],r[2].upper(),r[3],r[5]) for r in rows) != expected or any(r[4] is not None for r in rows):
        raise sqlite3.DatabaseError("Invalid v13 rewind runtime proof storage")
    fks = connection.execute("PRAGMA foreign_key_list(npl3_rewind_runtime)").fetchall()
    if len(fks) != 1 or tuple(fks[0][2:7]) != ("game_sessions","session_id","id","NO ACTION","CASCADE"):
        raise sqlite3.DatabaseError("Invalid v13 rewind runtime proof ownership")


def invalidate_database_generation():
    global _DATABASE_GENERATION
    with DATABASE_LOCK:
        _DATABASE_GENERATION+=1


def _validate_rewind_tables(connection):
    for table,fields in (
        ('npl3_checkpoints',(('session_id','TEXT',1,1),('policy_id','TEXT',1,2),('turn_index','INTEGER',1,0),('snapshot_json','TEXT',0,0),('fingerprint','TEXT',1,0),('uses','INTEGER',1,0))),
        ('npl3_rewound_requests',(('session_id','TEXT',1,1),('request_id','TEXT',1,2),('turn_index','INTEGER',1,0)))):
        rows=connection.execute(f'PRAGMA table_info({table})').fetchall()
        if tuple((r[1],r[2].upper(),r[3],r[5]) for r in rows)!=fields or any(r[4] is not None for r in rows):
            raise sqlite3.DatabaseError('Invalid v12 rewind storage')
        fks=connection.execute(f'PRAGMA foreign_key_list({table})').fetchall()
        if len(fks)!=1 or tuple(fks[0][2:7])!=('game_sessions','session_id','id','NO ACTION','CASCADE'):
            raise sqlite3.DatabaseError('Invalid v12 rewind ownership')


def _validate_appearance_table(connection: sqlite3.Connection) -> None:
    columns = {row[1]: row for row in connection.execute("PRAGMA table_info(session_appearances)")}
    if (set(columns) != {"session_id", "character_id", "profile_json"}
            or any(row[2].upper() != "TEXT" or not row[3] for row in columns.values())
            or [columns[k][5] for k in ("session_id", "character_id", "profile_json")] != [1, 2, 0]):
        raise sqlite3.DatabaseError("SQLite v11 has invalid appearance storage.")
    foreign_keys = connection.execute("PRAGMA foreign_key_list(session_appearances)").fetchall()
    if len(foreign_keys) != 1 or tuple(foreign_keys[0][2:7]) != (
            "game_sessions", "session_id", "id", "NO ACTION", "CASCADE"):
        raise sqlite3.DatabaseError("SQLite v11 has invalid appearance ownership.")


def validate_saved_reviews(connection: sqlite3.Connection) -> None:
    # Only reviewed rows have this contract; old backups retain their original
    # lazy migration semantics. Every reviewed world belongs to one new save.
    for world_id, world_json, raw_receipt in connection.execute(
        "SELECT r.world_id, w.world_json, r.receipt_json FROM world_reviews r "
        "JOIN worlds w ON w.id = r.world_id"
    ):
        rows = connection.execute(
            "SELECT d.source_text, d.source_name FROM game_sessions s "
            "LEFT JOIN source_documents d ON d.session_id = s.id WHERE s.world_id = ?",
            (world_id,),
        ).fetchall()
        if len(rows) != 1:
            raise ValueError("reviewed world must belong to one save")
        world = WorldDefinition.model_validate_json(world_json)
        validate_world_source_spans(world, rows[0][0] or "")
        validate_review_snapshot(
            world_json, WorldReviewReceipt.model_validate_json(raw_receipt),
            rows[0][0] or "", rows[0][1] or "",
        )


class LegacyRecoveryBackupIntegrityError(ValueError):
    """A recovery-review proof failed export verification."""


class AuditStorageCapacityError(ValueError):
    """The existing private database must remain within its restore envelope."""


class BackupExportCapacityError(AuditStorageCapacityError):
    """An ordinary backup exceeds the same byte limit enforced on restore."""


class ContestAuditBackupIntegrityError(ValueError):
    """The consistent backup copy failed private U05 history verification."""


def _check_audit_backup_capacity(connection: sqlite3.Connection) -> None:
    # SQLite page count includes all sessions, worlds, sources, indices and
    # freelist pages, not just payload bytes. It is the consistent backup size.
    pages = connection.execute("PRAGMA page_count").fetchone()[0]
    page_size = connection.execute("PRAGMA page_size").fetchone()[0]
    if pages * page_size <= MAX_DATABASE_BACKUP_BYTES:
        return
    # A backup can be made directly from an untouched v7 database.
    contest = (" OR contest_audit_json IS NOT NULL OR contest_audit_action_id IS NOT NULL "
               "OR contest_audit_commitment IS NOT NULL"
               if connection.execute("PRAGMA user_version").fetchone()[0] >= 8 else "")
    composition = (" OR composition_audit_json IS NOT NULL "
                   "OR composition_audit_action_id IS NOT NULL "
                   "OR composition_audit_commitment IS NOT NULL"
                   if connection.execute("PRAGMA user_version").fetchone()[0] >= 9 else "")
    accepted_state = (" OR accepted_state_commitment IS NOT NULL"
                      if connection.execute("PRAGMA user_version").fetchone()[0] >= 10 else "")
    if (connection.execute("PRAGMA user_version").fetchone()[0]>=15
        and connection.execute("SELECT 1 FROM legacy_recovery_upgrades LIMIT 1").fetchone()):
        raise AuditStorageCapacityError("Recovery review save exceeds supported backup capacity")
    if connection.execute(
        "SELECT 1 FROM session_turns WHERE graded_audit_json IS NOT NULL "
        "OR graded_audit_action_id IS NOT NULL OR graded_audit_commitment IS NOT NULL"
        + contest + composition + accepted_state + " LIMIT 1"
    ).fetchone() is not None:
        raise AuditStorageCapacityError("Private audit save exceeds supported backup capacity")


@contextmanager
def get_connection(*, read_only: bool = False) -> Iterator[sqlite3.Connection]:
    # Eden is a single-user local application. Serialize database lifecycle operations
    # so an atomic restore cannot replace the file while another request has it open.
    with DATABASE_LOCK:
        database_path = get_database_path()
        if read_only:
            if not database_path.is_file():
                raise ValueError("read-only database does not exist")
            connection = sqlite3.connect(database_path.as_uri() + "?mode=ro", uri=True, timeout=15)
        else:
            database_path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(str(database_path), timeout=15)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA busy_timeout = 15000")
            if read_only:
                connection.execute("PRAGMA query_only = ON")
                if int(connection.execute("PRAGMA user_version").fetchone()[0]) != CURRENT_SCHEMA_VERSION:
                    raise ValueError("read-only preview requires an initialized current database")
            else:
                connection.execute("PRAGMA journal_mode = WAL")
                _ensure_schema(connection)
            yield connection
            if connection.total_changes and connection.in_transaction:
                _check_audit_backup_capacity(connection)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


def create_database_backup() -> bytes:
    """Create a consistent SQLite backup, including committed WAL contents."""
    with DATABASE_LOCK:
        database_path = get_database_path()
        database_path.parent.mkdir(parents=True, exist_ok=True)
        if not database_path.exists():
            with get_connection():
                pass

        with tempfile.TemporaryDirectory(
            prefix=".eden-backup-", dir=str(database_path.parent)
        ) as temporary_directory:
            backup_path = Path(temporary_directory) / "project-eden.sqlite3"
            source = sqlite3.connect(str(database_path), timeout=15)
            destination = sqlite3.connect(str(backup_path), timeout=15)
            try:
                source.backup(destination)
                destination.commit()
                # Validate the actual consistent copy, never migrate or modify
                # the live database during export. Preserve untouched old
                # databases (including v7, which has no contest audit columns).
                version = destination.execute("PRAGMA user_version").fetchone()[0]
                if version >= 7:
                    _check_audit_backup_capacity(destination)
                # Check the actual standalone file, including ordinary saves.
                # SQLite is committed and no other writer can grow this private copy.
                # Avoid reading an oversized file into memory or advertising it
                # as a backup the restore endpoint will reject on size alone.
                if backup_path.stat().st_size > MAX_DATABASE_BACKUP_BYTES:
                    raise BackupExportCapacityError("Database backup exceeds the restore size limit")
                if version >= 8:
                    from app.repositories.contest_audits import validate_saved_contest_audits
                    try:
                        validate_saved_contest_audits(destination)
                    except (sqlite3.DatabaseError, ValueError, TypeError, KeyError,
                            OverflowError, RecursionError):
                        raise ContestAuditBackupIntegrityError(
                            "Private contest backup history is invalid") from None
                if version>=15:
                    from app.services.legacy_recovery_review import validate_saved
                    try:
                        _validate_legacy_recovery_table(destination)
                        validate_saved(destination)
                    except (sqlite3.DatabaseError,ValueError,TypeError,KeyError,OverflowError,RecursionError):
                        raise LegacyRecoveryBackupIntegrityError("旧档升级凭证无效，未生成备份。") from None
                if version>=12:
                    from app.repositories.npl3_checkpoints import validate_saved_checkpoints
                    validate_saved_checkpoints(destination)
                if version >= 9:
                    from app.repositories.composition_audits import (
                        validate_saved_composition_audits,
                    )
                    try:
                        validate_saved_composition_audits(destination)
                    except (sqlite3.DatabaseError, ValueError, TypeError, KeyError,
                            OverflowError, RecursionError):
                        raise ContestAuditBackupIntegrityError(
                            "Private composition backup history is invalid") from None
            finally:
                destination.close()
                source.close()
            return backup_path.read_bytes()


def _preserve_technical_floors_before_restore(connection: sqlite3.Connection) -> None:
    """Archive readable accounting and request fences before replacing game SQLite.

    The independent ledger is not copied into a fictional backup. No player
    prose, world snapshots, or raw request IDs enter it. A damaged old game row
    cannot manufacture financial evidence or prevent recovery of valid rows.
    """
    from app.services.model_attempts import preserve_account_floor, archive_restored_requests
    from app.services.ure_recipe_preview_usage import preserve_before_database_restore
    from app.domain.runtime import load_persisted_runtime_metadata
    from app.services.wcs_tasks import Task
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "game_sessions" in tables:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(game_sessions)")}
        if "world_state_json" in columns:
            runtime_column = "runtime_metadata_json" if "runtime_metadata_json" in columns else "NULL"
            for sid, turn_count, raw_state, raw_runtime in connection.execute(
                    f"SELECT id,turn_count,world_state_json,{runtime_column} FROM game_sessions"):
                try:
                    metadata = (load_persisted_runtime_metadata(raw_runtime) if raw_runtime is not None
                                else runtime_metadata_from_legacy_payload(json.loads(raw_state)))
                except (ValueError, TypeError, KeyError, OverflowError):
                    logging.getLogger(__name__).warning("Unreadable legacy runtime row during backup restore")
                    continue
                preserve_account_floor("saved", sid, float(metadata.budget.spent_usd),
                                       metadata.budget.unpriced_calls)
                try:
                    preserve_before_database_restore(sid, metadata, turn_count)
                except (ValueError, TypeError, KeyError):
                    # Keep the original journal intact; never silently zero it.
                    logging.getLogger(__name__).warning("Unreadable preview journal retained during restore")
    if "session_turns" in tables:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(session_turns)")}
        if {"session_id","request_id"} <= columns:
            archive_restored_requests(connection.execute(
                "SELECT session_id,request_id FROM session_turns WHERE request_id IS NOT NULL"))
    if "npl3_rewound_requests" in tables:
        archive_restored_requests(connection.execute("SELECT session_id,request_id FROM npl3_rewound_requests"))
    if "wcs_tasks" in tables:
        for task_id, raw in connection.execute("SELECT id,payload_json FROM wcs_tasks"):
            try:
                task = Task.model_validate_json(raw)
                if task.task_id != task_id:
                    raise ValueError("task identity mismatch")
            except (ValueError, TypeError, KeyError):
                logging.getLogger(__name__).warning("Unreadable legacy WCS accounting during restore")
                continue
            charged = sum(c.reserved if c.source == "reserved" else c.charged for c in task.charges)
            preserve_account_floor("wcs", task_id, charged / 1e8)


def restore_database_backup(data: bytes) -> int:
    """Validate, migrate if supported, and atomically replace the local save database."""
    global _DATABASE_GENERATION
    if not data:
        raise ValueError("备份文件为空。")
    if len(data) > MAX_DATABASE_BACKUP_BYTES:
        raise ValueError("备份文件超过 100 MB 限制。")

    database_path = get_database_path()
    database_path.parent.mkdir(parents=True, exist_ok=True)

    with DATABASE_LOCK:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".eden-restore-", suffix=".sqlite3", dir=str(database_path.parent)
        )
        os.close(descriptor)
        temporary_path = Path(temporary_name)

        try:
            temporary_path.write_bytes(data)
            connection = sqlite3.connect(str(temporary_path), timeout=15)
            try:
                integrity = connection.execute("PRAGMA quick_check").fetchone()
                if integrity is None or integrity[0] != "ok":
                    raise ValueError("备份数据库完整性检查未通过。")

                tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    ).fetchall()
                }
                if not REQUIRED_BACKUP_TABLES.issubset(tables):
                    raise ValueError("文件不是有效的 Project Eden 数据库备份。")

                version = int(connection.execute("PRAGMA user_version").fetchone()[0])
                if version < 1 or version > CURRENT_SCHEMA_VERSION:
                    raise ValueError("备份数据库版本不兼容，当前版本无法安全恢复。")

                connection.execute("PRAGMA foreign_keys = ON")
                if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise ValueError("备份数据库包含无效的存档关联，已拒绝恢复。")

                _ensure_schema(connection)
                if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise ValueError("备份数据库迁移后完整性检查未通过。")
                if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise ValueError("备份数据库迁移后关联检查未通过。")

                # Validate the exact authority/projection boundary before
                # replacing the live database. Do not rewrite backup rows:
                # legacy NULL imports and projection repair remain lazy.
                for raw_state, raw_metadata in connection.execute(
                    "SELECT world_state_json, runtime_metadata_json FROM game_sessions"
                ):
                    state_payload, metadata, _ = decode_runtime_snapshot(raw_state, raw_metadata)
                    if metadata is not None:
                        WorldState.model_validate(state_payload)
                    else:
                        # v3/v4 backups may contain old world snapshots; validate
                        # only runtime import fields here, keeping their original
                        # schema-only restore semantics.
                        runtime_metadata_from_legacy_payload(state_payload)

                validate_saved_reviews(connection)
                from app.services.legacy_recovery_review import validate_saved
                try:
                    validate_saved(connection)
                except (ValueError, TypeError, KeyError):
                    raise ValueError("备份中的旧档升级凭证无效，已拒绝恢复。") from None
                from app.repositories.appearances import validate_saved_appearances
                validate_saved_appearances(connection)
                from app.repositories.graded_audits import validate_saved_graded_audits
                try:
                    validate_saved_graded_audits(connection)
                    from app.repositories.contest_audits import validate_saved_contest_audits
                    validate_saved_contest_audits(connection)
                    from app.repositories.composition_audits import (
                        validate_saved_composition_audits,
                    )
                    validate_saved_composition_audits(connection)
                    from app.repositories.npl3_checkpoints import validate_saved_checkpoints
                    validate_saved_checkpoints(connection)
                    from app.services.wcs_tasks import validate_saved_tasks
                    validate_saved_tasks(connection)
                    _check_audit_backup_capacity(connection)
                except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
                    # Private codec/parser failures may include original inputs.
                    raise ValueError("备份私有检定证据无效或超出容量限制，已拒绝恢复。") from None
                # Opt-in cohort records are not generic JSON: reject corrupted
                # allocations before replacing the live database. Legacy rows
                # are untouched. Imports stay local to avoid a dependency cycle.
                from app.schemas import WorldDefinition
                from app.services.ure_cohort_initialization import validate_cohort_review_binding, validate_cohort_snapshot
                from app.services.ure_initialization import validate_initialization_review_binding
                for raw_world, raw_state, raw_metadata, review_json in connection.execute(
                    "SELECT w.world_json, s.world_state_json, s.runtime_metadata_json, r.receipt_json "
                    "FROM game_sessions s JOIN worlds w ON w.id=s.world_id "
                    "LEFT JOIN world_reviews r ON r.world_id=w.id "
                    "WHERE instr(w.world_json, 'eden_ure_initialization') > 0 "
                    "OR instr(w.world_json, 'ure-cohort-initialization') > 0 "
                    "OR instr(w.world_json, 'eden_ure_cohort_definition') > 0 "
                    "OR instr(s.world_state_json, 'eden_ure_cohort_ledger') > 0 "
                    "OR instr(s.world_state_json, 'ure_cohort_member_fact') > 0"
                ):
                    world = WorldDefinition.model_validate_json(raw_world)
                    receipt = WorldReviewReceipt.model_validate_json(review_json) if review_json else None
                    validate_initialization_review_binding(world, receipt)
                    validate_cohort_review_binding(world, receipt)
                    state_payload, _, _ = decode_runtime_snapshot(raw_state, raw_metadata)
                    validate_cohort_snapshot(world, WorldState.model_validate(state_payload))

                session_count = int(
                    connection.execute("SELECT COUNT(*) FROM game_sessions").fetchone()[0]
                )
                connection.execute("PRAGMA journal_mode = DELETE")
                connection.commit()
            except sqlite3.DatabaseError:
                raise ValueError("备份文件不是有效的 SQLite 数据库。") from None
            finally:
                connection.close()

            # Checkpoint and close the active database before replacing it. The process
            # lock ensures no other Eden request can hold an open application connection.
            if database_path.exists():
                current = sqlite3.connect(str(database_path), timeout=15)
                try:
                    current.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    _preserve_technical_floors_before_restore(current)
                finally:
                    current.close()

            for suffix in ("-wal", "-shm"):
                sidecar = Path(str(database_path) + suffix)
                if sidecar.exists():
                    sidecar.unlink()

            os.replace(temporary_path, database_path)
            # Advance immediately after successful replacement while still
            # holding DATABASE_LOCK, before any subsequent cleanup.
            _DATABASE_GENERATION += 1
            return session_count
        finally:
            if temporary_path.exists():
                temporary_path.unlink()
            for suffix in ("-wal", "-shm"):
                sidecar = Path(str(temporary_path) + suffix)
                if sidecar.exists():
                    sidecar.unlink()
