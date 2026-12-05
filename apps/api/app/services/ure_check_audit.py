"""Private U04 historical audit evidence, never an execution or persistence API.

v1 relies on the immutable authoritative WorldDefinition already retained in
the worlds row. It retains only the original actor-only graded settlement
dependencies, not an entire WorldState or a second live state. Actual F2
branch preflight, U02 projection, U03 validation and U01 sampling are rerun
by settle_graded_action. A checksum or matching receipt is correlation,
not a signature, review approval or authority to apply any result.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import re

from app.domain.actions import ActionRequest, ActionProposal, RuleActionPayload
from app.schemas import WorldDefinition, WorldState
from app.services.ure_check_grades import CHECK_FORMULA_VERSION, CHECK_NODE
from app.services.ure_check_runtime import ADAPTER_VERSION, RuntimeGradedReceipt
from app.services.ure_check_settlement import (
    settle_graded_action, outcome_for_grade, graded_event_summary,
)
from app.services.ure_cohort_initialization import (
    REF as COHORT_REF, cohort_ledger, read_cohort_record, _promotion_event_id,
)
from app.services.ure_math import REPLAY_ALGORITHM

AUDIT_VERSION = 1
MAX_GRADED_AUDIT_BYTES = 256 * 1024
_DOMAIN = "eden/ure2/graded-audit-v1"
# U01's maximum rational denominator is less than 10**193. Allow all
# exact supported integers, not a JS number or floating-point approximation.
_MAX_INTEGER_DIGITS = 256
_MAX_DEPTH = 64

_BODY_FIELDS = frozenset({
    "version", "formula_version", "adapter_version", "replay_algorithm",
    "world_id", "world_digest", "scope", "turn_index", "action_id",
    "request", "proposal", "snapshot", "result",
})
_SNAPSHOT_FIELDS = frozenset({
    "schema_version", "turn_index", "day_index", "minute_of_day", "world_time",
    "current_location_id", "entity_attributes", "entity_states", "events",
})


class AuditEvidenceError(ValueError):
    """Safe private failure reason; never include raw evidence in logs/errors."""


@dataclass(frozen=True)
class VerifiedGradedAudit:
    """Detached recomputation result, NOT a WorldState or settlement permission."""

    receipt: RuntimeGradedReceipt
    before_attributes: dict
    after_attributes: dict
    minutes: int
    outcome: str
    digest: str
    action_id: str
    original_turn_index: int
    original_day_index: int
    original_minute_of_day: int
    original_location_id: str
    world_id: str
    session_id: str
    summary: str

    @property
    def grade(self):
        return self.receipt.receipt.grade

    @property
    def event_id(self):
        return self.action_id

    @property
    def turn_index(self):
        return self.original_turn_index + 1


def _require(ok, reason):
    if not ok:
        raise AuditEvidenceError(reason)


def _canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _hash(value):
    return sha256(_canonical(value).encode("ascii")).hexdigest()


def _world_digest(world):
    _require(isinstance(world, WorldDefinition), "authoritative typed audit world required")
    return _hash(["eden/ure2/graded-audit-world-v1", world.model_dump(mode="json")])


def _same(left, right):
    # Python dict equality treats bool as int and integral floats as ints.
    # Compare exact canonical JSON instead, including every receipt field.
    return _canonical(left) == _canonical(right)


def _scope(scope):
    _require(type(scope) is tuple and len(scope) == 2 and scope[0] == "saved"
             and type(scope[1]) is str and 1 <= len(scope[1]) <= 256
             and scope[1].strip() and scope[1].isprintable(),
             "graded audit requires trusted saved scope")


def _action_binding(state, request, proposal):
    _require(isinstance(state, WorldState) and isinstance(request, ActionRequest)
             and isinstance(proposal, ActionProposal)
             and isinstance(proposal.payload, RuleActionPayload)
             and request.requested_by == "player" and request.actor_ref.kind == "character"
             and proposal.action_kind == "player.rule" and not request.evidence_event_ids
             and not any((request.target_refs, request.participant_refs,
                          proposal.target_refs, proposal.participant_refs))
             and request.expected_turn_index == state.turn_index,
             "unsupported graded audit action or original snapshot")
    # Reuse the actual F3 occurrence naming rule. Import lazily so the
    # controller can call this codec from state_transition without a cycle.
    from app.services.state_transition import _safe_id
    event_id = f"turn-{state.turn_index + 1}-rule-{_safe_id(proposal.payload.rule_id)}"[:96]
    _require(request.action_id == proposal.action_id == event_id,
             "graded audit action occurrence mismatch")


def _snapshot(world, state, request):
    """Exactly the mechanical read dependencies of v1 actor-only settlement.

    Keep all materialized actor attributes, not a guessed list of inputs;
    every reachable branch and protected-layer constraint uses this map.
    Existing U03 validation may require its canonical ledger and retained
    promotion events. Other NPCs, hidden narrative, memories, model usage,
    inventory, unrelated events and unrelated extension states are not used
    by this actor-only settlement and are deliberately not archived.
    """
    actor = request.actor_ref.storage_key
    _require(actor in state.entity_attributes, "missing original graded actor attributes")
    ledger = cohort_ledger(world, state)
    states, events = [], []
    if ledger is not None:
        record = read_cohort_record(world)
        relevant_ids = {_promotion_event_id(record, fact.promoted_turn) for fact in ledger.members}
        states = [item.model_dump(mode="json") for item in state.entity_states
                  if item.ref == COHORT_REF]
        events = [event.model_dump(mode="json") for event in state.events
                  if event.id in relevant_ids]
    return {
        "schema_version": state.schema_version,
        "turn_index": state.turn_index,
        "day_index": state.day_index,
        "minute_of_day": state.minute_of_day,
        "world_time": state.world_time,
        "current_location_id": state.current_location_id,
        "entity_attributes": {actor: dict(state.entity_attributes[actor])},
        "entity_states": states,
        "events": events,
    }


def _restore_snapshot(world, raw, request, proposal):
    _require(type(raw) is dict and set(raw) == _SNAPSHOT_FIELDS,
             "invalid graded audit snapshot fields")
    # The ordinary typed schema supplies only neutral, unused defaults.
    # This projection is NEVER handed to a save writer or narrative consumer.
    state = WorldState.model_validate(raw)
    _action_binding(state, request, proposal)
    _require(_same(_snapshot(world, state, request), raw),
             "noncanonical or unexpected graded audit snapshot")
    return state


def _result(receipt, after_attributes, minutes):
    return {
        "receipt": asdict(receipt),
        "after_attributes": dict(after_attributes),
        "minutes": minutes,
        "outcome": outcome_for_grade(receipt.receipt.grade),
    }


def _replay(world, state, request, proposal, scope):
    settled, receipt = settle_graded_action(world, state, request, proposal, scope=scope)
    _require(type(receipt) is RuntimeGradedReceipt and receipt.version == ADAPTER_VERSION
             and receipt.identity.formula_version == CHECK_FORMULA_VERSION
             and receipt.identity.node_id == CHECK_NODE
             and receipt.receipt.grade is not None
             and receipt.prepared.probe.status == "ready",
             "invalid graded audit replay receipt")
    actor = request.actor_ref.storage_key
    _require(type(settled.minutes) is int and settled.minutes >= 0,
             "invalid graded audit replay duration")
    return receipt, dict(settled.state.entities[actor].attributes), settled.minutes


def _body_digest(body):
    return _hash([_DOMAIN, body])


def _encode(world, original_state, request, proposal, scope, receipt,
            after_attributes, consumed_minutes):
    _scope(scope)
    _action_binding(original_state, request, proposal)
    _require(type(receipt) is RuntimeGradedReceipt and type(after_attributes) is dict
             and type(consumed_minutes) is int and consumed_minutes >= 0,
             "actual typed graded receipt and settlement required")
    snapshot = _snapshot(world, original_state, request)
    # Prove that the minimal persisted projection is sufficient now, before
    # returning evidence. Never discard an input which changes the receipt.
    restored = _restore_snapshot(world, snapshot, request, proposal)
    actual, after, minutes = _replay(world, restored, request, proposal, scope)
    _require(receipt == actual and _same(asdict(receipt), asdict(actual))
             and _same(after_attributes, after) and consumed_minutes == minutes,
             "graded audit settlement does not match accepted original receipt")
    body = {
        "version": AUDIT_VERSION, "formula_version": CHECK_FORMULA_VERSION,
        "adapter_version": ADAPTER_VERSION, "replay_algorithm": REPLAY_ALGORITHM,
        "world_id": world.id, "world_digest": _world_digest(world),
        "scope": list(scope), "turn_index": original_state.turn_index + 1,
        "action_id": request.action_id,
        "request": request.model_dump(mode="json"),
        "proposal": proposal.model_dump(mode="json"),
        "snapshot": snapshot, "result": _result(actual, after, minutes),
    }
    payload = _canonical({"body": body, "digest": _body_digest(body)})
    _require(len(payload) <= MAX_GRADED_AUDIT_BYTES, "graded audit evidence exceeds byte limit")
    # Check the exact decoder format as well as the serialized size.
    # This catches a newly introduced unrepresentable input before commit.
    _decode(payload)
    return payload


def encode_graded_audit(world, original_state, request, proposal, *, scope, receipt,
                        after_attributes, consumed_minutes) -> str:
    """Capture after F3 acceptance; caller owns trust and atomic commit.

    The controller must call again from the original authoritative DB
    world/state with the actual F3 capture (or compare these exact bytes).
    Recomputing the same deterministic substream does not consume a draw
    ledger or advance time. This is not a preview or admission helper.
    """
    try:
        return _encode(world, original_state, request, proposal, scope, receipt,
                       after_attributes, consumed_minutes)
    except AuditEvidenceError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        raise AuditEvidenceError("invalid graded audit capture dependencies") from None


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "duplicate graded audit JSON key")
        result[key] = value
    return result


def _parse_int(raw):
    _require(len(raw.lstrip("-")) <= _MAX_INTEGER_DIGITS,
             "graded audit integer exceeds precision bound")
    return int(raw)


def _reject_constant(_):
    raise AuditEvidenceError("nonfinite graded audit JSON number")


def _bounded_depth(value, depth=0):
    _require(depth <= _MAX_DEPTH, "graded audit nesting exceeds bound")
    if type(value) is dict:
        for item in value.values():
            _bounded_depth(item, depth + 1)
    elif type(value) is list:
        for item in value:
            _bounded_depth(item, depth + 1)


def _decode(payload):
    _require(type(payload) is str and 0 < len(payload) <= MAX_GRADED_AUDIT_BYTES
             and payload.isascii(), "missing, oversized or noncanonical graded audit evidence")
    decoded = json.loads(payload, object_pairs_hook=_unique_pairs,
                         parse_int=_parse_int, parse_constant=_reject_constant)
    _bounded_depth(decoded)
    _require(type(decoded) is dict and set(decoded) == {"body", "digest"}
             and type(decoded["body"]) is dict and set(decoded["body"]) == _BODY_FIELDS,
             "invalid graded audit envelope fields")
    body = decoded["body"]
    _require(type(body["version"]) is int and body["version"] == AUDIT_VERSION
             and type(body["formula_version"]) is int
             and body["formula_version"] == CHECK_FORMULA_VERSION
             and type(body["adapter_version"]) is int and body["adapter_version"] == ADAPTER_VERSION
             and body["replay_algorithm"] == REPLAY_ALGORITHM,
             "unsupported graded audit version")
    _require(type(decoded["digest"]) is str and decoded["digest"] == _body_digest(body)
             and _canonical(decoded) == payload,
             "graded audit checksum or canonical encoding mismatch")
    return body, decoded["digest"]


def _verify(world, payload, session_id, turn_index, action_id, expected_receipt_commitment):
    _scope(("saved", session_id))
    _require(type(turn_index) is int and turn_index >= 1
             and type(action_id) is str and 1 <= len(action_id) <= 96,
             "invalid authoritative graded audit row identity")
    body, digest = _decode(payload)
    _require(body["world_id"] == world.id and body["world_digest"] == _world_digest(world)
             and body["scope"] == ["saved", session_id]
             and type(body["turn_index"]) is int and body["turn_index"] == turn_index
             and body["action_id"] == action_id,
             "graded audit world, save, turn or action association mismatch")
    request = ActionRequest.model_validate(body["request"])
    proposal = ActionProposal.model_validate(body["proposal"])
    _require(_same(request.model_dump(mode="json"), body["request"])
             and _same(proposal.model_dump(mode="json"), body["proposal"]),
             "noncanonical graded audit action inputs")
    state = _restore_snapshot(world, body["snapshot"], request, proposal)
    _require(state.turn_index + 1 == turn_index and request.action_id == action_id,
             "graded audit original turn or attempt mismatch")
    from app.services.archival_replay import archival_replay
    with archival_replay():
        receipt, after, minutes = _replay(world, state, request, proposal, ("saved", session_id))
    _require(_same(_result(receipt, after, minutes), body["result"]),
             "graded audit full replay result mismatch")
    if expected_receipt_commitment is not None:
        _require(type(expected_receipt_commitment) is str
                 and re.fullmatch(r"[0-9a-f]{64}", expected_receipt_commitment)
                 and receipt.commitment == expected_receipt_commitment,
                 "graded audit authoritative receipt commitment mismatch")
    return VerifiedGradedAudit(
        receipt, dict(state.entity_attributes[request.actor_ref.storage_key]), after,
        minutes, outcome_for_grade(receipt.receipt.grade), digest, action_id,
        state.turn_index, state.day_index, state.minute_of_day, state.current_location_id,
        world.id, session_id, graded_event_summary(receipt, minutes),
    )


def verify_graded_audit(world, payload, *, session_id, turn_index, action_id,
                        expected_receipt_commitment=None) -> VerifiedGradedAudit:
    """Historical replay using only the immutable saved world and private row.

    Row identity and expected receipt commitment are trusted external
    correlation inputs. A wholly rewritten local DB is not authenticated by
    this checksum. No original state/backup, provider, DB write, or authority.
    """
    try:
        return _verify(world, payload, session_id, turn_index, action_id,
                       expected_receipt_commitment)
    except AuditEvidenceError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        raise AuditEvidenceError("invalid graded audit replay dependencies") from None
