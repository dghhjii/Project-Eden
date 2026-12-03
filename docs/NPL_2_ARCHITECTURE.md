# NPL 2.0 — Dynamic narrative primitives and persistent evolution

Status: USER-APPROVED PRODUCT DIRECTION, after formal F8 exit (2026-12-03); independent Ready slices can run concurrently with URE 2.0 under master plan §0.12. Actual URE-dependent paths require real frozen producer contracts; full N14/N15 exit requires URE joint integration. Mandatory new expansion before F9; not an implementation claim. Preserve all accepted NPL 1.0 behavior. User decisions: constrained creative director; dynamic combinations plus validated recipe reuse; state-driven evolution with dynamic lawful branches; natural evolution first, adaptive intervention and player style; protect canon, historical facts, knowledge, objective results and actor autonomy. The capability catalog and acceptance requirements below are the agreed architecture; exact schema/thresholds and grouping are engineering choices to finalize against code at entry.


F8 entry gate closed: [#266 formal exit](https://github.com/dghhjii/Project-Eden/pull/266#issuecomment-7364637799), accepted main `4c58e3c7846aeaeafbbcbe261a5536d0b8475d9e`. Original authoring-time baseline and scope below retained; re-audit exact current main at implementation entry.

## 1. Baseline and reuse map

Reviewed main `e9a7dcf696fa0789bf4ad2a7d0cf450fbb34d9d7`, [formal NPL 1.0 exit](https://github.com/dghhjii/Project-Eden/pull/265#issuecomment-7360320165), [URE 1.0 exit](https://github.com/dghhjii/Project-Eden/pull/264#issuecomment-7359226118). F8 [#266](https://github.com/dghhjii/Project-Eden/pull/266) in flight at observed head `fb784365189d33060894e037822a299f3e974226`; do not modify or depend on an unmerged candidate. Re-audit accepted F8 and exact relevant frozen URE dependency at each slice entry; complete URE2 acceptance required for final joint integration.

| Existing code | Accepted finite scope and extension |
| --- | --- |
| [external_resource_grant.py](../apps/api/app/services/external_resource_grant.py): ResourceGrantConfig, ResourceDebitConfig, composable configs, grant_proposals, validate_binding | V1–3 positive one-shot supply/pair, V4 reviewed bounded debit and V5 loss/opening; actual ordinary action eligibility crossing, explicit scope, private evidence, shared budget/cooldown, exact digest. Reuse semantics, not arbitrary balances. |
| [narrative_program.py](../apps/api/app/domain/narrative_program.py): NarrativeProgram | Strict exactly two discriminated refs (resource_debit, opportunity_open), one resource_at_least guard. New version for graph and typed conditions, legacy identity unchanged; existing V5 not general DSL. |
| [external_pair.py](../apps/api/app/services/external_pair.py): candidate, settled_candidate, validate_binding | Original snapshot atomic pair and exact write-set; extend lawful batch mechanism, no second writer, preserve no-split guard. |
| [creative_pair_proposals.py](../apps/api/app/services/creative_pair_proposals.py): authorized_narrative_programs, bind_narrative_program, resolve_creative_pair | Only reviewed program copy, invocation-local bound hint; extend structured JEV port for genuinely new legal composition without granting model authority. |
| [director_opportunities.py](../apps/api/app/services/director_opportunities.py), [opportunity_rules.py](../apps/api/app/services/opportunity_rules.py), [story_director.py](../apps/api/app/services/story_director.py) | Reuse eligible candidate pool, ranking, optional no-intervention, shared budget, actual opening/claim/decline/expiry and URE independent gates. |
| [story_threads.py](../apps/api/app/services/story_threads.py), [story_graph.py](../apps/api/app/services/story_graph.py), [actor_evidence.py](../apps/api/app/services/actor_evidence.py), [narrative_consistency.py](../apps/api/app/services/narrative_consistency.py) | F7 persistent thread lifecycle/lineage, accepted evidence and visibility; extend rather than duplicate thread graph; F6 goals/plans/consent remain autonomous. |
| [world_compiler.py](../apps/api/app/services/world_compiler.py), [world_review.py](../apps/api/app/services/world_review.py), [source_evidence.py](../apps/api/app/services/source_evidence.py) | F5 canonical identity, provenance, review, untrusted compiler stripping; integrate URE 2.0 calibrated entities. |
| [action_executor.py](../apps/api/app/services/action_executor.py), [state_transition.py](../apps/api/app/services/state_transition.py), [turn_coordinator.py](../apps/api/app/services/turn_coordinator.py), [sessions.py](../apps/api/app/repositories/sessions.py), [schemas.py](../apps/api/app/schemas.py) | F2 detached candidate, F3 acceptance, actual API/save and single clock; reuse F4 runtime scheduler/decision ports and F8 UI/authoritative options. |

Existing focused tests: test_npl_resource_debit.py, test_npl_narrative_program.py; F7 competition/opportunity/thread/evidence regressions; do not reinterpret old accepted events. Historical [NPL 1.0 plan](NARRATIVE_PRIMITIVE_LIBRARY_PLAN.md) is finite baseline, not current expanded design. No grand strategy, real-world military prediction, always-on background simulator or new autonomous model per actor. Story-relevant local-first simulation. All examples fictional and abstract.

## 2. Shared architecture

```mermaid
flowchart TD
  A[F7 director observes accepted state] --> B[Local or bounded structured JEV proposal]
  B --> C[Capability registry and typed DSL compiler]
  C --> D[Authority, causality, budget, conflict and eligibility]
  D --> E[F2 detached candidate]
  E --> F[F3 accepted stage and receipts]
  F --> G[WorldState and session transaction]
  G --> H[F4 due-event scheduling and F7 thread lineage]
  H --> C
  F --> I[F6 independent actor decisions]
  I --> J[URE objective resolution]
  J --> E
  F --> K[F8 visible options / narrative projection]
```

Stable capability definitions and reviewed parameters are WorldBible-owned; current instances, effects, reservations (if justified), program checkpoint and receipts in authoritative WorldState or existing transactionally owned history. Reuse F7 StoryThreadRecord and accepted causal links for narrative identity; a process cursor tracks execution only, not competing story truth. No second state writer, scheduler or clock. F3 authorizes all actual writes, actual accepted event identity and scoped audience; F2/URE compute detached candidates. The saved API owns snapshot/revision/generation/request identity/atomic append; ephemeral client-carried state is not equivalent persistent anti-replay ledger. Recheck exact snapshot/config at execution, stage identity and deterministic idempotency keys; replay does not repeat effects. If new durable records or schema needed, design migration, independent review, old save defaults, backup/reload/rollback and versioned compatibility before enabling. Use F4 bounded scheduler only on accepted game time/events; never a real-time always-running world loop.

## 3. Capability registry — 8 families, 25 operations

Catalog counts 21 world/control capabilities in first seven families + 4 scheduling operations = 25; not 25 new executors. Reuse existing handlers where contract matches. Every capability must have typed inputs, scope/roles, admission/consent/authority, read/write set, parameter units/ranges, version, cost/budget, canonical receipt and actual downstream consumer. Some names are requests to lawful owning subsystem, not direct mutation. Do not drop capability families to reach a finite demo; any real scope reduction requires user approval.

| Family / capability | Authority and required actual consumer |
| --- | --- |
| Resource Grant / Debit | Extend existing grant/debit contracts with legitimate sources/sinks, caps, owner and evidence; actual F2 action/URE balance and eligibility change. Keep V1–V5 behavior and anti-replay. |
| Resource Transfer | Authorized distinct source/destination, same unit, atomic debit/credit and conservation; trade/allocation actual balances and eligibility; consent where required. No minting by transfer. |
| Entity Introduce | Valid new character, group, item, place or other supported entity; canonical unique ID, source/creation provenance, plausible initial assets, F5 review by impact, URE calibration, F6 plan/knowledge, F8 visibility/navigation/interaction. Do not invent an unbounded population or arbitrary high power. |
| Entity Depart | Lawful departure/withdrawal/archival through existing lifecycle and travel/actor authority, not arbitrary deletion/death; actual availability and task continuity. |
| Entity State Change | Registered typed state change with causal proof; condition/permission/URE actual consumer, never direct motive/ability editing. |
| Relationship Change | F3 accepted evidence / F6 lawful interaction with actual relationship projection; no forced emotions, consent or loyalty. |
| Membership Change | Existing organization/role rules, accepted choice and lawful appointment/removal; actual member roster and permission checks, no forced motive. |
| Authority Change | Authorized title/office/access change, source and delegation bounds, real subsequent eligibility; no escalation by director self-grant. |
| Information Introduce | Fact/claim/rumor distinct, provenance, known-by scoped; actual information object, no rumor-to-fact promotion. |
| Information Reveal | Existing hidden information, authorized source/audience and real knowledge changes, no global leak. |
| Information Transmit | Lawful sender/receiver/channel, actor evidence and time; actual NPC planning consumer, no automatic omniscience or belief. |
| Location State Change | Real place/availability/transport condition used by routing/eligibility/URE; not label-only. |
| Modifier Apply / Remove | Typed duration/scope/cap/stack/expiry, idempotent identity and actual URE/eligibility effect; removal only own legitimate source, no permanent hidden stat editing. |
| Opportunity Open / Close | Actual F7 open/claim/decline/close/expiry policies; current eligibility, capacity, budget, authorized termination, not NPC forced response. |
| Task Introduce | Legitimate task issuer/source, scope, outcome constraints; actual F6 task/plan and player-facing option, acceptance is voluntary where applicable. |
| Objective Change | Evidence-backed goal state/request via F6/F7 owner; no forced motivation, terminal state without real evidence, or resurrection of completed thread. |
| Constraint Apply / Remove | Registered action/route/resource restrictions, legal scope/duration/provenance and actual rejected/reenabled action; not blanket override of rights. |
| Event Schedule / Cancel / Reschedule | Stable pending identity, game-time due time, authorized ownership, current guards, cancellation/reschedule without rewriting accepted events; exact once via F4/F3. |
| Condition Watch | Bounded lifetime, dependency index, event-driven evaluation and real trigger; no infinite polling, no real-time job or provider call. |

Entity/organization introductions are graded ordinary/important/major; routine template, stronger source/identity/attribute validation and review for high-impact creation, no director authority to rewrite fundamental rules. Define player/user protection modes for major canonical changes, death or special world laws before such capability is enabled; prior decisions do not authorize unconditional death/immortality. Protect existing canon rules but allow legal alternate-history outcomes from real actions; no retroactive history edit.

## 4. Typed Narrative DSL and conditions

Proposed versioned AST (not code execution): ProgramDefinition contains stable version/id, authorized capability refs, typed parameters/bounds, explicit trigger, effect graph, scope, budget, provenance, stop conditions, visibility and reusable template dependencies. ProgramInstance contains version/digest, stable identity/thread link, stage cursor, next eligible game time, status, executed stage keys, remaining budgets, actual accepted parent event refs, pending decisions; F3 owns changes. Bind IDs and parameter ranges against backend approved world definitions; model-generated refs/amounts are proposals, not authority. No arbitrary string expression, user-supplied code, import, filesystem, network, unbounded recursion or arbitrary attribute path.

Six required structures:
- Parallel: same pre-stage snapshot and shared resource/capacity checks, explicit atomic group; all required legs or none; optional branches explicitly declared, cannot bypass pair/consent gates. Conflict reject or registered deterministic legal merge.
- Sequence: typed output/accepted receipt from prior stage, then new eligibility; distinguish same transaction sequence from later committed stages; never treat candidate as actual history.
- Branch: predicates over real state/accepted outcomes; deterministic priority or explicitly exclusive branches, default/no-op, no forced outcome.
- Delay: due game time and recheck all authority/guards, canceled/invalid gracefully; no real-world timers.
- Repeat: bounded by iteration/time/impact budget and stop predicate; URE rate calculation for continuous effect rather than duplicate event spam.
- Nested composition: validated DAG or bounded expansion, type/version compatibility and acyclic references; shared budget and unique child identity; no arbitrary call stack.

Eight condition families: numeric/unit-bound comparison, game time, canonical entity/existence/scope, relationship/organization, knowledge/audience, environment/location, objective/task state, causal accepted event/receipt. Typed AND/OR/NOT, bounded depth/width, deterministic evaluation. Explicit unknown/inapplicable vs false; unknown never becomes positive authorization through NOT; validate all branches statically and revalidate selected branch at runtime. Scope controls knowledge projection and prevents director-only context leaking to actors. Resolve condition on original stage snapshot unless dependency explicitly requires actual prior committed receipt. Snapshot digest and dependency version pinned, stale proposal rejected/rebound with no write. Validate program node count/depth, condition complexity, repeat maximum, time horizon, scope/impact, scheduling and queue capacity against configured finite limits, pinned at batch entry. Semantic fingerprint includes mechanical parameters and authorization/gates, not display label; dedup safe equivalent combinations without collapsing distinct authority.

## 5. Runtime evolution and feedback

A process can be latent, triggered, active, paused, resolving, terminal (resolved/failed/expired/canceled/abandoned) or aftermath projection; use F7 existing states and map explicitly instead of duplicate ownership. Terminal monotonic unless a distinct newly authorized process with lineage. Latent/active deadlines and trigger checks occur in game time; F4 scheduler advances at earliest due event or URE decision boundary; pause on player/NPC meaningful choice, no speculative resolution. Long duration is bounded story-relevant activity, not simulating all absent NPCs. Event links: cause (actual accepted receipt), reinforce/inhibit (actual shared effect on URE/condition), merge/split (F7 verified lineage). Correlation alone not causation. Multi-process contention through declared write sets/URE allocation, scope capacity and deterministic order; no double charge/cooldown. End removes temporary effects only by legal lifecycle; permanent changes/knowledge remain. Archive compact accepted history with source IDs; retention must not resurrect events or lose required idempotency. Use exact event identity, atomic current stage and persistence transaction; crash/retry/restore safe; past accepted stages not rolled back because later fictional action fails.

Ordinary due checks, authorized existing branch, modifier updates, recipe reuse and evolution run locally. New high-value branches may be proposed through existing budgeted JEV structured request with bounded context and allowed refs; DeepSeek escalation/narration follows F4; no provider per event or per tick. New branch cannot negate old accepted facts, replace hidden player/NPC decisions, or exceed scope/remaining budget. URE computes actual consequences, F6 decides reactions, F7 story graph and narrative consume only accepted evidence, F8 renders authorized choices/notifications. Local fallback and no-intervention mandatory.

## 6. Adaptive director

Use F7 existing capacity, cooldown, ranking and optional no-intervention. Expand local observable vector: pressure, activity, actual goal progress, novelty/semantic repetition, actor relevance, meaningful player choice, backlog, recovery. JEV may assess semantic relevance in budgeted decision; do not collapse to fixed scalar or equate low conflict with boredom. Strategy set observe, foreshadow, advance existing story, raise pressure, alleviate with lawful opportunities, resolve only if real conditions; intervention categories threat, opportunity, relationship, discovery, turning point, recovery. No forced success/failure. Natural F6/URE events do not spend director intervention budget and continue after budget exhausted. New director effects count per-scope concurrent count, incremental pressure, impact range, duration, repeated target, shared model budget; canonical cost computed by backend and atomically consumed at stage acceptance; no cost duplication on retry. Track budget at world and relevant scope/actor with explicit replenishment/cooldowns; define finite caps and fairness, test no pressure spam and existing crisis recovery. User-selectable styles: natural simulation, daily life, balanced, epic, high pressure, adjust policy not URE formulas or hidden difficulty. Preserve actual F8 settings conventions; UI choices are preferences not authorization. Never force player involvement; show only visible events, out-of-scene cinematic projection must not grant character knowledge.

## 7. Dynamic JEV proposal and reusable recipes

Extend F4 structured decision port to allow genuinely new bounded program proposals using registered primitives, approved parameter ranges and canonical refs. Existing JEV choice-only contract remains for old modes; new structured schema/version not free text/narration. Local recipe/candidate generation first; JEV can propose novel graph, compiler checks all nodes, authority and effects, detached eligibility and F7 ranking; independently select valid program or none. DeepSeek for escalated ambiguity/source/story prose; no real provider until F10. Invalid/stale/unsupported proposal no effect, not silently rewritten into a different program. Store only normalized validated structural recipe and versioned dependency digests; reuse across world types only after re-binding and revalidation of local units, capability and permissions. Do not cache outcomes or grant perpetual authority. Revocation/config version invalidates old recipe; accepted history remains. Actual Fake JEV new program not pre-registered as complete template must traverse real API path and change world lawfully. No generic VM or arbitrary AI-created code.

## 8. Fifteen module delivery and required exit matrix

Five coherent batches; reuse prior accepted functions without claiming new capability merely from old fields. Each row must have actual positive/negative downstream consumer, code refs, targeted regression, saved/ephemeral coverage where applicable, current exact API/Web/Windows branch/PR/Ready and independent main evidence. No scope shrink without explicit user approval. Prior phase may be closed only within its finite adopted contract, not satisfy this matrix.

| Batch | Module | Required deliverable/evidence |
| --- | --- | --- |
| 1 | N01 registry | Typed capability contracts, authority/units/write-set/provenance and real dispatch; no dead registry. |
| 1 | N02 resource + entity | Grant/debit/transfer, introduce/depart/state actual balances, identity, F6 and URE effects; reject unbacked creation, duplicate and invalid departure. |
| 1 | N03 social + info | All social/info capabilities, actual permission and knowledge-dependent independent actor decisions; reject coerced loyalty and leaked secrets. |
| 1 | N04 environment + task | Real location and timed modifier effects, opportunities/tasks/goal transition consumers incl URE/F8; reject no-op and false completion. |
| 1 | N05 constraints + scheduling | Real eligibility restriction/removal and schedule/cancel/reschedule/watch; exactly-once game-time trigger, no bypass. |
| 2 | N06 DSL | Versioned typed AST, normalization, valid references, compatibility incl V5; reject arbitrary code, unknown/invalid params. |
| 2 | N07 conditions | All eight families and AND/OR/NOT; actual branching, unknown/fail-closed/visibility and stale proof tests. |
| 2 | N08 composition | All six structures, mixed 3+ distinct primitives/cross-category combinations, parallel atomicity, ordered accepted dependencies, nested limits, conflict/replay/rollback. |
| 3 | N09 lifecycle | Persisted process identity mapped to F7 threads, start/pause/resume/terminal/aftermath, old saves. |
| 3 | N10 evolution | Real multi-turn scheduler, delay/repeat/condition, no duplicate time/resource, restore and termination. |
| 3 | N11 multi-event | Causal/strengthen/inhibit/merge/split, actual shared-state interactions and F7 lineage, no false relation or resurrection. |
| 4 | N12 director | Observe/no-intervention, six strategies/categories, styles, budget/cooldown and natural events unaffected; no forced hardship during normal play. |
| 4 | N13 dynamic recipe | Actual Fake JEV novel valid 3+ primitive graph from typed registry, invalid/rejected/stale/budget paths, verified reusable recipe and invalidation, zero calls on routine local reuse. |
| 5 | N14 full integration | Actual F5 review/creation, F6 autonomy, F7 evidence, F8 player actions/UI, URE 2.0 actual results, F3 persistence and local fallback. |
| 5 | N15 formal exit | All 25 operations covered (reuse counts only with real proof); cross-genre/long-run/negative/performance matrices, saved and ephemeral, no-provider, exact CI and independent main. |

## 9. Mandatory functional scenarios and safety

- Historical court/political fictional scenario: evidence and rumor distinction, scoped information transfer, independent actors, actual membership/authority constraints, investigation opportunity, no forced allegiance or outcome; meaningful branching and lasting consequences.
- Historical fictional border crisis: lawful external entity introduction and region state, supply/environment pressure, independent organizations and abstract URE contest, actual relief/negotiation opportunities and aftermath; no fixed invasion script or real-world military simulation.
- Modern workplace/business: membership/role eligibility, information asymmetry, resource transfer/allocation, market modifiers, actual production/competition and voluntary decisions.
- Cultivation: new lawful location, special environment and knowledge, competition under categorical capability rules, actual URE progress/production, branch on real outcomes.
- Science-fiction station: sustained energy constraint, allocation, repair project, actual facility eligibility, scheduled reevaluation, lawful relief and removal.
- Ordinary peaceful daily life and positive opportunities: director chooses none/foreshadow/opportunity as appropriate; no mandatory crisis or punitive hidden formula. Demonstrate natural NPC action with exhausted director budget.
- No pre-authored complete scenario-specific script for passing the matrix; build through common primitives/typed conditions and different mechanics, not merely rename resources. Each scenario verifies actual game effects, decisions and visible results.
- Run 7-day, 30-day, 365-day **game-time** fixtures with multiple relevant active processes, branching and terminating, merge/split, save/reload/backup restore, surviving historical effects. Compare different time chunking where equivalent, respect real decision stops, stable scheduler order, canonical event count, no effect after terminal state, no runaway or dropped due event.
- Negatives: forged IDs/refs/amounts, unsupported opcode, contradictory/unknown guard, stale version/revision, permission escalation, arbitrary new fundamental rule, forced NPC intention, invalid knowledge, duplicated effect, exhausted budget, conflicting resource use, recursion/unbounded loop, canceled/rescheduled trigger, exception rollback, retry/replay, old snapshot migration and isolation. Test real callsites, not only validator mocks.
- Performance: pin synthetic story-relevant workloads, concurrent active count, max due checks/steps/AST depth, queue/catch-up, Windows machine/runner baseline and latency/peak memory/throughput bounds before implementing. No post-hoc lowering. Record actual provider calls (zero), fake/local decision counts and bounded telemetry. No actual user save or provider. F10 alone validates real model quality/cost.
- Evidence per row: actual implemented code and consumer, fixture/version, expected vs observed effect, exact targeted/full logs, review/diff and precise branch/PR/Ready/main CI with formal exit. No data field, static text, interface or small pair example substitutes for all functional requirements.

NPL 2.0 formal exit requires N01–N15, URE joint integration and full engineering gates. F9 then performs project-wide cross-genre and long-run acceptance, F11 visual/portrait formal acceptance, F10 real-provider last.
