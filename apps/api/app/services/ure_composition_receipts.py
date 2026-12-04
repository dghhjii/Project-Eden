"""URE 2.0 U10 typed per-node receipts and the private composition audit bundle.

Two separate concerns live here, both pure values (no DB, no state writes):

1. ``NodeReceipt`` — the compact, typed witness of one executed node instance.
   One receipt per instance, ordered by (group, node_id, instance). It carries the
   reviewed identity, the accepted interval, the sorted write set, and the family
   commitment/grade/outcome the underlying solver actually produced. It never
   carries a full WorldState, so a many-node recipe cannot exceed the envelope the
   single-node contest receipt already established.

2. The composition audit bundle — one canonical, bounded document per accepted
   recipe chunk. It stores ONE full authoritative pre-turn baseline snapshot for
   the whole chunk (never one per node), the immutable world/review identity, the
   replay inputs (rule/actor/activity/budget/cursors), the expanded recipe
   digests, the accepted node receipts, and the branch/skipped decisions. Replay
   rebuilds the successive node states from this single baseline.

The bundle is *evidence*, never authority: the repository recomputes it from the
trusted stored world/review plus the verified baseline and compares every field
before the transaction commits.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from hashlib import sha256

BUNDLE_VERSION = 1
BUNDLE_DOMAIN = "eden/ure2/u10-composition-audit-v1"
REPLAY_ALGORITHM = "re-execute-reviewed-recipe-v1"
MAX_AUDITED_NODES = 8
MAX_BUNDLE_BYTES = 1024 * 1024
MAX_NODE_INSTANCES = 32 * 16
GRADE_ORDER = ("executed_failure", "partial", "success")


class CompositionAuditError(ValueError):
    """Malformed, oversized or tampered private composition evidence."""


def _require(condition, reason):
    if not condition:
        raise CompositionAuditError(reason)


def canonical(value):
    """Canonical JSON bytes used for every digest and byte comparison."""
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("ascii")


def _digest(value):
    return sha256(canonical(value)).hexdigest()


def digest_text(text):
    return sha256(text.encode("utf-8")).hexdigest()


def _is_digest(value):
    return (type(value) is str and len(value) == 64
            and all(c in "0123456789abcdef" for c in value))


def _is_key(value, limit=96):
    return (type(value) is str and 1 <= len(value) <= limit and value.isascii()
            and all(c.isalnum() or c in "_-:." for c in value))


@dataclass(frozen=True)
class NodeReceipt:
    """One accepted node instance, as actually settled."""

    node_id: str
    operation: str
    rule_id: str
    instance: int
    group: int
    start_minute: int | None
    minutes: int
    writes: tuple[tuple[str, str, int | None, int | None], ...]
    family: str
    family_commitment: str | None = None
    grade: str | None = None
    outcome: str | None = None

    def __post_init__(self):
        _require(_is_key(self.node_id), "invalid receipt node id")
        _require(_is_key(self.rule_id), "invalid receipt rule id")
        _require(type(self.operation) is str and self.operation, "invalid receipt operation")
        _require(type(self.instance) is int and 0 <= self.instance <= 15,
                 "invalid receipt instance")
        _require(type(self.group) is int and self.group >= 0, "invalid receipt group")
        _require(self.start_minute is None or
                 (type(self.start_minute) is int and self.start_minute >= 0),
                 "invalid receipt start minute")
        _require(type(self.minutes) is int and 0 <= self.minutes <= 720,
                 "invalid receipt minutes")
        if type(self.writes) is not tuple:
            raise CompositionAuditError("receipt writes must be a tuple")
        for item in self.writes:
            _require(type(item) is tuple and len(item) == 4
                     and type(item[0]) is str and type(item[1]) is str
                     and (item[2] is None or type(item[2]) is int)
                     and (item[3] is None or type(item[3]) is int),
                     "invalid receipt write witness")
        _require([list(item) for item in self.writes]
                 == sorted([list(item) for item in self.writes]),
                 "receipt writes must be canonically ordered")
        _require(type(self.family) is str and self.family, "invalid receipt family")
        _require(self.family_commitment is None or _is_digest(self.family_commitment),
                 "invalid receipt family commitment")
        _require(self.grade is None or self.grade in GRADE_ORDER,
                 "invalid receipt grade")

    @property
    def witness_digest(self):
        """Hash of the write set + accepted interval, never of hidden state."""
        return _digest([[list(item) for item in self.writes], self.minutes])

    def body(self):
        return {
            "node_id": self.node_id, "operation": self.operation,
            "rule_id": self.rule_id, "instance": self.instance,
            "group": self.group, "start_minute": self.start_minute,
            "minutes": self.minutes,
            "writes": [list(item) for item in self.writes],
            "family": self.family,
            "family_commitment": self.family_commitment,
            "grade": self.grade, "outcome": self.outcome,
        }

    @classmethod
    def from_body(cls, body):
        _require(type(body) is dict and set(body) == {
            "node_id", "operation", "rule_id", "instance", "group",
            "start_minute", "minutes", "writes", "family",
            "family_commitment", "grade", "outcome"}, "invalid receipt fields")
        writes = body["writes"]
        _require(type(writes) is list, "invalid receipt write list")
        return cls(
            body["node_id"], body["operation"], body["rule_id"], body["instance"],
            body["group"], body["start_minute"], body["minutes"],
            tuple(tuple(item) for item in writes), body["family"],
            body["family_commitment"], body["grade"], body["outcome"],
        )


@dataclass(frozen=True)
class CompositionAuditBundle:
    """One canonical, bounded audit document for one accepted recipe chunk."""

    world_id: str
    world_digest: str
    review_revision_id: str
    review_source_digest: str
    review_receipt_digest: str
    recipe_id: str
    spec_version: int
    configuration_digest: str
    dependency_digest: str
    rule_id: str
    actor_key: str
    budget_minutes: int
    scope: tuple[str, str]
    turn_index: int
    action_id: str
    activity_id: str
    status: str
    outcome: str
    baseline_minute: int
    elapsed_minutes: int
    baseline_state: dict
    receipts: tuple[NodeReceipt, ...]
    decisions: tuple[tuple[str, bool], ...]
    skipped: tuple[str, ...]
    cursor_before: tuple[str, ...]
    cursor_after: tuple[str, ...]
    event_id: str

    def __post_init__(self):
        _require(type(self.world_id) is str and self.world_id, "invalid bundle world id")
        _require(_is_digest(self.world_digest), "invalid bundle world digest")
        _require(_is_digest(self.review_revision_id), "invalid bundle review revision")
        _require(_is_digest(self.review_source_digest), "invalid bundle source digest")
        _require(_is_digest(self.review_receipt_digest), "invalid bundle receipt digest")
        _require(_is_key(self.recipe_id), "invalid bundle recipe id")
        _require(type(self.spec_version) is int and self.spec_version in (1, 2),
                 "unsupported bundle spec version")
        _require(_is_digest(self.configuration_digest), "invalid bundle configuration digest")
        _require(_is_digest(self.dependency_digest), "invalid bundle dependency digest")
        _require(_is_key(self.rule_id), "invalid bundle rule id")
        _require(_is_key(self.actor_key), "invalid bundle actor")
        _require(type(self.budget_minutes) is int and 0 <= self.budget_minutes <= 720,
                 "invalid bundle budget")
        _require(type(self.scope) is tuple and len(self.scope) == 2
                 and self.scope[0] in ("saved", "ephemeral")
                 and type(self.scope[1]) is str and self.scope[1], "invalid bundle scope")
        _require(type(self.turn_index) is int and self.turn_index >= 0,
                 "invalid bundle turn index")
        _require(_is_key(self.action_id), "invalid bundle action id")
        _require(_is_key(self.activity_id), "invalid bundle activity id")
        _require(self.status in ("completed", "paused", "stopped"), "invalid bundle status")
        _require(self.outcome in ("success", "partial", "failure"), "invalid bundle outcome")
        _require(type(self.baseline_minute) is int and self.baseline_minute >= 0,
                 "invalid bundle baseline minute")
        _require(type(self.elapsed_minutes) is int and 0 <= self.elapsed_minutes <= 1_000_000,
                 "invalid bundle elapsed minutes")
        _require(type(self.baseline_state) is dict, "invalid bundle baseline snapshot")
        _require(type(self.receipts) is tuple, "invalid bundle receipt collection")
        for receipt in self.receipts:
            _require(type(receipt) is NodeReceipt, "typed receipts required")
        _require(len(self.receipts) <= MAX_NODE_INSTANCES, "too many bundle receipts")
        _require(type(self.decisions) is tuple, "invalid bundle decisions")
        for item in self.decisions:
            _require(type(item) is tuple and len(item) == 2
                     and type(item[0]) is str and type(item[1]) is bool,
                     "invalid bundle decision")
        _require(type(self.skipped) is tuple
                 and all(type(item) is str for item in self.skipped),
                 "invalid bundle skipped set")
        _require(type(self.cursor_before) is tuple and type(self.cursor_after) is tuple,
                 "invalid bundle cursor")
        _require(_is_key(self.event_id), "invalid bundle event id")

    @property
    def audited_receipts(self):
        return tuple(item for item in self.receipts
                     if item.operation in ("check", "contest"))

    def body(self):
        return {
            "version": BUNDLE_VERSION,
            "domain": BUNDLE_DOMAIN,
            "replay_algorithm": REPLAY_ALGORITHM,
            "world_id": self.world_id,
            "world_digest": self.world_digest,
            "review": {
                "revision_id": self.review_revision_id,
                "source_digest": self.review_source_digest,
                "receipt_digest": self.review_receipt_digest,
            },
            "recipe": {
                "recipe_id": self.recipe_id,
                "spec_version": self.spec_version,
                "configuration_digest": self.configuration_digest,
                "dependency_digest": self.dependency_digest,
            },
            "rule_id": self.rule_id,
            "actor_key": self.actor_key,
            "budget_minutes": self.budget_minutes,
            "scope": list(self.scope),
            "turn_index": self.turn_index,
            "action_id": self.action_id,
            "activity_id": self.activity_id,
            "status": self.status,
            "outcome": self.outcome,
            "baseline_minute": self.baseline_minute,
            "elapsed_minutes": self.elapsed_minutes,
            "baseline_snapshot": self.baseline_state,
            "nodes": [receipt.body() for receipt in self.receipts],
            "decisions": [[branch, holds] for branch, holds in self.decisions],
            "skipped": list(self.skipped),
            "cursor_before": list(self.cursor_before),
            "cursor_after": list(self.cursor_after),
            "event_id": self.event_id,
        }

    def commitment(self):
        return _digest([BUNDLE_DOMAIN, self.body()])


def encode_composition_audit(bundle):
    """Canonical bounded bundle payload plus its commitment digest."""
    _require(type(bundle) is CompositionAuditBundle, "typed composition bundle required")
    _require(len(bundle.audited_receipts) <= MAX_AUDITED_NODES,
             "too many audited composition nodes")
    payload = {"body": bundle.body(), "commitment": bundle.commitment()}
    encoded = canonical(payload)
    _require(len(encoded) <= MAX_BUNDLE_BYTES,
             "composition audit bundle exceeds its byte envelope")
    return encoded.decode("ascii"), bundle.commitment()


_BODY_FIELDS = {
    "version", "domain", "replay_algorithm", "world_id", "world_digest",
    "review", "recipe", "rule_id", "actor_key", "budget_minutes", "scope",
    "turn_index", "action_id", "activity_id", "status", "outcome",
    "baseline_minute", "elapsed_minutes", "baseline_snapshot", "nodes",
    "decisions", "skipped", "cursor_before", "cursor_after", "event_id"}


def decode_composition_audit(payload, *, expected_commitment):
    """Verify and decode one stored bundle; any deviation fails closed."""
    _require(type(payload) is str and payload,
             "missing composition audit payload")
    _require(len(payload.encode("utf-8")) <= MAX_BUNDLE_BYTES,
             "composition audit bundle exceeds its byte envelope")
    try:
        raw = json.loads(payload)
    except (TypeError, ValueError) as error:
        raise CompositionAuditError("invalid composition audit payload") from error
    _require(type(raw) is dict and set(raw) == {"body", "commitment"},
             "invalid composition audit envelope")
    body, commitment = raw["body"], raw["commitment"]
    _require(_is_digest(commitment) and commitment == expected_commitment,
             "composition audit commitment mismatch")
    _require(type(body) is dict, "invalid composition audit body")
    _require(body.get("version") == BUNDLE_VERSION
             and body.get("domain") == BUNDLE_DOMAIN
             and body.get("replay_algorithm") == REPLAY_ALGORITHM,
             "unsupported composition audit domain or algorithm")
    _require(canonical(raw).decode("ascii") == payload,
             "noncanonical composition audit encoding")
    _require(_digest([BUNDLE_DOMAIN, body]) == commitment,
             "composition audit body does not match its commitment")
    _require(set(body) == _BODY_FIELDS, "unexpected composition audit fields")
    review, recipe = body["review"], body["recipe"]
    _require(type(review) is dict and set(review) == {
        "revision_id", "source_digest", "receipt_digest"}, "invalid bundle review")
    _require(type(recipe) is dict and set(recipe) == {
        "recipe_id", "spec_version", "configuration_digest", "dependency_digest"},
        "invalid bundle recipe")
    scope = body["scope"]
    _require(type(scope) is list and len(scope) == 2, "invalid bundle scope")
    nodes = body["nodes"]
    _require(type(nodes) is list and len(nodes) <= MAX_NODE_INSTANCES,
             "invalid bundle node list")
    decisions = body["decisions"]
    _require(type(decisions) is list, "invalid bundle decisions")
    skipped = body["skipped"]
    _require(type(skipped) is list and all(type(i) is str for i in skipped),
             "invalid bundle skipped set")
    for key in ("cursor_before", "cursor_after"):
        _require(type(body[key]) is list
                 and all(type(x) is str for x in body[key]), "invalid bundle cursor")
    receipts = tuple(NodeReceipt.from_body(item) for item in nodes)
    _require(len([r for r in receipts if r.operation in ("check", "contest")])
             <= MAX_AUDITED_NODES, "too many audited composition nodes")
    return CompositionAuditBundle(
        world_id=body["world_id"], world_digest=body["world_digest"],
        review_revision_id=review["revision_id"],
        review_source_digest=review["source_digest"],
        review_receipt_digest=review["receipt_digest"],
        recipe_id=recipe["recipe_id"], spec_version=recipe["spec_version"],
        configuration_digest=recipe["configuration_digest"],
        dependency_digest=recipe["dependency_digest"],
        rule_id=body["rule_id"], actor_key=body["actor_key"],
        budget_minutes=body["budget_minutes"],
        scope=tuple(scope), turn_index=body["turn_index"],
        action_id=body["action_id"], activity_id=body["activity_id"],
        status=body["status"], outcome=body["outcome"],
        baseline_minute=body["baseline_minute"],
        elapsed_minutes=body["elapsed_minutes"],
        baseline_state=body["baseline_snapshot"], receipts=receipts,
        decisions=tuple((item[0], item[1]) for item in decisions),
        skipped=tuple(skipped),
        cursor_before=tuple(body["cursor_before"]),
        cursor_after=tuple(body["cursor_after"]),
        event_id=body["event_id"],
    )


def composition_event_trace(bundle):
    """Bounded public correlation appended to the parent accepted event."""
    parts = [f"【URE Composition-v2；recipe={bundle.recipe_id}；"
             f"status={bundle.status}；outcome={bundle.outcome}；"
             f"nodes={len(bundle.receipts)}；minutes={bundle.elapsed_minutes}；"
             f"cursor={len(bundle.cursor_after)}"]
    for receipt in bundle.receipts:
        if receipt.operation in ("check", "contest") and receipt.family_commitment:
            grade = receipt.grade or receipt.outcome or "-"
            parts.append(f"{receipt.node_id}:{receipt.family}:{grade}:"
                         f"{receipt.family_commitment[:16]}")
    parts.append("】")
    return "；".join(parts)[:500]
