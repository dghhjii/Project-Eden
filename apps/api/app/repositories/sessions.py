from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Literal, TYPE_CHECKING

if TYPE_CHECKING:
    from app.services.state_transition import GradedAuditCapture, ContestAuditCapture

from app.database import get_connection, get_database_generation
from app.compat.legacy_runtime import (
    decode_runtime_snapshot, project_runtime_metadata_to_legacy_state,
    runtime_metadata_from_legacy_state, runtime_metadata_from_legacy_payload,
)
from app.domain.runtime import (
    SessionRuntimeMetadata, load_persisted_runtime_metadata, runtime_continues,
    validate_runtime_money,
)
from app.schemas import DirectorPreference, DirectorStyle, StoryTurn, WorldDefinition, WorldState, StructuredActionSelection
from app.domain.source_provenance import validate_world_source_spans
from app.domain.world_review import WorldReviewReceipt, validate_review_snapshot
from app.services.state_engine import create_initial_world_state, migrate_world_state
from app.services.ure_initialization import apply_reviewed_initialization, validate_initialization_review_binding
from app.services.ure_cohort_initialization import apply_reviewed_cohort, validate_cohort_review_binding
from app.repositories.sources import get_source_index_summary, store_source_document

MAX_STORED_ACTIONS = 2000
_VIEW_PROCESS_EPOCH = uuid.uuid4().hex


def session_view_revision(session_id: str, world_id: str, turn_count: int, generation: int) -> str:
    """Opaque optimistic view token; not an action permission."""
    data = json.dumps([_VIEW_PROCESS_EPOCH, session_id, world_id, turn_count, generation],
                      separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _world_id_of(raw_world_json: str) -> str:
    """The authoritative world id of the immutable stored world row."""
    return WorldDefinition.model_validate_json(raw_world_json).id


def _is_composition_turn(state, turn_index: int) -> bool:
    """True when the accepted state carries a reserved composition parent event.

    This is a semantic classification over the accepted event namespace, not a
    caller boolean or a marker-text bypass. Only the trusted composition path can
    mint a ``turn-N-composition-v2-<digest>`` parent id.
    """
    from app.services.ure_composition_receipts import split_composition_event
    for event in state.events:
        if event.turn_index != turn_index:
            continue
        split = split_composition_event(event.id)
        if split is not None and split[1] is None:
            return True
    return False


def create_session(
    world: WorldDefinition,
    opening_turn: StoryTurn,
    title: str | None = None,
    source_text: str = "",
    source_name: str = "",
    *, review_receipt: WorldReviewReceipt | None = None,
    expected_database_generation: int | None = None,
    construction_task_id: str | None = None,
    opening_validator: Callable[[WorldState], None] | None = None,
) -> dict[str, Any]:
    now = _now()
    session_id = "session-" + uuid.uuid4().hex[:16]
    session_title = (title or world.title or "未命名故事").strip()[:80]
    from app.services.ure_contest_public_runtime import validate_contest_world_binding, validate_contest_snapshot
    validate_contest_world_binding(world, review_receipt)
    from app.services.npl_dsl_compiler import validate_creation
    validate_creation(world, review_receipt)
    validate_world_source_spans(world, source_text)
    if world.initial_relations and review_receipt is None:
        raise ValueError("Initial relations require explicit world review")
    world_json = _json(world.model_dump(mode="json"))
    # A caller or opening generator cannot predeclare a settled result.
    opening_turn = opening_turn.model_copy(update={"story_result": None})
    world_state = create_initial_world_state(world, opening_turn)
    apply_reviewed_initialization(world, world_state, source_text, review_receipt)
    apply_reviewed_cohort(world, world_state, source_text, review_receipt)
    validate_contest_snapshot(world, world_state)
    runtime_metadata = runtime_metadata_from_legacy_state(world_state)
    from app.repositories.npl3_checkpoints import policies as rewind_policies, initialize_opening_loop
    automatic_loop=any(p.reset_trigger is not None for p in rewind_policies(world).values())
    if automatic_loop:
        world_state,_=migrate_world_state(world,world_state.model_dump(mode="json"))
        world_state=project_runtime_metadata_to_legacy_state(world_state,runtime_metadata)
    # Review can inspect this exact initialized snapshot without duplicating
    # calibration, cohort, contest, or loop setup, and before any SQL writes.
    if opening_validator is not None:
        opening_validator(world_state)
    world_record_id = world.id
    source_index = None

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        if expected_database_generation is not None and get_database_generation() != expected_database_generation:
            raise ValueError("Database changed before review confirmation")
        if review_receipt is not None:
            validate_review_snapshot(world_json, review_receipt, source_text, source_name)
            # A confirmed version is a new immutable snapshot, never a shared
            # model-chosen ID that can be reused by a legacy client.
            world_record_id = "reviewed-" + uuid.uuid4().hex
            connection.execute(
                "INSERT INTO worlds (id, title, world_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (world_record_id, world.title, world_json, now, now),
            )
            connection.execute("INSERT INTO world_reviews (world_id, receipt_json) VALUES (?, ?)",
                               (world_record_id, review_receipt.model_dump_json()))
        else:
            existing = connection.execute(
                "SELECT w.world_json, r.world_id AS reviewed FROM worlds w "
                "LEFT JOIN world_reviews r ON r.world_id = w.id WHERE w.id = ?",
                (world_record_id,),
            ).fetchone()
            if existing is not None:
                try:
                    existing_world = WorldDefinition.model_validate(json.loads(existing["world_json"]))
                    existing_canonical_json = _json(existing_world.model_dump(mode="json"))
                except (TypeError, ValueError):
                    existing_canonical_json = existing["world_json"]
                if existing["reviewed"] is not None or existing_canonical_json != world_json:
                    world_record_id = world.id + "-" + uuid.uuid4().hex[:8]
                    existing = None
            if existing is None:
                connection.execute(
                    "INSERT INTO worlds (id, title, world_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                    (world_record_id, world.title, world_json, now, now),
                )
        connection.execute(
            """
            INSERT INTO game_sessions (
                id, world_id, title, current_turn_json, history_json,
                turn_count, world_state_json, created_at, updated_at, runtime_metadata_json
            ) VALUES (?, ?, ?, ?, '[]', 0, ?, ?, ?, ?)
            """,
            (
                session_id,
                world_record_id,
                session_title,
                _json(opening_turn.model_dump(mode="json")),
                _json(world_state.model_dump(mode="json")),
                now,
                now,
                _json(runtime_metadata.model_dump(mode="json")),
            ),
        )
        if automatic_loop:
            initialize_opening_loop(connection,world,session_id,world_state,opening_turn,runtime_metadata)
        source_index = store_source_document(
            connection,
            session_id,
            source_name,
            source_text,
        )
        if review_receipt is not None and source_text and source_index is None:
            raise ValueError("Reviewed source indexing failed")
        if construction_task_id:
            from app.services.wcs_tasks import consume
            consume(connection,construction_task_id,world,review_receipt)
        view_revision = session_view_revision(session_id, world_record_id, 0, get_database_generation())

    return {
        "session_id": session_id,
        "world_id": world_record_id,
        "created_at": now,
        "world_state": world_state,
        "source_index": source_index,
        "view_revision": view_revision,
    }


def list_sessions(limit: int = 50) -> list[dict[str, Any]]:
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT s.id AS session_id, s.world_id, s.title, s.turn_count,
                   s.created_at, s.updated_at, w.title AS world_title
            FROM game_sessions AS s
            JOIN worlds AS w ON w.id = s.world_id
            ORDER BY s.updated_at DESC
            LIMIT ?
            """,
            (max(1, min(limit, 100)),),
        ).fetchall()

    return [dict(row) for row in rows]


def _scene_context(index,action,turn):
    return {"turn":index,"action":("已确认自定义机制配置" if action.strip().startswith("机制 配置 ") else action[:180]),
            "chapter":turn.chapter[:100],"speaker":turn.speaker_name[:80],
            "narration":turn.narration[:600],"dialogue":turn.dialogue[:400]}


def get_session(session_id: str, *, read_only: bool = False, include_recent_scene_history: bool = False) -> dict[str, Any] | None:
    with (get_connection(read_only=True) if read_only else get_connection()) as connection:
        # The first read may import or repair a projection. Serialize the
        # snapshot and optional repair against external SQLite writers too.
        connection.execute("BEGIN" if read_only else "BEGIN IMMEDIATE")
        row = connection.execute(
            """
            SELECT s.*, w.world_json, r.receipt_json AS world_review_json,
                   CASE WHEN r.world_id IS NOT NULL THEN d.source_text END AS review_source_text,
                   CASE WHEN r.world_id IS NOT NULL THEN d.source_name END AS review_source_name
            FROM game_sessions AS s
            JOIN worlds AS w ON w.id = s.world_id
            LEFT JOIN world_reviews AS r ON r.world_id = w.id
            LEFT JOIN source_documents AS d ON d.session_id = s.id
            WHERE s.id = ?
            """,
            (session_id,),
        ).fetchone()
        source_index = get_source_index_summary(connection, session_id)

        if row is None:
            return None

        from app.services.legacy_recovery_review import validate_loaded as validate_legacy_upgrade
        validate_legacy_upgrade(connection,session_id,row["world_id"],row["world_json"])
        world = WorldDefinition.model_validate(json.loads(row["world_json"]))
        review = None
        if row["world_review_json"] is not None:
            review = WorldReviewReceipt.model_validate_json(row["world_review_json"])
            validate_review_snapshot(row["world_json"], review, row["review_source_text"] or "",
                                     row["review_source_name"] or "")
            validate_world_source_spans(world, row["review_source_text"] or "")
        from app.services.npl_dsl_compiler import require_program_review
        require_program_review(world, review)
        validate_initialization_review_binding(world, review)
        validate_cohort_review_binding(world, review)
        from app.services.ure_contest_public_runtime import validate_contest_world_binding, validate_contest_snapshot
        validate_contest_world_binding(world, review)
        raw_state_json = row["world_state_json"]
        raw_metadata = row["runtime_metadata_json"]
        raw_state, metadata, projection_changed = decode_runtime_snapshot(raw_state_json, raw_metadata)
        from app.services.rule_engine import has_directed_contest
        if has_directed_contest(world):
            validate_contest_snapshot(world, WorldState.model_validate(raw_state))
        world_state, migrated = migrate_world_state(world, raw_state)
        # Only SQL NULL authorizes legacy import. Non-NULL metadata was
        # validated before any malformed redundant fields were parsed.
        if metadata is None:
            metadata = runtime_metadata_from_legacy_state(world_state)
        projected_state = project_runtime_metadata_to_legacy_state(world_state, metadata)
        if raw_metadata is None or migrated or projection_changed or projected_state != world_state:
            if read_only:
                raise ValueError("preview requires an already migrated and canonical save")
            repaired = connection.execute(
                """
                UPDATE game_sessions
                SET world_state_json = ?, runtime_metadata_json = ?
                WHERE id = ? AND world_state_json IS ?
                  AND runtime_metadata_json IS ? AND turn_count = ?
                """,
                (
                    _json(projected_state.model_dump(mode="json")),
                    raw_metadata if raw_metadata is not None else _json(metadata.model_dump(mode="json")),
                    row["id"],
                    raw_state_json,
                    raw_metadata,
                    row["turn_count"],
                ),
            )
            if repaired.rowcount != 1:
                raise ValueError("Session snapshot changed during runtime projection repair")
        world_state = projected_state
        from app.repositories.npl3_checkpoints import validate_loop_binding
        validate_loop_binding(connection,row["id"],world,world_state)
        from app.repositories.contest_audits import validate_contest_history
        from app.repositories.composition_audits import (
            validate_composition_history,
        )
        from app.services.validation_context import new_context
        # One explicit context scoped to this read transaction: the composition
        # validator and the merged contest walk read the same immutable bundles
        # and reviewed profile. It is never durable and never authorizes anything.
        context = new_context()
        validate_contest_history(connection, row["id"], world, review,
                                 world_state, int(row["turn_count"]),
                                 context=context)
        # The live load path validates the commitment chain and the last
        # composition turn; the full replay of every retained row belongs to the
        # backup/restore validator, so a long save does not pay O(turns) on load.
        validate_composition_history(connection, row["id"], world, review,
                                     world_state, int(row["turn_count"]),
                                     full=False, context=context)

        current_turn = StoryTurn.model_validate(json.loads(row["current_turn_json"]))
        # Current turn is a presentation snapshot, never a second result authority.
        # Rebuild from the canonical loaded state rather than trusting stale or
        # legacy presentation metadata. No history or stored world facts change.
        from app.services.story_results import project_story_result
        current_turn = current_turn.model_copy(update={
            "story_result": project_story_result(world, world_state),
        })
        history = json.loads(row["history_json"])
        turn_count = int(row["turn_count"])
        recent_scene_history=()
        if include_recent_scene_history:
            # Fetch bounded accepted presentation from the exact same SQLite
            # snapshot as the world. Never restore a prior timeline's deleted rows.
            rows=connection.execute(
                "SELECT turn_index,player_action,turn_json FROM session_turns "
                "WHERE session_id=? AND turn_index<=? ORDER BY turn_index DESC LIMIT 256",
                (session_id,turn_count)).fetchall()
            recent=[]
            for entry in reversed(rows):
                try:
                    scene=StoryTurn.model_validate_json(entry["turn_json"])
                except (ValueError,TypeError):
                    continue
                item = _scene_context(int(entry["turn_index"]),entry["player_action"],scene)
                # Older rows are local retrieval inputs, not extended model
                # context. Keep only quotes and their direct player prompt.
                if item["turn"] <= turn_count - 20:
                    item.pop("narration")
                    item.pop("chapter")
                recent.append(item)
            if not recent or recent[-1]["turn"]!=turn_count:
                recent=recent[-255:]+[_scene_context(turn_count,"",current_turn)]
            recent_scene_history=tuple(recent)
        created_at = row["created_at"]
        updated_at = row["updated_at"]
        # The generation and the snapshot are captured in the same lock scope.
        database_generation = get_database_generation()

    return {
        "session_id": row["id"],
        "world_id": row["world_id"],
        "title": row["title"],
        "world": world,
        "world_review": review,
        "current_turn": current_turn,
        "world_state": world_state,
        "runtime_metadata": metadata,
        "database_generation": database_generation,
        "view_revision": session_view_revision(row["id"], row["world_id"], turn_count, database_generation),
        "source_index": source_index,
        "history": history,
        **({"recent_scene_history":recent_scene_history} if include_recent_scene_history else {}),
        "turn_count": turn_count,
        "created_at": created_at,
        "updated_at": updated_at,
    }


class TurnRequestIdentityError(Exception):
    """An existing request ID cannot submit another authoritative turn."""

    def __init__(
        self,
        code: Literal["request_already_committed", "idempotency_conflict"],
        turn_index: int,
    ) -> None:
        super().__init__(code)
        self.code = code
        self.turn_index = turn_index


def _request_hash(player_action: str, director_preference: DirectorPreference | None = None,
                  structured_action: StructuredActionSelection | None = None,
                  director_style: DirectorStyle = "balanced") -> str:
    # Preserve exact action text and legacy hashes for omitted/null preference.
    # An explicit opt-in changes the semantic request and must not reuse its ID.
    semantic = ({"player_action": player_action} if structured_action is None else
                {"structured_action": structured_action.model_dump(mode="json")})
    if director_preference is not None:
        if director_preference != "no_intervention":
            raise ValueError("unsupported director preference")
        semantic["director_preference"] = director_preference
    if director_style != "balanced":
        semantic["director_style"] = director_style
    payload = json.dumps(
        semantic,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _check_turn_request(
    connection: sqlite3.Connection,
    session_id: str,
    request_id: str,
    request_hash: str,
) -> None:
    abandoned=connection.execute('SELECT turn_index FROM npl3_rewound_requests WHERE session_id=? AND request_id=?',(session_id,request_id)).fetchone()
    if abandoned is not None:
        raise TurnRequestIdentityError('idempotency_conflict',int(abandoned[0]))
    row = connection.execute(
        """
        SELECT turn_index, request_hash
        FROM session_turns
        WHERE session_id = ? AND request_id = ?
        """,
        (session_id, request_id),
    ).fetchone()
    if row is not None:
        code = (
            "request_already_committed"
            if row["request_hash"] == request_hash
            else "idempotency_conflict"
        )
        raise TurnRequestIdentityError(code, int(row["turn_index"]))


def check_turn_request(
    session_id: str, request_id: str, player_action: str,
    *, director_preference: DirectorPreference | None = None,
    director_style: DirectorStyle = "balanced",
    expected_database_generation: int | None = None,
    structured_action: StructuredActionSelection | None = None,
    read_only: bool = False,
) -> bool:
    """Read-only preflight; false means the loaded snapshot was superseded."""
    request_hash = _request_hash(player_action, director_preference, structured_action, director_style)
    with (get_connection(read_only=True) if read_only else get_connection()) as connection:
        if (expected_database_generation is not None
                and get_database_generation() != expected_database_generation):
            return False
        _check_turn_request(connection, session_id, request_id, request_hash)
        return True


def append_turn(
    session_id: str,
    player_action: str,
    turn: StoryTurn,
    history: list[str],
    world_state: WorldState,
    expected_turn_count: int,
    request_id: str | None = None,
    *,
    director_preference: DirectorPreference | None = None,
    director_style: DirectorStyle = "balanced",
    runtime_metadata: SessionRuntimeMetadata | None = None,
    expected_database_generation: int | None = None,
    expected_runtime_metadata: SessionRuntimeMetadata | None = None,
    expected_world_record_id: str | None = None,
    structured_action: StructuredActionSelection | None = None,
    graded_audits: tuple[GradedAuditCapture, ...] = (),
    contest_audits: tuple[ContestAuditCapture, ...] = (),
    composition_audits: tuple = (),
    committed_compacted_state: list[WorldState] | None = None,
) -> int | None:
    request_hash = (_request_hash(player_action, director_preference, structured_action, director_style)
                    if request_id is not None else None)
    now = _now()
    next_turn_index = expected_turn_count + 1
    stored_history = history[-MAX_STORED_ACTIONS:]
    # Saved-turn callers supply the authoritative ledger. Only old internal
    # callers without a ledger use the legacy fields as input.
    if runtime_metadata is None:
        runtime_metadata = runtime_metadata_from_legacy_state(world_state)
    validate_runtime_money(runtime_metadata)
    raw_metadata = _json(runtime_metadata.model_dump(mode="json"))
    runtime_metadata = load_persisted_runtime_metadata(raw_metadata)
    projected_state = project_runtime_metadata_to_legacy_state(world_state, runtime_metadata)

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        # The lifecycle lock is still held by get_connection through commit.
        # Check the restore epoch before consulting the new timeline's ledger.
        if (expected_database_generation is not None
                and get_database_generation() != expected_database_generation):
            return None
        # Recheck before the optimistic turn-count guard so an already committed
        # retry is not incorrectly reported as an unrelated stale turn.
        if request_id is not None and request_hash is not None:
            _check_turn_request(connection, session_id, request_id, request_hash)
        # Do not persist an unchanged or skipped revision as a new turn.
        if projected_state.turn_index != next_turn_index:
            return None
        existing = connection.execute(
            "SELECT s.world_id, s.runtime_metadata_json, s.world_state_json, w.world_json, "
            "r.receipt_json AS world_review_json, d.source_text AS review_source_text, "
            "d.source_name AS review_source_name FROM game_sessions s "
            "JOIN worlds w ON w.id=s.world_id "
            "LEFT JOIN world_reviews r ON r.world_id=w.id "
            "LEFT JOIN source_documents d ON d.session_id=s.id "
            "WHERE s.id=? AND s.turn_count=?",
            (session_id, expected_turn_count),
        ).fetchone()
        if existing is None or (expected_world_record_id is not None and existing["world_id"]!=expected_world_record_id):
            return None
        # Commit exactly the canonical projected snapshot the load path will read
        # back. ``migrate_world_state`` is idempotent and also performs the
        # projection repair that a later read would otherwise apply, so binding the
        # post-state commitment to the value written cannot drift from the value
        # read. This runs under the same CAS transaction.
        world_for_state = WorldDefinition.model_validate_json(existing["world_json"])
        projected_state, _ = migrate_world_state(
            world_for_state, projected_state.model_dump(mode="json"))
        from app.services.npl3_loop_memory import validate_continuation as validate_loop_continuation
        from app.repositories.npl3_checkpoints import policies as rewind_policies,validate_loop_binding,maybe_reset_after_accepted_turn
        previous_state=WorldState.model_validate_json(existing["world_state_json"])
        validate_loop_continuation(previous_state,projected_state)
        from app.services.oae2_lifecycle import validate_continuation as validate_lifecycle_continuation
        validate_lifecycle_continuation(previous_state,projected_state)
        from app.services.oae2_membership import validate_continuation as validate_membership_continuation
        validate_membership_continuation(previous_state,projected_state)
        from app.services.oae2_governance import validate_continuation as validate_governance_continuation
        validate_governance_continuation(previous_state,projected_state,scope=("saved",session_id))
        from app.services.oae2_campaign import validate_continuation as validate_campaign_continuation
        validate_campaign_continuation(previous_state,projected_state)
        from app.services.oae2_opportunity import validate_continuation as validate_opportunity_continuation
        from app.services.oae2_batch import batch_limit
        economic_limit=batch_limit(world_for_state)
        validate_opportunity_continuation(previous_state,projected_state,scope=("saved",session_id),batch_limit=economic_limit)
        from app.services.oae2_order_opportunity import validate_continuation as validate_order_opportunity_continuation
        validate_order_opportunity_continuation(previous_state,projected_state,batch_limit=economic_limit)
        from app.services.oae2_authority import validate_continuation as validate_authority_continuation
        validate_authority_continuation(previous_state,projected_state)
        from app.services.oae2_compaction import validate_continuation as validate_compaction, compact_saved_state
        validate_compaction(previous_state,projected_state)
        from app.services.world_integration import validate_economic_tail
        validate_economic_tail(world_for_state,previous_state,projected_state)
        from app.services.urs_governance import validate_continuation as validate_rights_governance
        validate_rights_governance(world_for_state,previous_state,projected_state)
        automatic_loop=any(p.reset_trigger is not None for p in rewind_policies(world_for_state).values())
        if automatic_loop:
            validate_loop_binding(connection,session_id,world_for_state,previous_state)
        # Recheck the new opt-in ledger against the immutable reviewed world
        # inside the same CAS transaction. Old rows keep their original path.
        from app.services.ure_cohort_initialization import validate_cohort_continuation, _reserved
        if ("ure-cohort-initialization" in existing["world_json"]
                or "eden_ure_cohort_ledger" in existing["world_state_json"]
                or any(_reserved(item) for item in projected_state.entity_states)):
            world = WorldDefinition.model_validate_json(existing["world_json"])
            old_payload, _, _ = decode_runtime_snapshot(existing["world_state_json"], existing["runtime_metadata_json"])
            validate_cohort_continuation(world, WorldState.model_validate(old_payload), projected_state)
        if existing["runtime_metadata_json"] is not None:
            prior = load_persisted_runtime_metadata(existing["runtime_metadata_json"])
            if expected_runtime_metadata is not None and prior != expected_runtime_metadata:
                return None
        else:
            if expected_runtime_metadata is not None:
                # A captured non-NULL authority cannot disappear into import mode.
                return None
            # A direct legacy caller may commit before first read. Its actual
            # stored legacy projection owns historical counters until import.
            # Validate it under the same write lock; never seed from the candidate.
            payload, _, _ = decode_runtime_snapshot(existing["world_state_json"], None)
            prior = runtime_metadata_from_legacy_payload(payload)
        if not runtime_continues(prior, runtime_metadata, next_turn_index):
            return None
        # Encode only from the authoritative stored pre-turn world/state,
        # never from a model, client snapshot or caller-supplied JSON.
        from app.repositories.graded_audits import prepare_committed_graded_audit
        audit_json, audit_action, audit_commitment = prepare_committed_graded_audit(
            session_id, next_turn_index, existing, projected_state, graded_audits)
        from app.repositories.contest_audits import prepare_committed_contest_audit
        contest_json, contest_action, contest_commitment = prepare_committed_contest_audit(
            connection, session_id, next_turn_index, existing, projected_state, contest_audits,
            structured_action=structured_action, player_action=player_action,
            composition_present=_is_composition_turn(projected_state, next_turn_index))
        compacted = False
        if not (graded_audits or contest_audits or composition_audits):
            compacted_state = compact_saved_state(world_for_state, projected_state)
            compacted = compacted_state is not projected_state
            projected_state = compacted_state
        from app.services.turn_state_commitment import build_state_commitment
        world_id = _world_id_of(existing["world_json"])
        # Private per-turn post-state evidence (schema 10). Computed under this
        # transaction from the exact final accepted value the UPDATE below writes,
        # never from a caller/model supplied digest, and before the composition
        # bundle binds it.
        accepted_state_commitment = build_state_commitment(
            world_id, session_id, next_turn_index, projected_state)
        from app.repositories.composition_audits import (
            prepare_committed_composition_audit,
        )
        composition_turn = _is_composition_turn(projected_state, next_turn_index)
        # Semantic classification: a composition turn is a turn whose accepted
        # state carries the reserved parent event this repository can recompute.
        # It is never inferred from caller booleans or marker text.
        if composition_turn != bool(composition_audits):
            raise ValueError("Composition turn/evidence classification mismatch")
        composition_json, composition_action, composition_commitment = (
            prepare_committed_composition_audit(
                connection, session_id, next_turn_index, existing, projected_state,
                composition_audits, post_state_commitment=accepted_state_commitment,
                structured_action=structured_action, player_action=player_action))
        result = connection.execute(
            """
            UPDATE game_sessions
            SET current_turn_json = ?, history_json = ?, turn_count = ?, world_state_json = ?,
                updated_at = ?, runtime_metadata_json = ?
            WHERE id = ? AND turn_count = ?
            """,
            (
                _json(turn.model_dump(mode="json")),
                _json(stored_history),
                next_turn_index,
                _json(projected_state.model_dump(mode="json")),
                now,
                raw_metadata,
                session_id,
                expected_turn_count,
            ),
        )
        if result.rowcount != 1:
            return None

        connection.execute(
            """
            INSERT INTO session_turns (
                session_id, turn_index, player_action, turn_json, created_at,
                request_id, request_hash, graded_audit_json, graded_audit_action_id, graded_audit_commitment,
                contest_audit_json, contest_audit_action_id, contest_audit_commitment,
                composition_audit_json, composition_audit_action_id, composition_audit_commitment,
                accepted_state_commitment
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                next_turn_index,
                player_action[:180],
                _json(turn.model_dump(mode="json")),
                now,
                request_id,
                request_hash,
                audit_json, audit_action, audit_commitment,
                contest_json, contest_action, contest_commitment,
                composition_json, composition_action, composition_commitment,
                accepted_state_commitment,
            ),
        )
        if automatic_loop:
            review=WorldReviewReceipt.model_validate_json(existing["world_review_json"]) if existing["world_review_json"] else None
            if maybe_reset_after_accepted_turn(connection,session_id,world_for_state,previous_state,
                    projected_state,runtime_metadata,now,review):
                from app.database import invalidate_database_generation
                invalidate_database_generation()
                return 0

    if compacted and committed_compacted_state is not None:
        committed_compacted_state.append(projected_state)
    return next_turn_index


def delete_session(session_id: str) -> bool:
    with get_connection() as connection:
        row = connection.execute(
            "SELECT world_id FROM game_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if row is None:
            return False

        connection.execute("DELETE FROM game_sessions WHERE id = ?", (session_id,))
        connection.execute(
            """
            DELETE FROM worlds
            WHERE id = ?
              AND NOT EXISTS (SELECT 1 FROM game_sessions WHERE world_id = ?)
            """,
            (row["world_id"], row["world_id"]),
        )
    return True
