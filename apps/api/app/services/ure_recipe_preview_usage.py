"""F4 usage incurred by read-only U11 previews.

SQLite is never written by a preview. A bounded, content-free sidecar records
only normalized F4 entries until the next accepted saved turn atomically folds
them into the existing ledger. A leftover journal after a successful commit is
recognized by its unique entry IDs, not charged again. An incompatible restored
save fails closed instead of silently dropping incurred costs.

Single-process local API; previews and pending journals use an exclusive lease.
Ordinary turns without pending usage retain existing CAS concurrency.
"""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from secrets import token_hex
from threading import RLock
import json
import os
import tempfile

from app.database import get_database_path
from app.domain.runtime import SessionRuntimeMetadata, runtime_continues, validate_runtime_money
from app.services.budget_manager import prepare_runtime_budget
from app.services.usage_tracking import append_runtime_usage
from app.services.model_attempts import (receipt_belongs_to_save, preview_archived,
                                         archive_preview, preserve_account_floor)
from app.services.ure_dynamic_recipe import RUNTIME_FIELDS

MAX_PENDING = 64
MAX_JOURNAL_BYTES = 512 * 1024
_LOCK = RLock()
_ACTIVE = {}
_EXCLUSIVE = set()


def _key(session_id):
    return (str(get_database_path()), session_id)


@contextmanager
def saved_turn_lease(session_id, *, exclusive=False):
    key = _key(session_id)
    with _LOCK:
        exclusive = exclusive or _path(session_id).exists()
        if key in _EXCLUSIVE or (exclusive and _ACTIVE.get(key, 0)):
            raise ValueError("saved turn already in progress")
        _ACTIVE[key] = _ACTIVE.get(key, 0) + 1
        if exclusive:
            _EXCLUSIVE.add(key)
    try:
        yield
    finally:
        with _LOCK:
            _ACTIVE[key] -= 1
            if not _ACTIVE[key]:
                del _ACTIVE[key]
            if exclusive:
                _EXCLUSIVE.discard(key)


def _path(session_id):
    db = get_database_path()
    name = sha256(session_id.encode("utf-8")).hexdigest()
    return db.with_name(db.name + ".u11-usage") / (name + ".json")


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()


def _snapshot(session):
    return _digest([session["world"].model_dump(mode="json"),
                    session["world_state"].model_dump(mode="json", exclude=RUNTIME_FIELDS)])


def _load(path):
    if not path.exists():
        return None
    if path.stat().st_size > MAX_JOURNAL_BYTES:
        raise ValueError("preview usage journal too large")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (type(data) is not dict or set(data) != {"version", "snapshot", "base", "pending", "requests"}
                or data["version"] != 1 or type(data["requests"]) is not list
                or len(data["requests"]) > MAX_PENDING
                or any(type(key) is not str or len(key) != 64 for key in data["requests"])):
            raise ValueError("invalid preview usage journal")
        return data
    except (OSError, ValueError, TypeError) as exc:
        raise ValueError("cannot read preview usage journal") from exc


def _write(path, data):
    raw = json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    if len(raw.encode("ascii")) > MAX_JOURNAL_BYTES:
        raise ValueError("preview usage journal too large")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=path.parent,
                                         prefix=".pending-", delete=False) as stream:
            temp = Path(stream.name)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None and temp.exists():
            temp.unlink()


def load_pending(session_id, session):
    """Return detached pending metadata plus a journal record, if any."""
    path = _path(session_id)
    data = _load(path)
    prior = session["runtime_metadata"]
    if data is None:
        return prior, None
    base = SessionRuntimeMetadata.model_validate(data["base"])
    pending = SessionRuntimeMetadata.model_validate(data["pending"])
    validate_runtime_money(base)
    validate_runtime_money(pending)
    added = pending.total_calls - base.total_calls
    if not 0 <= added <= MAX_PENDING or (added == 0 and not data["requests"]):
        raise ValueError("invalid preview usage count")
    entries = pending.usage_ledger[-added:] if added else []
    ids = {entry.id for entry in entries}
    if len(ids) != added or any(not (entry.id.startswith("u11-preview-") or
            (entry.id.startswith("model-attempt-") and receipt_belongs_to_save(entry.id, session_id))) for entry in entries):
        raise ValueError("invalid preview usage identities")
    # A crash after the SQLite commit but before journal cleanup is harmless.
    committed = {entry.id: entry for entry in prior.usage_ledger}
    if entries and all(committed.get(entry.id) == entry for entry in entries):
        path.unlink(missing_ok=True)
        return prior, None
    # A zero-usage journal carries request identities only. Once the save
    # advances, these identities expire; there is no provider charge to recover.
    if not entries and data["snapshot"] != _snapshot(session):
        path.unlink(missing_ok=True)
        return prior, None
    if prior != base or data["snapshot"] != _snapshot(session):
        # A database restore may invalidate the fictional snapshot, never the
        # independent technical charges. Only discard an exact archived
        # legacy journal or one backed completely by verified real receipts.
        if preview_archived(session_id, data) or (entries and all(
                entry.id.startswith("model-attempt-") and receipt_belongs_to_save(entry.id, session_id)
                for entry in entries)
                and runtime_continues(base, pending, entries[0].turn_index)):
            preserve_account_floor("saved", session_id, float(pending.budget.spent_usd),
                                   pending.budget.unpriced_calls)
            archive_preview(session_id, data)
            path.unlink(missing_ok=True)
            return prior, None
        raise ValueError("preview usage belongs to another save revision")
    if not runtime_continues(base, pending, session["turn_count"] + 1):
        raise ValueError("preview usage belongs to another save revision")
    refreshed = prepare_runtime_budget(pending, session["turn_count"])
    if refreshed.budget != pending.budget:
        if entries:
            raise ValueError("budget settings changed with pending preview usage")
        # Request-only journals contain no incurred charges. Refresh the
        # detached budget and preserve the replay fence across setting changes.
        pending=refreshed
    return pending, data


def check_preview_capacity(session, pending, journal, request_id, *, reserve=1):
    if type(reserve) is not int or not 1 <= reserve <= MAX_PENDING:
        raise ValueError("invalid preview usage reservation")
    pending_calls = pending.total_calls - session["runtime_metadata"].total_calls
    if pending_calls + reserve > MAX_PENDING:
        raise ValueError("preview usage capacity reached; commit a game turn first")
    if journal is not None and request_id is not None:
        if _digest(request_id) in journal["requests"]:
            raise ValueError("preview request already processed; use a new request identity")
        if len(journal["requests"]) >= MAX_PENDING:
            raise ValueError("preview request capacity reached; commit a game turn first")


def store_preview_usage(session_id, session, pending, journal, request_id, route,
                        *, runtime_metadata=None):
    prior = session["runtime_metadata"]
    next_turn_index = session["turn_count"] + 1
    if runtime_metadata is not None:
        candidate = runtime_metadata.model_copy(deep=True)
        added = candidate.total_calls - pending.total_calls
        if added < 0:
            raise ValueError("preview runtime call count moved backwards")
        if added > MAX_PENDING - (pending.total_calls - prior.total_calls):
            raise ValueError("preview usage capacity reached; commit a game turn first")
        if not runtime_continues(pending, candidate, next_turn_index):
            raise ValueError("invalid candidate preview runtime continuation")
        if added:
            entries = candidate.usage_ledger[-added:]
            if len(entries) != added:
                raise ValueError("preview runtime entries are incomplete")
            for entry in entries:
                if not entry.id.startswith("model-attempt-"):
                    entry.id = "u11-preview-" + token_hex(16)
        elif request_id is None:
            return pending
        elif pending.total_calls==prior.total_calls:
            candidate=prepare_runtime_budget(candidate,session["turn_count"])
    else:
        attempts = getattr(route, "semantic_attempts", ()) if route is not None else ()
        if not attempts and route is not None and (
                route.usage is not None or route.estimated_cost_usd is not None):
            attempts = (("jev", route.model, route.usage, route.estimated_cost_usd),)
        if not attempts and request_id is None:
            return pending
        candidate = prepare_runtime_budget(pending, session["turn_count"])
        for provider, model, usage, cost in attempts:
            before = candidate.total_calls
            append_runtime_usage(candidate, turn_index=next_turn_index, provider=provider,
                                 task_type="action_routing", model=model, usage=usage,
                                 estimated_cost_usd=cost)
            if candidate.total_calls > before and not candidate.usage_ledger[-1].id.startswith("model-attempt-"):
                candidate.usage_ledger[-1].id = "u11-preview-" + token_hex(16)
        added = candidate.total_calls - pending.total_calls
        if added < 0:
            raise ValueError("preview usage call count moved backwards")
        if added > MAX_PENDING - (pending.total_calls - prior.total_calls):
            raise ValueError("preview usage capacity reached; commit a game turn first")
        if not runtime_continues(pending, candidate, next_turn_index):
            raise ValueError("invalid preview usage continuation")

    validate_runtime_money(candidate)
    if not runtime_continues(prior, candidate, next_turn_index):
        raise ValueError("invalid preview runtime continuation")
    requests = list(journal["requests"]) if journal is not None else []
    if request_id is not None:
        digest = _digest(request_id)
        if digest in requests:
            raise ValueError("preview request already billed; use a new request identity")
        if len(requests) >= MAX_PENDING:
            raise ValueError("preview request capacity reached; commit a game turn first")
        requests.append(digest)
    _write(_path(session_id), {"version": 1, "snapshot": _snapshot(session),
                              "base": prior.model_dump(mode="json"),
                              "pending": candidate.model_dump(mode="json"),
                              "requests": requests})
    return candidate


def preserve_before_database_restore(session_id, prior, turn_count):
    """Validate the old preview journal before its game snapshot disappears."""
    data = _load(_path(session_id))
    if data is None:
        return
    base = SessionRuntimeMetadata.model_validate(data["base"])
    pending = SessionRuntimeMetadata.model_validate(data["pending"])
    validate_runtime_money(base)
    validate_runtime_money(pending)
    added = pending.total_calls - base.total_calls
    if not 0 <= added <= MAX_PENDING:
        raise ValueError("invalid preview usage before restore")
    entries = pending.usage_ledger[-added:] if added else []
    if not (prior == base and runtime_continues(base, pending, turn_count + 1)):
        committed = {entry.id: entry for entry in prior.usage_ledger}
        if not (entries and all(committed.get(entry.id) == entry for entry in entries)):
            return
    preserve_account_floor("saved", session_id, float(pending.budget.spent_usd),
                           pending.budget.unpriced_calls)
    archive_preview(session_id, data)


def clear_committed(session_id, journal):
    # This runs only after append_turn returned a committed revision. If cleanup
    # fails, next read verifies retained IDs instead of double billing.
    if journal is not None:
        try:
            _path(session_id).unlink(missing_ok=True)
        except OSError:
            pass


def usage_summary(metadata, prior):
    return {"total_calls": metadata.total_calls,
            "pending_calls": metadata.total_calls - prior.total_calls,
            "total_estimated_cost_usd": metadata.total_estimated_cost_usd,
            "unpriced_calls": metadata.unpriced_calls,
            "budget_spent_usd": metadata.budget.spent_usd,
            "budget_unpriced_calls": metadata.budget.unpriced_calls}
