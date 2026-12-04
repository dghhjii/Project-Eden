# URE 2.0 U06 — independent Progress execution

2026-12-03. Explicit user-authorized rolling three-Chat parallel development replaces earlier serial implementation restriction, not dependency-ordered integration or formal acceptance. Main observed 582616060904798c1b5d66c3b61747c92c772ac4; exact U01 Draft accepted anchor 5cf23e110984af28233beb3313596045e8c50c4c ([acceptance](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7366079437)). U02 exact Draft acceptance 1a1e562e0503a13e62cacadeda1be10f7f35fa2f ([controller evidence](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7366965200)); U03 #269 pinned 4b84b1365e0160900ab5e9fd074b8ca9b1e96647, additional skip mandatory at integration ([handoff](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7366977648)). Child U06 uses U01 anchor only, no unintegrated child work. [Ownership registration](https://github.com/dghhjii/Project-Eden/pull/268#issuecomment-7367014506). Only services/ure_progress.py, tests/test_ure_progress.py and this record. U07 separately owned. No shared files or main/integration-branch writes, no real model/provider or saves.

## Formal scope and existing concrete reuse

[URE2 architecture §4/solver matrix/exit matrix](URE_2_ARCHITECTURE.md) requires valid integrated rate, remaining work, labor/skill/efficiency, time, input/capacity bottlenecks, persistent stages, interruptions/resume and replay equality. Existing URE1 objective_work.py supplies actual ObjectiveWorkSpec (reviewed progress/production, bounded per-minute distinct inputs) and compute_work; U01 Quantity/integrate_rate provides exact fixed-point arithmetic. Existing rule_engine.validate_work_binding and RulePackage enforce real bounded raw attributes and exclusive Work settlement. U06 extends these directly; integer specialization calls actual v1 compute_work with precomposed effective rate, same input semantics and stage capacity. Fractional path uses U01 exact carry and the same WorkInput per-used-minute debits; no second executor/scheduler/ledger. No changes to old Work-v1 or Production behavior.

## Independent private interface (candidate formula v2)

- ProgressIdentity(world_id, scope_kind, scope_id, actor_key, project_id), canonical character:/faction: EntityRef; saved vs stateless ephemeral scopes. ProgressPlan(identity, rule_id, stage_targets, carry_scale, rate_binding): real reviewed actor-only progress rule in actual RulePackage, 1–32 ascending cumulative raw tick milestones, final <= existing output bound; U01 decimal carry denominator <=10^16, explicit mapping SHA-256. The controller binds actual world/actor/project, full typed output scale and rate mapping; digest is correlation, not a signature or authority.
- ProgressRate(ticks_per_minute: Quantity, binding_digest): *already projected raw output ticks per minute*, exact same Work output_unit. U02-B physical Quantity must be converted via the actual approved output quantum, labor/skill/condition/environment/efficiency applied once under reviewed mapping. No implicit cross-unit/scale conversion, no dependency import, no duplicate modifiers; legacy_progress_rate uses real v1 spec.rate. Exact normalize to fixed carry denominator, reject off-grid or >10^9 ticks/min.
- begin_progress(package, plan, values, created_minute) returns checkpoint for newly authorized activity only; caller establishes absence of existing checkpoint. Exact real materialized output/input keys/bounds, no defaults. Checkpoint holds identity, reviewed configuration digest, progress witness (not authority), fractional carry, last accepted end minute and adjacent attempt id. The package/configuration digest binds review changes; changed config requires explicit review/rebind, not implicit reset. No storage/clock API or migration.
- ProgressRequest(attempt_id, start_minute, requested_minutes, actor_minutes, capacity_minutes, interruption_minutes, eligible) is trusted admitted time/gate result. Each ceiling <=720 min, absolute minute <=2^53-1. compute_progress(package, plan, checkpoint, values, rate, request) validates original inputs, chooses minimum requested/rule/actor/capacity/interruption/time-to-next-stage and each existing WorkInput affordability. Rate integrated with U01 exact remainder; output and resource deltas strictly bounded; whole final used minute charged as v1, excess at stage boundary explicitly discarded (clipped_subticks), no automatic next stage/breakthrough. Stage-complete vs project-complete vs ongoing vs blocked. Fractional lawful work may consume materials and time while whole gain is zero; carry retained. Zero rate, gate false, no materials, capacity/time zero or completed project => zero action time/debit and unchanged checkpoint. Idle gap after last accepted end earns nothing; overlap or adjacent repeated attempt rejects. No standalone claim of replay authorization; F3 owns global request idempotency. Controller must respect actual time ceilings and use single authoritative clock, no implicit concurrent/background scheduling.
- ProgressResult includes ordered before/after raw values, checkpoints, stage/target, gain/time/start/end, rate, all tied limiting reasons, clipped subticks and deterministic domain-separated commitment. verify_progress_candidate recomputes against trusted original inputs, not a second permission/commit path. Candidate does not expose a public narrative trace; controller maps authorized evidence/visibility.

## Review, limits and required integration

Tests use actual U01-anchored RulePackage/ObjectiveWorkSpec/compute_work, not copied schemas, exact Fraction oracle and synthetic inputs; v1 parity, fractional carry/split invariance, stage limits, bottlenecks, paused/resumed gap, rate denominator change, stale config/scope/identity/attempt/forged output, zero gates/resources, bounds and conservation. Full branch CI discovers dedicated tests without editing common workflow. Stacked PR targets feature/ure2-u01-math-core; pull_request main-only filter does not automatically run child PR-event CI. No change to CI or retarget. Exact branch evidence pending.

Controller still must approve typed U02/U03 mapping and real rate/scale/evidence/eligibility adapter; review actual persistence schema/WorldState ownership independently, not a second store; persist checkpoint and raw values only through F3 atomic commit on accepted time, bind original identity, exact costs, F2/F3 recompute, legal interruption/resume, stale/retry/rollback and saved+ephemeral restore/old-save tests, F8 actual options/free intent and appropriate visibility/F6 consumers. Test actual multi-turn project stages, resource/actor/skill/environment/capacity bottlenecks, no duplicate time or free progress across interruptions, split/replay equality, and retained URE1 behavior. U09 interval evolution and U07 production are distinct modules; no speculative ownership. Independent CI is not U06 acceptance. Formal URE2 U01–U12 then NPL2 then F9/F11/F10, unchanged. Controller reviews exact anchor diff and orders dependencies.


## 2026-12-04 — Saved Progress Work consumer (A integration slice)

The saved player RulePackage path now has a U06 consumer for existing reviewed `ObjectiveWorkSpec.kind="progress"` rules:
- F2 still runs canonical `RulePackageActionHandler -> rule_engine.execute_action` first. The U06 adapter runs only for a saved session scope and only after actual F2 execution succeeds; ephemeral calls and non-progress/production Work retain Work-v1.
- The adapter derives its binding from the saved WorldDefinition/RulePackage, actual player actor/current location, the reviewed output attribute maximum and a server-derived world digest. It accepts no model/browser-supplied plan, rate, checkpoint or time ceiling.
- Existing ObjectiveWorkSpec has no separate stage-plan field, so this first integrated saved consumer binds one terminal milestone to the reviewed output maximum. It does not claim multi-stage project authoring. Fixed Work-v1 rate is used exactly; carry scale is 1. Requested/actor/capacity/interruption ceilings are bounded by the reviewed rule's existing `minutes` field because this route exposes no independent trusted scheduler ceilings.
- A non-zero legacy progress attribute without a checkpoint remains on Work-v1; it is not silently migrated or assigned a fabricated checkpoint. Malformed/foreign-scope checkpoints fail closed. New checkpoints are created only on an explicit valid player Work action when the saved output starts at zero; resume requires the exact persisted checkpoint.
- The optional `WorldState.ure_progress_checkpoints_json` field is versioned as schema v15. v14 or older unknown values under this key are stripped rather than promoted. Existing session `append_turn` stores checkpoint, raw attribute/resource changes, accepted event, time and turn count in the same SQLite CAS transaction. `get_session` reloads from the same WorldState snapshot; no side table or runtime-metadata reuse.
- F2 prepares a detached candidate and compares Work attributes/minutes with canonical Work-v1. F3 independently recomputes the saved candidate from original state/request and copies the checkpoint only if its contents and elapsed time match. Existing append_turn CAS remains the sole persistence boundary.
- C's checkpoint codec and detached commit helper are integrated unchanged from `feature/ure2-u06-persist-a` HEAD `bab93d15174f5b3f3e6c69d7bc252c68ac1f3620`; source branch and four paths remain frozen.

This is an integrated saved-session consumer candidate, not U06 module acceptance. Focused tests cover first commit, session reload, second-turn resume, duplicate request rejection, legacy non-zero progress, false gates and malformed checkpoints. Complete integrated API CI and one non-author U06 batch review remain pending. Multi-stage authored plans, independent actor/capacity/interruption ceilings and broader F6/NPL lifecycle integration remain future work.


## 2026-12-04 - EDEN-ADR-URE2-001 dual-entry equivalence ruling

Architecture ruling (ChatGPT, EDEN-ADR-URE2-001) resolves the conflict between
the U06 saved-only checkpoint and the F7 dual-entry equality test.

Decision C: dual-entry equivalence applies to gameplay state only. The single
permitted difference is `ure_progress_checkpoints_json`, which is a trusted
saved-session runtime extension. It remains authoritative persisted state for
save integrity, replay and restore; it is excluded only from the per-request
gameplay equality comparison, never from persistence validation.

Consequences recorded here:

- `scope[0] == "saved"` stays mandatory in ure_progress_saved_consumer.py.
  Ephemeral turns must never mint a trusted checkpoint.
- The shared F7 `both()` helper keeps requiring complete WorldState equality.
  The U06 joint-consumer test uses an explicit, locally scoped projection that
  drops exactly one field. No global laxness is introduced.
- Every other gameplay field (clock, attributes, resources, accepted events,
  NPC goals/plans/tasks, opportunities, competition results, offered choices)
  must remain strictly equal between the two entries.
- Future U06 capabilities (graded progress, multi-stage projects) must define
  their own shared-support scope; they cannot reuse this exemption.

Reference: PR #268 draft, fix commit bfe83cb (F7 schema-version compatibility).