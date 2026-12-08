"""Private U05 accepted evidence codec. Not a review, execution or save API.

The caller supplies the immutable SQL world, independently trusted F5 receipt,
original authoritative state and actual B settlement. Historical verification
reruns the real U05 adapter. Checksums correlate, not authenticate, records.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json
import re

from pydantic import TypeAdapter

from app.domain.actions import ActionRequest, ActionProposal, RuleActionPayload
from app.domain.world_review import WorldReviewReceipt, world_digest
from app.schemas import WorldDefinition, WorldState
from app.services.rule_engine import DirectedContestActionRule
from app.services.ure_contest_adapter import ContestBinding, ContestCandidate, build_contest_candidate
from app.services.ure_contest_channels import CONTEST_FORMULA_VERSION, CONTEST_NODE
from app.services.ure_math import REPLAY_ALGORITHM
from app.services.world_profile import resolve_world_profile

AUDIT_VERSION = 1
MAX_CONTEST_AUDIT_BYTES = 256 * 1024
_DOMAIN = "eden/ure2/contest-audit-v1"
_DISENGAGEMENT_DOMAIN = "eden/ure2/contest-disengagement-audit-v2"
_MAX_INTEGER_DIGITS = 256
_MAX_DEPTH = 64
_BODY_FIELDS = frozenset({
    "version", "formula_version", "adapter_domain", "replay_algorithm",
    "world_id", "world_digest", "review", "scope", "turn_index", "action_id",
    "binding", "request", "proposal", "snapshot", "disengage", "result",
})
_BINDING_TYPE = TypeAdapter(ContestBinding)


class ContestAuditEvidenceError(ValueError):
    """Redacted private failure, never the original payload or Pydantic error."""


@dataclass(frozen=True)
class ContestReplayInputs:
    """Detached historical inputs for integrated C/B revalidation only."""
    original_state: WorldState = field(repr=False)
    binding: ContestBinding = field(repr=False)
    request: ActionRequest = field(repr=False)
    proposal: ActionProposal = field(repr=False)
    disengage: bool


@dataclass(frozen=True)
class VerifiedContestAudit:
    candidate: ContestCandidate
    before_attributes: dict
    after_attributes: dict
    digest: str
    action_id: str
    original_turn_index: int
    original_day_index: int
    original_minute_of_day: int
    original_location_id: str
    world_id: str
    session_id: str
    rule_id: str
    actor_key: str
    target_key: str
    review_revision_id: str
    replay_inputs: ContestReplayInputs = field(repr=False)

    @property
    def minutes(self):
        return self.candidate.result.minutes

    @property
    def outcome(self):
        return self.candidate.result.outcome

    @property
    def writes(self):
        return self.candidate.writes

    @property
    def commitment(self):
        return self.candidate.commitment()

    @property
    def turn_index(self):
        return self.original_turn_index + 1

    @property
    def event_id(self):
        return self.action_id


def _require(ok, reason):
    if not ok:
        raise ContestAuditEvidenceError(reason)


def _canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _hash(value):
    return sha256(_canonical(value).encode("ascii")).hexdigest()


def _same(left, right):
    return _canonical(left) == _canonical(right)


def _scope(scope):
    _require(type(scope) is tuple and len(scope) == 2 and scope[0] == "saved"
             and type(scope[1]) is str and 1 <= len(scope[1]) <= 256
             and scope[1].strip() and scope[1].isprintable(),
             "contest audit requires trusted saved scope")


def _review(world, receipt):
    _require(isinstance(world, WorldDefinition) and type(receipt) is WorldReviewReceipt,
             "contest audit requires authoritative world and saved review receipt")
    checked = WorldReviewReceipt.model_validate_json(receipt.model_dump_json())
    current = checked.history[-1]
    _require(current.origin == "manual_edit" and current.world_sha256 == world_digest(world),
             "contest audit review does not match immutable manual world")
    return {"revision_id": checked.confirmed_revision_id,
            "source_digest": current.source_sha256,
            "receipt_digest": _hash(checked.model_dump(mode="json"))}


def _action_binding(world, state, binding, request, proposal):
    _require(isinstance(state, WorldState) and type(binding) is ContestBinding
             and isinstance(request, ActionRequest) and isinstance(proposal, ActionProposal)
             and isinstance(proposal.payload, RuleActionPayload)
             and request.requested_by == "player" and request.actor_ref.kind == "character"
             and proposal.action_kind == "player.rule"
             and request.expected_turn_index == state.turn_index,
             "unsupported contest audit action or snapshot")
    from app.services.state_transition import _safe_id
    event_id = f"turn-{state.turn_index + 1}-rule-{_safe_id(binding.rule_id)}"[:96]
    _require(request.action_id == proposal.action_id == event_id
             and proposal.payload.rule_id == binding.rule_id
             and not proposal.payload.parameters,
             "contest audit canonical occurrence mismatch")
    package = resolve_world_profile(world.world_bible).rule_package
    rule = package.actions.get(binding.rule_id) if package else None
    _require(isinstance(rule, DirectedContestActionRule),
             "contest audit requires reserved directed rule")
    keys = {(side.entity_key, key)
            for side in (binding.actor, binding.target)
            for key in (side.credits, *(key for ch in side.channels
                                        for key in (ch.progress, ch.protection, ch.carry)))}
    _require({key for _, key in keys} == set(rule.directed_contest.counter_keys),
             "contest audit reserved counter union mismatch")
    return event_id, keys


def _replay(world, state, binding, request, proposal, scope, disengage):
    event_id, keys = _action_binding(world, state, binding, request, proposal)
    _require(type(disengage) is bool, "invalid contest audit decision")
    if disengage:
        from app.services.ure_contest_disengagement import settle_disengagement
        detached, actual = settle_disengagement(world, state, binding, request, proposal, scope=scope)
        owners = (binding.actor.entity_key, binding.target.entity_key)
        before = {k: state.entity_attributes[k] for k in owners}
        return actual, detached.model_dump(mode="json"), before, before
    actual = build_contest_candidate(world, state, binding, request, proposal,
                                     scope=scope, attempt_id=event_id, disengage=False)
    _require(type(actual) is ContestCandidate
             and actual.identity.node_id == CONTEST_NODE
             and actual.identity.formula_version == CONTEST_FORMULA_VERSION
             and type(actual.result.minutes) is int and 0 < actual.result.minutes <= binding.minutes
             and actual.result.minutes == len(actual.result.steps),
             "contest audit requires actual positive-time settlement")
    # Detached verification of the exact two-sided write set. This dictionary
    # is NOT handed to a state writer. B owns the actual settlement.
    before = state.model_dump(mode="json")
    expected = state.model_dump(mode="json")
    attrs = expected["entity_attributes"]
    seen = set()
    for write in actual.writes:
        pair = (write.entity_key, write.attribute)
        _require(pair in keys and pair not in seen
                 and type(write.before) is int and type(write.after) is int
                 and type(attrs[write.entity_key][write.attribute]) is int
                 and attrs[write.entity_key][write.attribute] == write.before,
                 "contest audit write outside exact original counter set")
        seen.add(pair)
        attrs[write.entity_key][write.attribute] = write.after
    _require(seen == keys and any(w.before != w.after for w in actual.writes),
             "contest audit requires complete changed counter settlement")
    owners = {binding.actor.entity_key, binding.target.entity_key}
    return actual, expected, {k: before["entity_attributes"][k] for k in owners}, {
        k: attrs[k] for k in owners}


def _result(candidate, after):
    return {"candidate": asdict(candidate), "commitment": candidate.commitment(),
            "after_attributes": after, "minutes": candidate.result.minutes,
            "outcome": candidate.result.outcome}


def _restore(model, raw):
    value = model.model_validate_json(_canonical(raw))
    _require(_same(value.model_dump(mode="json"), raw),
             "noncanonical contest audit typed input")
    return value


def _restore_state(raw):
    """Restore an archived WorldState under its OWN canonical field set.

    A genuine pre-upgrade receipt embeds the full snapshot of the schema that
    wrote it. Re-validating it with the current model adds later fields with
    neutral defaults, which must not invalidate the original commitment. The
    helper refuses a snapshot that self-claims a field its schema did not own,
    and keeps the archived ``schema_version`` so replay hashes still use the
    archived algorithm.
    """
    from app.services.legacy_state_view import restore_versioned_world_state
    return restore_versioned_world_state(raw)

def _restore_binding(raw):
    # JSON strict mode reconstructs the dataclass tuple structure; canonical
    # round trip also rejects omitted/defaulted or extra nested fields.
    binding = _BINDING_TYPE.validate_json(_canonical(raw), strict=True)
    _require(_same(asdict(binding), raw), "noncanonical contest audit binding")
    return binding


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "duplicate contest audit JSON key")
        result[key] = value
    return result


def _parse_int(raw):
    _require(len(raw.lstrip("-")) <= _MAX_INTEGER_DIGITS,
             "contest audit integer exceeds precision bound")
    return int(raw)


def _reject_constant(_):
    raise ContestAuditEvidenceError("nonfinite contest audit JSON number")


def _bounded_depth(value, depth=0):
    _require(depth <= _MAX_DEPTH, "contest audit nesting exceeds bound")
    if type(value) is dict:
        for item in value.values():
            _bounded_depth(item, depth + 1)
    elif type(value) is list:
        for item in value:
            _bounded_depth(item, depth + 1)


def _decode(payload):
    _require(type(payload) is str and 0 < len(payload) <= MAX_CONTEST_AUDIT_BYTES
             and payload.isascii(), "missing, oversized or noncanonical contest audit evidence")
    raw = json.loads(payload, object_pairs_hook=_unique_pairs, parse_int=_parse_int,
                     parse_constant=_reject_constant)
    _bounded_depth(raw)
    _require(type(raw) is dict and set(raw) == {"body", "digest"}
             and type(raw["body"]) is dict and set(raw["body"]) == _BODY_FIELDS,
             "invalid contest audit envelope fields")
    body = raw["body"]
    _require(type(body["version"]) is int and type(body["disengage"]) is bool
             and body["version"] == (2 if body["disengage"] else AUDIT_VERSION)
             and type(body["formula_version"]) is int
             and body["formula_version"] == CONTEST_FORMULA_VERSION
             and body["adapter_domain"] == "eden/ure2/u05-adapter-v1"
             and body["replay_algorithm"] == REPLAY_ALGORITHM,
             "unsupported contest audit version")
    domain = _DISENGAGEMENT_DOMAIN if body["disengage"] else _DOMAIN
    _require(type(raw["digest"]) is str and raw["digest"] == _hash([domain, body])
             and _canonical(raw) == payload, "contest audit checksum or canonical encoding mismatch")
    return body, raw["digest"]


def _verify(world, payload, receipt, session_id, turn_index, action_id,
            expected_commitment):
    scope = ("saved", session_id)
    _scope(scope)
    _require(type(turn_index) is int and turn_index >= 1
             and type(action_id) is str and 1 <= len(action_id) <= 96,
             "invalid authoritative contest audit row identity")
    body, digest = _decode(payload)
    review = _review(world, receipt)
    _require(body["world_id"] == world.id and body["world_digest"] == world_digest(world)
             and _same(body["review"], review) and body["scope"] == list(scope)
             and type(body["turn_index"]) is int and body["turn_index"] == turn_index
             and body["action_id"] == action_id, "contest audit row/review association mismatch")
    state = _restore_state(body["snapshot"])
    request = _restore(ActionRequest, body["request"])
    proposal = _restore(ActionProposal, body["proposal"])
    binding = _restore_binding(body["binding"])
    _require(state.turn_index + 1 == turn_index and request.action_id == action_id,
             "contest audit original turn mismatch")
    from app.services.archival_replay import archival_replay
    with archival_replay():
        actual, _, before, after = _replay(world, state, binding, request, proposal,
                                           scope, body["disengage"])
    _require(_same(_result(actual, after), body["result"]),
             "contest audit complete replay result mismatch")
    if expected_commitment is not None:
        _require(type(expected_commitment) is str
                 and re.fullmatch(r"[0-9a-f]{64}", expected_commitment)
                 and actual.commitment() == expected_commitment,
                 "contest audit receipt commitment mismatch")
    return VerifiedContestAudit(actual, before, after, digest, action_id,
                                state.turn_index, state.day_index, state.minute_of_day,
                                state.current_location_id, world.id, session_id, binding.rule_id,
                                binding.actor.entity_key, binding.target.entity_key,
                                review["revision_id"], ContestReplayInputs(
                                    state, binding, request, proposal, body["disengage"]))


def verify_contest_audit(world, payload, *, receipt, session_id, turn_index, action_id,
                         expected_commitment=None) -> VerifiedContestAudit:
    """Offline recompute from immutable world, trusted receipt and private row.

    The receipt must be independently loaded/validated with the source by A.
    Stored binding is mechanical evidence, never authority; A must also
    rederive it via C's actual reviewed binding in the integrated consumer
    using returned replay_inputs, then rerun B's actual settlement.
    No original live snapshot, pre-turn backup or execution permission.
    """
    try:
        return _verify(world, payload, receipt, session_id, turn_index, action_id,
                       expected_commitment)
    except ContestAuditEvidenceError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        raise ContestAuditEvidenceError("invalid contest audit replay dependencies") from None


def encode_contest_audit(world, original_state, binding, request, proposal, *, receipt,
                         scope, candidate, candidate_state, consumed_minutes,
                         disengage=False) -> str:
    """Capture accepted B mechanical settlement before clock/event application.

    A owns trusted capture, C review/deployment, F3 and atomic persistence.
    proposal is the exact normalized adapter input, not untrusted raw choice.
    Store full bounded original snapshot since adapter hashes dynamic context;
    do not feed it to public/narrative consumers or restore as live state.
    """
    try:
        _scope(scope)
        review = _review(world, receipt)
        _require(type(candidate) is ContestCandidate and isinstance(candidate_state, WorldState)
                 and type(consumed_minutes) is int,
                 "actual typed contest settlement required")
        actual, expected, _, after = _replay(world, original_state, binding, request,
                                             proposal, scope, disengage)
        _require(_same(asdict(candidate), asdict(actual))
                 and _same(candidate_state.model_dump(mode="json"), expected)
                 and consumed_minutes == actual.result.minutes,
                 "contest audit capture does not match exact detached settlement")
        body = {
            "version": 2 if disengage else AUDIT_VERSION, "formula_version": CONTEST_FORMULA_VERSION,
            "adapter_domain": "eden/ure2/u05-adapter-v1", "replay_algorithm": REPLAY_ALGORITHM,
            "world_id": world.id, "world_digest": world_digest(world), "review": review,
            "scope": list(scope), "turn_index": original_state.turn_index + 1,
            "action_id": request.action_id, "binding": asdict(binding),
            "request": request.model_dump(mode="json"),
            "proposal": proposal.model_dump(mode="json"),
            "snapshot": original_state.model_dump(mode="json"), "disengage": disengage,
            "result": _result(actual, after),
        }
        domain = _DISENGAGEMENT_DOMAIN if disengage else _DOMAIN
        payload = _canonical({"body": body, "digest": _hash([domain, body])})
        _require(len(payload) <= MAX_CONTEST_AUDIT_BYTES, "contest audit evidence exceeds byte limit")
        # The exact serialized format must independently replay before capture.
        _verify(world, payload, receipt, scope[1], body["turn_index"], body["action_id"],
                actual.commitment())
        return payload
    except ContestAuditEvidenceError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        raise ContestAuditEvidenceError("invalid contest audit capture dependencies") from None
