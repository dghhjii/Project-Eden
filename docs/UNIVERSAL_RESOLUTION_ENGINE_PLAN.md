# Universal Resolution Engine — current finite execution plan

Status: ACTIVE; URE-01, URE-02 finite acceptance complete; URE-03 formally exited; URE-04 first composition batch candidate. Source: [#240 exact proposal](https://github.com/dghhjii/Project-Eden/blob/84fa35d240a4691e6a1d244d6ff68129f12f4f5f/docs/UNIVERSAL_RESOLUTION_ENGINE_PLAN.md). F7 whole-phase exit: [#260 formal exit](https://github.com/dghhjii/Project-Eden/pull/260#issuecomment-7350759788); head `d0bac7c78d886a65e81749ad5db983d6f0859327`, merge `026135088e55ae9ef7d082ddc338e8a65a4a2568`, PR CI [46913800339](https://github.com/dghhjii/Project-Eden/actions/runs/46913800339), branch CI [46913949934](https://github.com/dghhjii/Project-Eden/actions/runs/46913949934), independent main CI [46915656242](https://github.com/dghhjii/Project-Eden/actions/runs/46915656242). All API/Web/Windows gates success; API 2268 passed / 2 skipped / 1 warning, F7 613 passed / 1 warning, F6 137 passed. #258 functional closure remains indexed in F7_ACCEPTANCE_MATRIX.md.

## Adopted entry decisions (2026-12-02)

The user's latest instruction authorizes URE entry and implementation, not a claim that every sample formula is frozen. Reconcile the proposal below with main: existing RulePackage v1, ActionExecutor, StateTransitionService, WorldReview, TurnCoordinator, accepted event evidence and session transactions are the actual owners. Four coherent batches from section 7 are adopted; further solver details are reviewed against actual consumers per batch. Historical scheduling locks in the preserved proposal refer to its original date and are superseded by the current master plan and #260 formal exit. NPL/F8 remain locked until their respective prerequisites.

URE-01 engineering choice: optional RulePackage attribute unit and actor-only deterministic Check template (formula v1, profile version, explicitly reviewed/curated parameter provenance and public trace). Integer capability and difficulty up to 1e9, efficiency/compatibility in 0..20000 basis points (10000=1), no floating rounding, X numerator B*F*K compared to D*100000000. Exact reviewed default or canonical attribute snapshot; no runtime invented value. Hard gates before settlement, no random draw for Check v1, ordinary configured costs/failure effects, blocked atomic candidate. F3 revalidates beginning snapshot and outcome, exact player label intent, existing accepted event with bounded public calculation explanation; no source-note leak. The actual world-review editor is the explicit configuration entry; unsolicited compiler Check actions are removed whole, not converted to unconditional success. Legacy disabled config remains unchanged. Only explicitly public actor checks; hidden values, uncertainty calibration, private reports, directed/aggregate contests, rates, composition and new persistent report schema are outside this batch. First tests must verify arithmetic, bounds, provenance, unit/ownership/eligibility, legitimate failure and rollback, saved/ephemeral and reload/idempotency, fake only, no added provider calls. Existing three CI jobs and dedicated URE-01 regression are mandatory.

## Preserved #240 design source (historical)

# Universal Resolution Engine (URE) — deferred architecture proposal

Date: 2026-12-02 | Status: PROPOSED / documentation only / not implemented / not an active task.
Repository: dghhjii/Project-Eden.
Design reference main: 1631ce550ac1f3b6bc797a06303dcbf8231dfd0f.

## 0. Scope, decisions and scheduling lock

User requirements from the current design discussion:
- The story should have locally computed, explainable outcomes, especially for battles and wars. The user does NOT want a separate battle game, battle-control UI, tactical map, or grand-strategy simulator.
- The same mathematical framework should accommodate individual and aggregate participants, technological/equipment differences, training, commanders, morale, terrain and fictional supernatural differences. No mandatory ten-tier scale or universal exponential power ladder; the user delegated formula design.
- Explain why an outcome occurred and where numerical inputs came from; do not let the narrative model invent the winner.
- Generalize the underlying mechanism beyond combat to cultivation, learning, production, research, competition and other story-relevant actions.
- Record the discussion in GitHub without disrupting ongoing development.

Engineering proposal (not a claim of user approval of every formula or parameter): optional Universal Resolution Engine (URE), reusing existing foundations. All sample constants and formulas below are initial candidates requiring validation. Inspiration: CK3-style abstraction of groups, commanders and environment; Age of Wonders-style capabilities, resistance and equipment components. No copying proprietary assets, code or exact balancing rules. This is fictional game mathematics, not a real-world military, economic or medical forecasting tool.

**Scheduling lock:** at the reference snapshot, F0–F6 formally accepted; #238 limited acceptance; active task F7-E11 first finite actual 3–5 NPC cooperation/competition loop; F7 remains OPEN. #215 unadopted, #170 locked. This proposal must not modify the active task, reopen accepted stages, unlock F8, or block any current PR. Existing order F0–F9 → F11 → F10 remains authoritative. Suggested review checkpoint: after formal F7 exit, before committing to any additional implementation; decide placement and finite scope against then-current master plan, dependencies and user authorization. Do not infer a new mandatory phase from this draft. Real model/provider verification remains F10, after F11 formal portrait/visual acceptance. No actual user saves or live providers during URE prototype work.

## 1. Architecture and ownership

WorldBible / reviewed WorldProfile: relatively stable optional numerical templates, capability definitions, provenance, rule/formula versions, permitted transitions and domain-specific parameters. WorldState: sole authoritative dynamic state (attributes, inventories, resource balances, progress, status, accepted events). URE is a pure bounded computation library, not a second world state engine, database, scheduler, agent fleet or economy simulator.

Pipeline:
1. F5 extracts evidence, proposes typed template/parameter candidates with sources and uncertainty; review, validate and freeze the applicable numerical profile.
2. F1 resolves existing canonical entity refs, attributes and components. Numerical snapshot is a read-side projection of the authoritative revision.
3. F6 / player / F7 propose an intent through existing F4 and F2 action contracts. No model-selected arbitrary formula, arbitrary writes or winner.
4. F2 validates permission, presence, knowledge, action prerequisites, resource ownership, request and rule identity; URE computes only within authorized scope.
5. F3 revalidates exact snapshot/config/version and atomically accepts legitimate state deltas and event evidence through existing settlement, persistence and replay fences.
6. F6 consumes accepted facts; F7 presents only accepted results within actor/player knowledge. A report or simulated outcome is not itself an accepted event.

Reuse RuleEngine, ActionExecutor, StateTransitionService, existing coordinator, entity catalog, resource/progress and opportunity mechanisms. Audit exact current paths and tests before choosing a new interface. Proposed module names are logical responsibilities only: NumericalProfile/Calibrator, CapabilityProjection, ResolverRegistry, BoundedComposition, ResolutionReport. Do not introduce files/classes without actual consumers. Optional mechanics disabled by default for worlds lacking the rule. Local fallback; no provider calls by solver; no per-NPC call. JEV chooses lawful intents or director candidates, DeepSeek extracts evidence or narrates, neither settles math. Preserve existing F4 admission budgets.

## 2. Typed numerical model and provenance

Five categories: stable attributes (aptitude, proficiency, base condition), capabilities (rate or effect, channel, eligibility, target and coverage), resources (balances, quantities, units), transient states (fatigue, integrity, morale, availability), environment (compatibility, difficulty, capacity). Separate base values from derived values and temporary modifiers. No genre-specific hardcoded class hierarchy or fixed universal power scale.

Suggested profile contracts (names not final wire schema):
- AttributeSpec: id, value type, unit, domain bounds, aggregation semantics, mutability, source rule.
- CapabilityTemplate: id/version, base parameters, required attributes, equipment/component contributions, cost model, effect channel, supported targets, constraints and solver id.
- EvidenceRef: source span or accepted event, extraction method, status (explicit / inferred / default / generated / user-reviewed), uncertainty interval, assumptions, profile version.
- EntityCapabilityProjection: canonical entity ref, active template and modifiers, derived capability values, resource/state refs. No duplicated authority.
- EnvironmentProfile: scoped compatibility/capacity/difficulty, effective interval, source, unit.
- ResolutionRequest: authorized action identity, actor/targets, domain solver/version, duration, goal and current snapshot digest; no free-form state writes.
- CandidateResolution: typed outcome, proposed scoped deltas, actual duration/cost, provenance, calculation trace, limitation/uncertainty, terminal reason. Acceptance belongs exclusively to F2/F3.
- ResolutionReport: accepted occurrence/revision binding, input snapshot/config identity, formula version and seed, actual before/after, rejected/blocked reason, dominant factors, optional bounded counterfactuals, audience/knowledge policy.

Use explicit dimension and unit checks, integer quantities where necessary, fixed precision or documented rounding for resources, finite numbers, bounded ranges, zero handling. Do not add incompatible quantities. Any persistence fields/migrations require separate contract audit and compatibility/backup tests; prefer existing WorldBible/WorldState representations where lawful. Historical events retain the formula/profile version that produced them; recalibration cannot retroactively rewrite accepted history.

### 2.1 Numerical initialization and calibration

The objective calculation must not acquire arbitrary input numbers when conflict begins. Generate values before the action or at authorized first materialization under a frozen template; reuse existing values on reencounter/reload. Base defaults are game design choices, not facts from a novel. Extract relative relationships and qualitative traits, not fabricated exact numbers. Example: ordinary Foundation Establishment vs Golden Core cultivation; advanced fictional industry vs traditional industry; novice vs expert proficiency. A phrase such as "much stronger" is not evidence of exactly 3x. A prior win alone does not identify attack and defense separately.

For positive scalar parameters with meaningful ratio comparisons:
  x_i = ln(B_i)
  ln(r_min) <= x_j - x_i <= ln(r_max)
  minimize sum_i w_i * (x_i - x_i_prior)^2 + bounded soft-constraint penalties.

Fix an anchor per comparable unit/channel to avoid arbitrary scale. Ordinal evidence yields order constraints or disclosed priors, not precise ratio constraints; hard rules only from reviewed explicit settings. Detect contradiction/infeasibility, preserve evidence, expose unresolved assumptions rather than silently overriding. Treat zero/absolute immunity as categorical constraints, not log values. A solver is optional after MVP: curated, reviewed bounded templates and simple validation suffice initially. Do not imply an optimization result has been measured from a novel.

A candidate derived rate: B = B0 * I * G + E, where I is bounded individual variation, G authorized growth, E compatible additive equipment effect. Equipment granting a new capability creates a component, not a mandatory scalar bonus. For nonlinear stacking use explicitly registered rules. Template-generated variation uses stable entity identity/seed and is saved once when authorized. If an important unknown could alter the result, return insufficient_data or a disclosed scenario interval rather than claim certainty. Distinguish world truth, actor belief and visible information.

### 2.2 Growth and state lifecycle

Authorized experience x can use a bounded curve:
  A(x) = A0 + (Amax - A0) * (1 - exp(-k*x)).
Amax is the current stage ceiling, not an eternal global cap. Advance only with accepted actual effort, elapsed time and resources; transitions unlock reviewed new template/stage ranges. Injury/fatigue affects current usable performance without rewriting permanent ability. No double charging one factor through several modifiers. No free increases on model narration, retries or time replay. A materialized attribute change must have a lawful source and before/after evidence. Persist only story-relevant entities and activities.

## 3. Common mathematical protocol

World state update: S_next = ApplyAccepted(S, deltaS), NOT arbitrary numerical addition over the entire world.
Generic rate-based action: V_potential = B * F * K * t_eff.
B is rate in effect units/time; F is bounded efficiency (skill, organization, condition, as applicable); K is scoped interaction/environment compatibility; t_eff is actual eligible duration.
V_actual = min(V_potential, applicable resource, capacity and target limits in the same effect unit).
Where rates/costs depend on state, solve by bounded substeps instead of the closed form. Hard eligibility gates precede probabilistic or quantitative evaluation. A resource limit is derived from actual balances and cost rates, not guessed. Define zero-rate/zero-cost conventions and clamp to lawful nonnegative quantities. No assumption all six primitives must use exactly the same formula. Domain-specific transformations of effective performance into effects are registered, typed, versioned and deterministic.

Outcome types distinguish invalid/blocked (not executed), completed success, executed failure (legitimate costs may be retained), partial, ongoing, stalemate, insufficient_data. Separate rejected proposal from failed in-world action. Never force a winner or success merely because a computation budget expires.

## 4. Solver registry — six logical primitives

### 4.1 Check (ability versus difficulty)
X = B * F * K; hard gates first. Deterministic pass if X >= D. Optional calibrated game probability p = sigmoid((X-D)/s), s > 0, only where rules authorize uncertainty; stable numerical implementation. Bound sampling, use canonical event/attempt seed and exactly one accepted draw. Not a real-world probability claim. Example: a student with capability 80, efficiency .9 and K=1 has X=72; threshold 65 passes a deterministic check. Optional sigmoid with s=10 gives about 66.82%, only if that stochastic rule is explicitly chosen. No random bypass of qualifications.

### 4.2 Contest (directed effects, dynamic state)
For abstract fictional confrontation, not an operational combat simulator:
  N_eff = min(N0 * H, C_participation)
  P_A_to_B = N_eff_A * A_A * F_A * K_AB
  P_B_to_A = N_eff_B * A_B * F_B * K_BA
  deltaH_B = min(H_B, P_A_to_B * dt / D_total_B)
  H_next = max(0, H - deltaH)
  M_next = clamp(M - alpha * deltaH + R, 0, 1).

N0 is original cohort count; H in [0,1] is abstract usable state, not directly deaths. D_total = N0 * D_unit for a homogeneous cohort; define D_total consistently for equipment/structures. Do not multiply H again if already represented in N_eff. A is per-unit effect rate, F includes only applicable independent proficiency/coordination/command/morale/resource factors, K is target-specific interaction after permission and hard immunity. N_eff is a participation budget, not a claim that fractional persons exist. A target's aggregate state and count must not both be decremented from the same abstract loss. Any actual named injury/death/personnel or inventory changes require separately lawful mappings, consistent accounting and F3 evidence; no fabricated casualties.

Use a single beginning-of-step snapshot for simultaneous effects and atomic updates. Per-effect coverage limits and finite use/cost budgets prevent a single-target effect from being spread across unlimited targets or all members from acting independently of eligibility. When needed use homogeneous cohorts by capability/equipment/state and independent important NPCs; no duplicate membership or averaging incompatible capabilities. Identical cohort split/merge must not create extra budget; compute caps and shared resources once at the appropriate scope. Hard immunity K=0 cannot be overcome just by adding numbers or randomness; distinct supported ability channels can have different K. An invulnerable unit is not necessarily the winner: objective, reach, coverage and endurance matter. No universal power tier or fixed realm multiplier. No tactical planning, maps, weapon performance databases, real-world military calibration or independent battle UI.

Morale responds to actual abstract state loss and accepted events, not unconditional decay from mere relative strength. R is an explicitly authorized bounded recovery/pressure term; commander influence assigned to defined factors, not repeated generic bonuses. For non-biological units use applicable status/control or omit morale. If both sides cannot act, stalemate or ongoing; if both lose ability, mutual termination; if objectives satisfied, return objective-specific outcome; if step budget exhausted, ongoing/indeterminate, not invented victory. Handle objective-based retreat/disengagement through existing autonomy and legal state transitions.

Illustrative one-on-one fictional cultivation fixture (not calibrated): A_A=D_A=300, A_B=D_B=100, N=1, H=1, proficiency=.9, morale=.8, K=1, dt=.2, alpha=1.2, R=0. First-step P values 216 and 72; deltaH_A=.048, deltaH_B=.432; H_A=.952, H_B=.568; M_A=.7424, M_B=.2816. This is arithmetic from assumed values, not evidence for a real novel's realm ratio. Later stages must recompute from new states. Historical-flavored fictional fixture should vary equipment, training, morale, organization, commander and environment independently; an inferior group can lose despite more participants without hardcoding its defeat. Test abstract individual vs 10,000-member cohort and two-group interactions for bounded computation and immutable categorical gates. Do not create a military simulation system or a strategy-game UI.

Other contests (sports, competitions, negotiation and commercial comparisons) can reuse directed comparison and outcome contracts, not necessarily damage or morale equations. Independent NPC consent and personality are not reducible to scores.

### 4.3 Progress (time, effort and resources)
rate = base_rate * F * K
t_eff = min(requested_duration, available_actor_time, applicable resource balance / per-time cost, remaining_progress / rate).
delta_progress = rate * t_eff.
All relevant rates must be positive for division; a zero rate means no progress, zero-cost resources impose no limit. Rules specify costs for attempted but unproductive activity. Example: base 12/hour, F=.75, K=1.25, requested 4h, balance 18, cost 6/h, initial 60/100. t_eff=3h; cost 18, gain 33.75, progress 93.75. No extra world clock advance. Supports cultivation, learning, training, research, construction. Completion does not automatically authorize a separate breakthrough.

### 4.4 Production (bounded resource conversion)
batches = min(requested_batches, floor(R_i/c_i) over positive costs, capacity, time limit).
input consumed = batches * per-batch cost; output from registered deterministic yield or seeded quality check, with explicit integer rounding and failure/byproduct policy. Example: 32 material, 10 energy, costs 4 and 2 per batch, capacity 6, time sufficient, requested >=5. Five batches; 20 material +10 energy consumed; with fixed one product/batch and .8 aggregate qualified fraction, four qualified and one unqualified output. Remaining 12 material, zero energy. No real chemical recipes or manufacturing claims. Input and output dimensions need not match; balance each resource according to explicit sources, sinks and transformation recipe, not universal conservation of all abstract resource types.

### 4.5 Allocation (scarce opportunities)
Filter eligibility, participation and consent. For comparable normalized features, score_i = sum(w_j * z_ij), w_j >= 0, sum w=1; deterministic tie rule or permitted fixed-seed lottery. Apply capacity, unique identity, reservation, acceptance/decline and expiration through existing F7/F2/F3 opportunity and allocation authority. Do not implement a second allocation ledger. Scoring does not compel a person's choice.

### 4.6 Transition (gated state change)
G = all(required_predicates) (equivalent to product of binary gates). If G false, transition blocked; if true, run registered success rule/check if necessary, consume allowed costs and commit actual transition. Examples: cultivation breakthrough, technology unlock, project milestone, qualification. No hidden arbitrary model writes or unearned promotion.

## 5. Composition and time

Use bounded typed acyclic workflows or explicitly bounded state transitions, not generated executable code, arbitrary DSL expressions, recursive calls or generic scripting VM. A workflow may use the above primitives in order, with conditional branches and a declared shared resource ledger, time budget, effect write set and atomicity policy. Examples: study -> progress -> check; cultivation -> progress -> prerequisite check -> breakthrough transition; fictional production -> eligibility -> resource conversion -> quality check; competition -> scores -> existing allocation. Each primitive needs a real consumer; avoid adding dormant components.

Reuse existing world clock, actor plans and accepted event intervals. A pure calculation receives lawful interval; it cannot independently advance time or dispatch another social pass. For stable rate integrate directly, otherwise bounded steps up to next meaningful condition (completion, exhaustion, interruption). Concurrent actors share resources/reservations and cannot overbook the same time or inventory. Same elapsed interval cannot be processed twice across save/reload, retries, or an aggregate catch-up. Event-driven story-relevant actors only; no permanent world-wide background tick, large independent NPC simulation, real market or military campaign system.

## 6. Explanation, uncertainty and replay

Report initial inputs and evidence/default assumptions, formula/profile version, before/after, constraints that bound action, actual resource/time effects, terminal condition and accepted event identity. Include intermediate traces only within bounded size. For positive multiplicative terms log(P_A/P_B) = sum log(x_Ai/x_Bi) explains initial factor ratios, not exact causal shares of final victory. Zero and categorical gates need explicit reason codes. For nonlinear interactions optional bounded counterfactual re-runs on detached input use identical seed/versions, change one well-defined factor, never write state. Counterfactual results are predictions, not facts; no claim of precise attribution percentages without defined attribution algorithm.

Distinguish uncertainty of missing data, stochastic execution and autonomous intent. Fix materialized values once under reviewed ranges; never repeatedly reroll an entity to fit plot. Preserve exact seed and RNG algorithm/version for authorized stochastic occurrence; idempotency must prevent retry rerolls. For unresolved critical data, fail closed or report range/sensitivity; don't invent precision. Reports may be player-visible only through actual knowledge scopes; hidden true capabilities used by engine must not leak through full calculation trace, prompt or UI. Narrative distinguishes accepted facts, predictions and character beliefs.

## 7. Finite implementation proposal (not scheduled)

Review prerequisites against latest main and use concrete consumers:
- URE-01: minimal typed numerical contract, curated templates/provenance, pure Check and actual lawful accepted action on saved and ephemeral paths; old disabled profile unchanged.
- URE-02: Progress and bounded Production with actual consumer, time/resource conservation, completion and exhausted/blocked/failure outcomes; use existing F3 commit and accepted events.
- URE-03: Contest pure solver, directed capability, immunity, aggregate capacity/coverage, objective-based termination and bounded reason report; synthetic individual, historical-flavored groups and fictional supernatural mismatch cases. No combat gameplay/UI, real-world calibration or large population runtime.
- URE-04: bounded workflow composition, reuse existing Allocation/Transition, F5 evidence mapping, F6/F7 consumers, saved/ephemeral joint acceptance. Integrate only supported domain formulas; other domains opt out.
- Defer automatic optimization, advanced growth, sophisticated attribution, general economics and all additional domains until real need. No mandatory universal full simulation. Avoid endless speculative abstraction or PR per minor variant. One cohesive independently testable slice at a time, with exact existing PR/main CI gates and concise handoff.

Suggested finite validation matrix: deterministic same input/version/seed, actor and target ownership, hard prerequisites, zero/negative/nonfinite invalid inputs, unit compatibility, exact bounds/rounding, monotone direct effects with fixed other inputs, symmetry in symmetric inputs, hard immunity, both-zero/stalemate, no forced winner, finite step budget, stable step refinement within stated tolerances, aggregate split/merge consistency within stated precision, no duplicate named member, no duplicate resource or time usage, legal executed-failure costs, illegal proposal no costs, rollback/stale revision/409/replay/reload, no prediction-as-fact, private knowledge, no additional provider call, disabled-world compatibility. Validate synthetic historical/fantasy/modern/campus/scifi examples on same mathematical kernel (not real-world predictions). Numerical constants, tolerances and performance budgets must be recorded when tested, not asserted now. Full F9 cross-genre requirements remain unchanged, F11 then F10.

## 8. Non-goals and handoff

No fixed universal 1–10 scale; no military strategy, tactical simulation, battle-control UI, independent scheduler, physical/world-economy simulator, generated executable code, alternate database or authoritative state. Do not make affection, consent or personality a deterministic score threshold. The proposal is a lightweight optional objective resolution capability for story-relevant events. Local mathematical consistency is not real-world predictive validity.

Open questions for later review: exact existing attribute units and typed extension seams; minimum profile representation and old-save compatibility; which numerical templates can be automatically accepted vs reviewed; actual choice of rounding/RNG/step tolerance; report privacy and persistence; how much aggregate state maps to actual effects; proposed placement relative to F8. Do not start implementation until the ongoing task and formal phase exit allow review and the master plan/status/roadmap are updated under existing authorization.

Documentation-only handoff: independent draft branch; no modifications to main, active work branch, master plan, status, roadmap, phase gate or production code. Current active work stays F7-E11 per PROJECT_STATUS at reference snapshot; subsequent main changes take precedence. This separate proposal is not a development handoff replacing PROJECT_STATUS. No implementation, local or CI test result, model/provider run, actual save access, merge or URE acceptance is claimed. At adoption, re-read latest source/tests/contracts and resolve phase ownership before updating authoritative navigation.


## URE-02 bounded work batch — candidate

URE-01 accepted: [#259 URE-01 formal acceptance](https://github.com/dghhjii/Project-Eden/pull/259#issuecomment-7351322947); exact main `d6083c242d172a1c143399b6e3d83ef5d38f215d`, independent CI [46919402340](https://github.com/dghhjii/Project-Eden/actions/runs/46919402340), API 2309, URE-01 40, F7 613, F6 137 passed. No change to prior accepted Check formula.

Engineering choice under #240 §§3, 4.3, 4.4, 5: actor-owned bounded integer attributes (explicit resource/output units and nonnegative capacities), optional reviewed objective_work recipe, mutually exclusive with Check or static cost/effect arrays. Progress uses exact integral ticks/minute B*F*K; author may choose finer fixed-point ticks (e.g. 400 ticks per point) to preserve fractions; reject nonintegral tick rates rather than silently round. Effective whole-minute interval is the minimum of requested time, every resource's floor(balance/cost), and ceil(remaining/rate); final minute may be clipped to target, and the whole used minute is charged. Zero rate/capacity/affordability means blocked, zero action time/cost. Production uses min(requested batches, batch capacity, floor(time/minutes per batch), floor(output room/yield), floor(balance/cost) for every input); fixed yield, whole batches, no quality RNG or byproducts in this finite version. Each input is debited only in its own unit, up to three distinct inputs; no same-attribute recycling or extra static effects. No independent actor time ledger: the one-action-per-turn explicit player interval uses the existing world clock, and F3 accepts only exact independently recomputed attribute changes and actual duration; model-suggested extra elapsed time cannot be added to this explicit action. Partial work is lawful accepted work, not a completed long-term goal. No unproductive failed-work costs in this v1 (Check retains its prior explicit failure costs). No arbitrary resource conversion outside reviewed recipe, aggregate ownership, concurrent scheduling, private trace, automatic calibration or nonlinear rate integration. Actual consumer is existing saved local rule path and ephemeral fake model proposal; narrative uses accepted occurrence summary, not model claim of full completion. Existing review/compiler and opportunity fences must reject unsupported objective-work configuration. Regression: arithmetic/time/cost/capacity/zero and multiple resources, config/units, bounds, model intent, actual saved/ephemeral/reload/409, blocked action and no extra clock, explicit review; exact API/Web/Windows gates plus dedicated URE-02 tests. Candidate only until full review and independent main acceptance.


## URE-03 bounded fictional contest — #262 finite batch accepted

URE-02 accepted: [#261 URE-02 正式验收](https://github.com/dghhjii/Project-Eden/pull/261#issuecomment-7351902199); exact main `c2a8042a97c2b74f94435fa4a1b4e7ef9f924157`, independent main CI [46924458689](https://github.com/dghhjii/Project-Eden/actions/runs/46924458689). API 2341 passed, URE-02 30, URE-01 40, F7 613, F6 137, F5 193. No change to previously accepted formulas.

Engineering choice: a public, explicitly preauthorized fictional score contest, not a simulator of military or physical confrontation. The smallest actual dual-entity consumer is the existing player RulePackage action with a unique exact label, reviewed fixed counterpart character, distinct identity, authoritative co-presence and hard prerequisites. Both sides use dedicated bounded integer contest-point and contest-credit attributes from the original WorldState; missing or corrupt counters fail closed. One anonymous homogeneous representation per side; no named-member list, independent actor autonomy, real organization membership, personnel or inventory effects. At each simultaneous whole-round snapshot, side score increment is floor(min(authored cohort count, participation cap) × authored game points per round × directional compatibility basis points / 10000), or zero when contest credits are insufficient. Zero compatibility is absolute for that direction. Credit debits only on positive scoring, scores capped at the reviewed objective. Counts remain fixed; the shared cap applies once per side. Exact integer rounding at the side level, no RNG; one round = one existing world-clock minute, max 60 rounds per action. No forced winner: actor objective, counterpart objective, both objective, ongoing or stalemate are distinct. Already-terminal/no-positive-round attempts blocked without contest cost/time; accepted action success means interval settled, not victory. Partial results persist as existing attributes and can resume with a new lawful request. No actual NPC injury, death, consent, group mobilization, military prediction, tactical/equipment or environment model, physical morale/integrity simulation, named-cohort splitting, hidden reports or additional provider. General workflow composition, allocation/transition integration remain URE-04. This finite score-counter design is an explicit narrower engineering choice within §4.2's abstract contest contract; do not treat unsupported physical/organizational semantics as implemented. Reassess remaining applicable URE-03 obligations before exit.

Actual integration: F2 validates fixed counterpart and existing action preconditions, computes detached candidate; F3 recomputes from original and projected snapshots and checks the complete attribute write-set and actual duration before accepting a bounded public event. Exact reviewed local selection uses the fixed target; ordinary targeted routing is unchanged. Ephemeral fake proposal must match exact intent and target; accepted event determines narration, not model winner. WorldCompiler discards unsolicited objective_contest actions; WorldReview checks units, bounds and exact counterpart identity. No new schema or second state writer. Test pure outcomes, direction/zero/capacity/credit/budget, target/authored conditions/presence, forged candidate rejection, actual saved/ephemeral/reload/409 and review. Existing full API/Web/Windows and dedicated URE-03 regressions required.


### URE-03 same-batch hardening

Optional dedicated public contest-readiness counter (0..10000 bp) adds dynamic, nonphysical game-state effects: each side's effective anonymous participation is capped once from its current readiness; configured debit to the other side's contest-only readiness occurs only when the source scores positive points. Both computations use the same beginning-of-round snapshot; no physical damage, casualties, morale prediction, real organization or tactics. Credits and readiness remain distinct; zero compatibility, zero readiness, insufficient credits and integer floor cannot produce scoring. Full readiness reproduces the initial score-only mode. The exact event reports potential versus actual score, credits and readiness. Each reviewed contest uses dedicated non-overlapping counters, already materialized on world initialization; a corrupt or missing participating counter rejects the entire turn before sanitation, preventing reset/retry. This is opt-in and does not alter legacy worlds. Added pure dynamic simultaneous/zero tests, separate-counter contract, and real multi-turn saved/reload/duplicate/terminal and corrupt-retry regression. No URE-04 composition or reset workflow.


## URE-03 finite exit evidence follow-up (#263 accepted, 2026-12-03)

#262 [formal finite acceptance](https://github.com/dghhjii/Project-Eden/pull/262#issuecomment-7356573498) at main `681b87e6ea627daf84dc736bfc7667e3f2fe96d3` is the baseline. The complete batch is accepted; the follow-up below must itself pass exact-head branch/PR and independent merged-main CI. Review against adopted §7 and the applicable §4.2 / §6 finite contract, not the historical illustrative formulas.

| Applicable requirement | Evidence / action |
| --- | --- |
| Pure deterministic bounded Contest; exact integer arithmetic, unit/bounds validation, symmetry and objective terminal states | #262 test_objective_contest.py outcome cases, dynamic readiness, zero-round/terminal guards; unchanged solver semantics. |
| Directed compatibility and categorical zero; actual reviewed identity/presence/prerequisites | #262 zero direction, fixed target, authored conditions and F3 authority tests; follow-up explicit zero-score reason tests. |
| Aggregate participation / coverage | #262 one anonymous aggregate per side, cap applied once, single fixed counterpart, credit charged once per scoring round, 10000 bound; follow-up distinct actual group-score fixture. Multi-cohort or named-member partition is not supported and is rejected, not asserted implemented. No multi-target effect or membership authority; fixed target is the finite coverage bound. |
| Objective/ongoing/stalemate termination; time, resource, retry and reload | #262 round budget, exhaustion, saved/ephemeral, replay and dynamic resume; follow-up exact whole-round partition (same total rounds, same inputs and no intervening action), not continuous/sub-round refinement. |
| Bounded public reason report | Gap in #262: source/version, potential and before/after are present but initial constraint/zero-score reason and authored numeric inputs are not explicit. Follow-up derives these from the same pure eligible-score helper, records one primary reason in deterministic order, and reports both terminal zero-score reasons for stalemate. Existing accepted event summary is the only persisted report, no free-text source note or private values. Maximum event 500 characters; test maximal valid numeric input and real saved/ephemeral presentation. |
| Meaningfully different synthetic individual, historical-flavored group, and fictional supernatural mismatch examples | #262 five genre labels and pure varied numbers. Follow-up executes differently configured nonphysical festival score-group and fantasy puzzle-channel fixtures through actual saved/local and ephemeral/fake APIs; no physical model, personnel, military calibration or injury. |
| F2/F3 ownership and complete atomic write set, review admission, no forged outcome, actual accepted narrative and legacy compatibility | #262 accepted authority, review/compiler, forged-candidate, saved/ephemeral and full-suite evidence; follow-up does not change write authority or supported configurations. |
| Non-applicable historical design suggestions | Real-world calibration, physical/organizational effects, actual named group split/merge, continuous step refinement, RNG, private reports, advanced attribution, automatic calibration, combat UI and population simulation are not supported by the adopted finite public game-score contract. No claim of implementing them. F5 mapping, composition/Allocation/Transition and F6/F7 joint consumers remain URE-04. |

Report inputs are fixed reviewed numeric fields in actor/target order (anonymous count, participation cap, game points per entry, direction basis points, credit charge, game-readiness debit). Initial eligible points are explicitly before objective clipping; they are not a promise of future scores. Primary zero reasons are zero direction/rate/cap/readiness, insufficient credit, or integer rounding; positive reasons describe capacity/readiness or normal availability. Stalemate additionally reports the two final zero reasons. A terminal result is never labeled an executable new interval. Historical already-accepted events are not rewritten.

No change to score formula, counter schema, provider routing, persistence, UI or CI workflow. URE-04 remains locked until this candidate completes all gates and applicable exit evidence is reviewed.


## URE-03 formal exit and URE-04 entry (2026-12-03)

[#263 whole-stage exit](https://github.com/dghhjii/Project-Eden/pull/263#issuecomment-7357623396) is authoritative for #262 + #263 evidence and finite limits. Main `8061c13cbf3f2c81e6d1ba5ebf6cac08c807a0d7`, independent main 46960586908 all three gates green. URE-04 is now the sole active phase, not NPL or F8.

First coherent composition candidate: optional reviewed `ActionRule.objective_work_gate` (existing ObjectiveCheckSpec) only with existing objective_work, mutually exclusive with ordinary objective_check/contest through existing work/contest constraints. This is a two-stage acyclic Check -> Work workflow, not a general script or a new state writer. Read an actual present bounded unit-compatible actor capability at the beginning snapshot; no new default recovery for a missing gate capability, no gate cost/time, failure blocks work. On pass, the existing Work solver owns exactly one interval and resource/output ledger; partial output is not completion. Gate is evaluated again in F3 against original and projected state, exact gate result matched, conditions validated, complete work write set and actual duration checked. Accepted occurrence includes bounded Check and Work reports, no raw source notes; a combined trace exceeding 500 characters fails closed. WorldCompiler removes unreviewed gate actions (including standalone invalid gate), WorldReview uses existing objective-action validation. No new persistence columns, generic VM, provider, or additional action dispatch. Existing saved local and ephemeral fake paths use same consumer; verify configuration, gate failure/invalid/missing input, partial work, forged candidate, time, idempotency and old work tests. Exact PR/branch/main API/Web/Windows gates before acceptance.

Remaining URE-04 applicable requirements: assess lawful existing Allocation and Transition consumers, bounded sequencing beyond this two-stage case, F5 evidence/parameter mapping and F6/F7 accepted-result use, saved/ephemeral joint evidence, then formal URE whole-phase exit. No claim that this first slice fulfills them. No real provider or real user save, no premature NPL/F8.


### URE-04 same-PR Allocation and Transition candidate

First commit `4dd41dd620232afa35b420fea424038af2bfe086` branch 46963479670 and PR 46963532891 both success (API 2412 passed, 2 skipped, 1 warning; Check 40, Work 45, Contest 55). Intermediate evidence only. Keep #264 Draft until the whole coherent module closes; no parallel PR.

Optional `objective_allocation_gate` reuses ObjectiveCheckSpec and only permits a bounded zero-time, actor-only existing opportunity claim with at most one small positive reward separate from the gate attribute. No new slot, reservation, ranking ledger or consent mechanism. Existing opening/claim legality evaluates the explicit present public gate at opening and claim, then F2/F3 preserve existing capacity, identity, deadline, acceptance and terminal semantics. A low gate blocks player eligibility, not an NPC's autonomous decision or the existence of a retained historical opening; ordinary opportunities unchanged. Gate does not distinguish duplicate mechanisms. Compiler strips unsolicited configuration; review rejects a gate without the real opportunity definition. F3 rejects missing/corrupt opt-in gate snapshots before sanitation, and independently compares original/projected gate and the exact checked action write set, outcome and duration from the existing deterministic interpreter. No new event grammar: actual qualification transitions retain their Check trace; actual slot events remain canonical for F6/F7 evidence consumers. Tests include reviewed gated work admission, invalid standalone allocation, forged transition candidate, repeated corrupt snapshot, actual two-API qualification-to-opening-to-claim chain and shared NPC independent choice. Remaining source evidence mapping and full joint exit evidence are not claimed done; new head must pass exact CI.


### URE-04 reviewed source mapping and joint-consumer candidate

Intermediate head `d1ae8a17d0a50b879e7136290cb148797268eabe`: exact branch 46965549587 and PR 46965561958 both API/Web/Windows success. Full logs: API 2420 passed / 2 skipped / 1 warning; F5 196, F6 137, F7 616, Check 41, Work 47, Contest 55. Keep same Draft PR #264.

Optional bounded ActionRule objective_parameter_evidence maps an explicit allowlisted typed integer leaf and exact value to a reviewer-selected SourceSpan (max 360 Unicode code points within one supplied F5 manifest unit). The existing review edit binds a SHA-256 of that literal excerpt, rejects stale digest, missing/invalid/duplicate paths and changed values, and saves only confirmed WorldBible JSON with its existing immutable review receipt. Related reviewed attributes, costs and duration are included; curated formula defaults cannot be presented as sourced settings. Review reports bound mappings and reviewed parameters without literal evidence, not semantic proof, inferred exact numbers or canon. No new source prose or database table; repository source-span validation verifies saved bindings against original source. Compiler strips unreviewed objective actions; director projection omits review-only locators. Manual review with a supplied source span is the finite mapping interface, not automatic extraction/calibration or an extra UI/editor. Unmapped settings retain reviewed/design provenance.

Joint actual API fixtures exercise partial gated Work -> qualification -> existing shared opening -> checked withdrawal -> F6 independent NPC choice/wait -> F7 canonical retained claim/opening, with zero forged time, exact resource usage and duplicate/reload checks. Prior #264 tests exercise successful player claim, corrupt snapshots, forged effect rejection, and independent authority. Preserve existing capacity, expiry, refusal, identity, knowledge and canonical event grammar.

#### URE-04 finite exit matrix (candidate; no formal acceptance yet)

| Applicable item | Implementation / required evidence |
| --- | --- |
| Bounded acyclic composition, shared resource ledger, no extra clock/writer | Check -> Progress/Production entry gate (first commit); existing Work exact interval, resource/time/retry tests; joint composed workflow on both APIs. |
| Allocation reuse | Reviewed numeric eligibility only; existing opportunity lifecycle, capacity 1, F2/F3 claim, duplicate/reload/refusal/expiry/knowledge regressions; NPC autonomy independent of player's gate. No new rank/lottery/consent mechanism. |
| Transition reuse | Checked deterministic existing success/failure effects, F3 exact detached recomputation and write-set equality; forged-effect, cost/time and legacy tests. |
| F5 source/parameter mapping | Allowlisted exact typed parameters and supplied-span digest, manual review and confirmed immutable snapshot, invalid input/changed value/curated default/source mismatch regressions, no unsolicited model-authored parameter authority. No automatic calibration or semantic source verification. |
| F6/F7 consumers | Actual local NPC preference, accepted canonical opportunity record, actor knowledge and F7 retained event evidence; joint two-API Work/Transition/Allocation sequence, existing old lifecycle and presentation suites. |
| End-to-end and regressions | Exact URE-04 targeted CI plus all existing F5/F6/F7/URE and API/Web/Windows checks, code review, final same-head PR/branch, Ready-triggered run if applicable, independent merged-main and formal whole URE exit. |

The finite architecture does not implement arbitrary workflow graphs, recursive calls, automatic source-derived balancing, generalized allocation across many actors, private inference, a second scheduler, new schema version, or actual provider execution. Do not treat any candidate row as accepted before final validation. No NPL/F8 until formal URE exit.


### Final-review composition snapshot and interval hardening candidate

Head `ac2d6023df6636d69be3f761e88f0ff4716e3966` branch 46968434902 and PR 46968445816 both green (API 2427, URE-04 157, F5 201, F6 137, F7 618; 2 skipped / 1 warning). Joint Work/Transition/Allocation tests, including unchanged exact minute/resource/qualification assertions, passed after the fake proposal revision fix.

Final audit identified a narrower remaining integration risk: legacy attribute initialization can repair a corrupt upstream Check capability/cost before an opt-in qualification workflow's subsequent retry. Protect present actor attributes of gated Work/Allocation and deterministic Checks that write a gate attribute, before initialization. The gate itself still requires a present snapshot; ordinary missing non-gate values retain existing configured-default semantics. Reject invalid present dependencies atomically, including on an unrelated intervening turn. Checked transitions feeding a gate use the actual authoritative interval, not model-requested extra time; lawful executed failure retains configured costs, insufficient costs block without action time or cost. Standalone URE-01 and disabled-world initialization/clock semantics remain unchanged. Tests exercise corrupt capability and resource across retry, lawful success/failure and blocked action with a forged 99-minute delta. All final head gates remain required.
