"""URE 2.0 U10 resumable composition activity state (WorldState schema 17).

A recipe may take more than one turn: a Progress or Evolution node pauses at a
material boundary, a 720-minute turn budget is reached, or the player must choose.
Without a real cursor, a resumed turn would recompute the already settled upstream
production/allocation and charge it twice. A leaf carry alone cannot prevent that,
because it records the remainder of one attribute, not which nodes already ran.

This module owns exactly ONE protected WorldState field:
``ure_composition_checkpoints_json``. It is a strict, versioned, bounded document
(no shadow store). It reuses the U06/U09 leaf checkpoint authority for balances and
carry and never duplicating them; the cursor is scheduling state only.

Contract:
- the document is written only by trusted backend code (F3 / repository), never by
  a model proposal
- a stale review, config, owner or scope cannot silently restart or replay a
  completed node: loading revalidates the exact binding and refuses, preserving
  the old state and explaining that review is needed
- a completed activity keeps a terminal marker so an accidental duplicate resume
  is refused; a genuinely fresh repeat needs a new authorized invocation
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from hashlib import sha256

CHECKPOINT_VERSION = 2
LEGACY_CHECKPOINT_VERSION = 1
FIELD_NAME = "ure_composition_checkpoints_json"
MAX_DOCUMENT_BYTES = 128 * 1024
MAX_ACTIVITIES = 64
MAX_CURSOR = 512
MAX_RECIPE_NODES = 32
MAX_BRANCHES = 16
MAX_NODE_INSTANCES = MAX_RECIPE_NODES * 16
STATUSES = ("ongoing", "paused", "completed", "failed", "partial")


class CompositionCheckpointError(ValueError):
    """A malformed, stale or unsupported composition checkpoint document."""


def _require(condition, reason):
    if not condition:
        raise CompositionCheckpointError(reason)


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
                             separators=(",", ":"), allow_nan=False)
                  .encode("ascii")).hexdigest()


def _canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _is_digest(value):
    return (type(value) is str and len(value) == 64
            and all(c in "0123456789abcdef" for c in value))


def _is_key(value, limit=96):
    return (type(value) is str and 1 <= len(value) <= limit and value.isascii()
            and all(c.isalnum() or c in "_-:." for c in value))


@dataclass(frozen=True)
class ActivityCheckpoint:
    """One in-flight or terminal recipe activity.

    ``cursor`` is the ordered tuple of completed node-instance keys
    ``"<node_id>#<instance>"``. ``continuation`` holds the per-node scheduling
    facts a paused node needs to resume (for example the current group index and
    the remaining repeat count), keyed by node id. Balances and carry live in the
    U06/U09 documents, never here.
    """

    activity_id: str
    world_id: str
    scope: tuple[str, str]
    actor_key: str
    source_rule_id: str
    review_revision: str
    recipe_id: str
    recipe_digest: str
    dependency_digest: str
    status: str
    cursor: tuple[str, ...] = ()
    decisions: tuple[tuple[str, bool], ...] = ()
    skipped: tuple[str, ...] = ()
    continuation: tuple[tuple[str, int], ...] = ()
    windows: tuple[tuple[str, int, int], ...] = ()
    baseline_minute: int = 0
    elapsed_minutes: int = 0
    turn_index: int = 0
    pending_decision: str | None = None
    stop_reason: str = ""

    def __post_init__(self):
        _require(_is_key(self.activity_id), "invalid activity id")
        _require(type(self.world_id) is str and 1 <= len(self.world_id) <= 128,
                 "invalid activity world")
        _require(type(self.scope) is tuple and len(self.scope) == 2
                 and self.scope[0] in ("saved", "ephemeral")
                 and type(self.scope[1]) is str and 1 <= len(self.scope[1]) <= 128,
                 "invalid activity scope")
        _require(_is_key(self.actor_key), "invalid activity actor")
        _require(_is_key(self.source_rule_id), "invalid activity source rule")
        _require(_is_digest(self.review_revision), "invalid activity review revision")
        _require(_is_key(self.recipe_id), "invalid activity recipe id")
        _require(_is_digest(self.recipe_digest), "invalid activity recipe digest")
        _require(_is_digest(self.dependency_digest), "invalid activity dependency digest")
        _require(self.status in STATUSES, "invalid activity status")
        _require(type(self.cursor) is tuple and len(self.cursor) <= MAX_CURSOR,
                 "invalid activity cursor")
        for item in self.cursor:
            _require(type(item) is str, "invalid activity cursor entry")
            node_id, separator, raw_index = item.rpartition("#")
            _require(separator == "#" and _is_key(node_id)
                     and 1 <= len(raw_index) <= 2 and raw_index.isdigit()
                     and raw_index == str(int(raw_index))
                     and 0 <= int(raw_index) < 16,
                     "invalid activity cursor entry")
        _require(len(set(self.cursor)) == len(self.cursor),
                 "duplicate activity cursor entry")
        _require(type(self.decisions) is tuple
                 and len(self.decisions) <= MAX_BRANCHES,
                 "invalid activity decisions")
        decision_ids = []
        for item in self.decisions:
            _require(type(item) is tuple and len(item) == 2
                     and _is_key(item[0]) and type(item[1]) is bool,
                     "invalid activity decision")
            decision_ids.append(item[0])
        _require(len(set(decision_ids)) == len(decision_ids),
                 "duplicate activity decision")
        _require(type(self.skipped) is tuple
                 and len(self.skipped) <= MAX_RECIPE_NODES
                 and all(_is_key(item) for item in self.skipped)
                 and len(set(self.skipped)) == len(self.skipped),
                 "invalid activity skipped set")
        _require(type(self.continuation) is tuple
                 and len(self.continuation) <= MAX_RECIPE_NODES,
                 "invalid activity continuation")
        continuation_map = {}
        for item in self.continuation:
            _require(type(item) is tuple and len(item) == 2
                     and _is_key(item[0]) and type(item[1]) is int
                     and 1 <= item[1] <= 16 and item[0] not in continuation_map,
                     "invalid activity continuation entry")
            continuation_map[item[0]] = item[1]
        expected_cursor = {
            f"{node_id}#{index}"
            for node_id, count in continuation_map.items()
            for index in range(count)
        }
        _require(set(self.cursor) == expected_cursor
                 and len(self.cursor) == len(expected_cursor),
                 "activity cursor does not match continuation")
        _require(type(self.windows) is tuple
                 and len(self.windows) <= MAX_RECIPE_NODES,
                 "invalid activity interval windows")
        seen_windows = set()
        for item in self.windows:
            _require(type(item) is tuple and len(item) == 3
                     and _is_key(item[0]) and type(item[1]) is int
                     and type(item[2]) is int and 0 <= item[1] <= item[2]
                     and item[0] not in seen_windows,
                     "invalid activity interval window")
            seen_windows.add(item[0])
        _require(type(self.baseline_minute) is int and self.baseline_minute >= 0,
                 "invalid activity baseline minute")
        _require(type(self.elapsed_minutes) is int and self.elapsed_minutes >= 0,
                 "invalid activity elapsed minutes")
        _require(type(self.turn_index) is int and self.turn_index >= 0,
                 "invalid activity turn index")
        _require(self.pending_decision is None or _is_key(self.pending_decision),
                 "invalid activity pending decision")
        _require(type(self.stop_reason) is str and len(self.stop_reason) <= 240,
                 "invalid activity stop reason")

    @property
    def completed(self):
        return self.status == "completed"

    def body(self):
        return {
            "activity_id": self.activity_id, "world_id": self.world_id,
            "scope": list(self.scope), "actor_key": self.actor_key,
            "source_rule_id": self.source_rule_id,
            "review_revision": self.review_revision,
            "recipe_id": self.recipe_id, "recipe_digest": self.recipe_digest,
            "dependency_digest": self.dependency_digest,
            "status": self.status, "cursor": list(self.cursor),
            "decisions": [[b, h] for b, h in self.decisions],
            "skipped": list(self.skipped),
            "continuation": [[k, v] for k, v in self.continuation],
            "windows": [[node_id, start, end]
                        for node_id, start, end in self.windows],
            "baseline_minute": self.baseline_minute,
            "elapsed_minutes": self.elapsed_minutes,
            "turn_index": self.turn_index,
            "pending_decision": self.pending_decision,
            "stop_reason": self.stop_reason,
        }

    @classmethod
    def from_body(cls, body, *, version=CHECKPOINT_VERSION):
        _require(type(version) is int
                 and version in (LEGACY_CHECKPOINT_VERSION, CHECKPOINT_VERSION),
                 "unsupported activity checkpoint version")
        required = {
            "activity_id", "world_id", "scope", "actor_key", "source_rule_id",
            "review_revision", "recipe_id", "recipe_digest", "dependency_digest",
            "status", "cursor", "decisions", "skipped", "continuation",
            "baseline_minute", "elapsed_minutes", "turn_index", "pending_decision",
            "stop_reason"}
        if version == CHECKPOINT_VERSION:
            required.add("windows")
        _require(type(body) is dict and set(body) == required,
                 "invalid activity checkpoint fields")
        _require(type(body["scope"]) is list and len(body["scope"]) == 2,
                 "invalid activity scope")
        _require(type(body["cursor"]) is list
                 and all(type(i) is str for i in body["cursor"]),
                 "invalid activity cursor")
        _require(type(body["decisions"]) is list, "invalid activity decisions")
        _require(type(body["skipped"]) is list
                 and all(type(i) is str for i in body["skipped"]),
                 "invalid activity skipped set")
        _require(type(body["continuation"]) is list, "invalid activity continuation")
        raw_windows = body.get("windows", [])
        _require(type(raw_windows) is list, "invalid activity interval windows")
        _require(all(type(item) is list and len(item) == 3 for item in raw_windows),
                 "invalid activity interval window")
        return cls(
            activity_id=body["activity_id"], world_id=body["world_id"],
            scope=tuple(body["scope"]), actor_key=body["actor_key"],
            source_rule_id=body["source_rule_id"],
            review_revision=body["review_revision"],
            recipe_id=body["recipe_id"], recipe_digest=body["recipe_digest"],
            dependency_digest=body["dependency_digest"], status=body["status"],
            cursor=tuple(body["cursor"]),
            decisions=tuple((item[0], item[1]) for item in body["decisions"]),
            skipped=tuple(body["skipped"]),
            continuation=tuple((item[0], item[1]) for item in body["continuation"]),
            windows=tuple((item[0], item[1], item[2]) for item in raw_windows),
            baseline_minute=body["baseline_minute"],
            elapsed_minutes=body["elapsed_minutes"],
            turn_index=body["turn_index"],
            pending_decision=body["pending_decision"],
            stop_reason=body["stop_reason"],
        )


def _document(raw):
    """Parse the whole document, failing closed on a present but malformed value."""
    if raw in (None, ""):
        return {}
    if type(raw) is not str:
        raise CompositionCheckpointError("invalid composition checkpoint payload")
    _require(len(raw.encode("utf-8")) <= MAX_DOCUMENT_BYTES,
             "composition checkpoint document exceeds its byte envelope")
    try:
        document = json.loads(raw)
    except (TypeError, ValueError) as error:
        raise CompositionCheckpointError("invalid composition checkpoint document") from error
    _require(type(document) is dict
             and type(document.get("version")) is int
             and document["version"] in
             (LEGACY_CHECKPOINT_VERSION, CHECKPOINT_VERSION),
             "unsupported composition checkpoint document")
    _require(set(document) == {"version", "activities"},
             "unexpected composition checkpoint fields")
    activities = document["activities"]
    _require(type(activities) is list and len(activities) <= MAX_ACTIVITIES,
             "invalid composition activity list")
    entries = {}
    for item in activities:
        entry = ActivityCheckpoint.from_body(item, version=document["version"])
        _require(entry.activity_id not in entries, "duplicate composition activity id")
        entries[entry.activity_id] = entry
    return entries


def decode_activities(entity) -> dict[str, ActivityCheckpoint]:
    """Read every activity from a WorldState (or None), failing closed on corruption.

    ``None``/absent means no activity (legal legacy). A present but unparseable
    document raises, so F3 rejects the turn instead of silently forgetting an
    in-flight cursor and re-running settled nodes.
    """
    return _document(getattr(entity, FIELD_NAME, None))


def prune_completed(entries, *, keep=MAX_ACTIVITIES, pinned=()):
    """Deterministically prune COMPLETE markers only until the table fits.

    A long-lived save legitimately accumulates finished activities. Only an
    inactive marker may be evicted; the accepted turn history and attempt identity
    still own every old execution, so dropping a marker never re-runs one. An
    unfinished authoritative activity is never evicted, and the entry this write is
    committing is never the one evicted -- if the table cannot be reduced below the
    bound without touching either, that is a real capacity error.
    """
    _require(type(entries) is dict, "invalid composition activity table")
    protected = set(pinned)
    if len(entries) <= keep:
        return entries
    for key in sorted(entries):
        if len(entries) <= keep:
            break
        if key in protected:
            continue
        if entries[key].completed:
            del entries[key]
    _require(len(entries) <= keep,
             "composition activity table is full of unfinished activities")
    return entries


def upsert_activity(entries, entry, *, keep=MAX_ACTIVITIES):
    """Insert or replace one activity, then prune only completed markers.

    This is the single canonical write policy shared by every caller that
    materializes the document (F3 cursor commit and the pure ``put_activity``
    helper), so a stale base document can never reintroduce a completed entry or
    exceed the bound.
    """
    _require(type(entry) is ActivityCheckpoint, "typed composition activity required")
    _require(type(entries) is dict, "invalid composition activity table")
    entries[entry.activity_id] = entry
    return prune_completed(entries, keep=keep, pinned=(entry.activity_id,))


def encode_activities(entries, entity, *, pinned=()) -> None:
    """Write activities back onto the entity as one canonical bounded document."""
    entries = prune_completed(entries, pinned=pinned)
    activities = []
    for activity_id in sorted(entries):
        entry = entries[activity_id]
        _require(type(entry) is ActivityCheckpoint and entry.activity_id == activity_id,
                 "typed composition activity required")
        activities.append(entry.body())
    payload = _canonical({"version": CHECKPOINT_VERSION, "activities": activities})
    _require(len(payload.encode("utf-8")) <= MAX_DOCUMENT_BYTES,
             "composition checkpoint document exceeds its byte envelope")
    setattr(entity, FIELD_NAME, payload if activities else None)


def get_activity(entity, activity_id):
    return decode_activities(entity).get(activity_id)


def put_activity(entity, entry):
    """Insert or replace one activity without evicting unfinished work."""
    _require(type(entry) is ActivityCheckpoint, "typed composition activity required")
    entries = upsert_activity(decode_activities(entity), entry)
    encode_activities(entries, entity, pinned=(entry.activity_id,))


def restore_marker(state) -> None:
    """Preserve a present checkpoint field on a migrated v17 state.

    A v16 snapshot that *claims* this previously unknown field must not be
    promoted to authoritative checkpoint, so the migrator drops the field for
    <17 and this helper simply reports that there is nothing to repair.
    """
    return None
