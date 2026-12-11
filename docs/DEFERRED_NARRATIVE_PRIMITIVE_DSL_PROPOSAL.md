# Deferred proposal — composable world primitives and Narrative DSL

Date: 2026-12-02. Status: **proposed / deferred / not adopted / not implemented**.
Review baseline: main `f3b2c59d3d25a0ae2dfc1fc7b9c0fac65e2bf270`. User requests preserving the discussion in GitHub without affecting current development. The user endorses exploring composition from basic primitives rather than hand-writing a dedicated event for every plot; the detailed taxonomy, contracts, order of future implementation and limits below are engineering proposals, not frozen user decisions.

## 1. Scope and continuity fence

Current F7 remains the sole active phase. PROJECT_STATUS at the baseline names F7-E03 terminal-goal resolution branch consumption as the unique next task. #245 is a finite accepted slice, not full E03/E11/F7 exit. Do not add tasks to current F7, reopen accepted work, change exit criteria, modify main status/roadmap/master plan, merge this draft, change #215/#240/#170, or start URE early. Keep the adopted sequence F0–F7 formal exit → URE formal acceptance → F8 → F9 → F11 → F10. Review this proposal alongside the latest URE proposal (#240 is draft at this baseline) at the appropriate future planning checkpoint, after F7 exit; a possible post-URE primitive extension is only a suggestion and cannot insert a mandatory phase or block F8 without a later explicit scope decision. F10 remains the last live game-model/provider validation. This is not an instruction to the active coding agent.

References:
- [Master plan §8 and §25](PROJECT_MASTER_PLAN.md)
- [Current F7 plan §6–10, §40–47, §50](F7_EMERGENT_NARRATIVE_DIRECTOR_PLAN.md)
- [RulePackage v1](../apps/api/app/services/rule_engine.py)
- [ActionExecutor](../apps/api/app/services/action_executor.py)
- [Current composition regressions](../apps/api/tests/test_external_composer.py)
- [Deferred URE proposal #240](https://github.com/dghhjii/Project-Eden/pull/240)

## 2. Design intent

Eden is a story-first, genre-neutral Galgame, not a whole-world simulator. Avoid coding hundreds of fixed scripts (invasion, famine, scandal, secret realm, expedition, etc.). Treat a complex plot as a bounded composition of typed operations over existing world definitions and accepted state. A reusable plot template is optional syntactic sugar, not a new executable primitive or compulsory story.

Distinguish three layers:
1. World objects: entities, typed attributes/resources, relationships, places, knowledge, goals/plans/tasks, accepted events.
2. General rule operations: checks, arithmetic, assignments, transfers, probability, time, authorized actions.
3. Director-authorized effects: narrowly scoped system actions with independent legal authority and real consumers; not every operation in layer 2 is available to a director.

Current facts: RulePackage v1 supports integer/boolean/label attributes, eq/ne/gte/lte, set/add/transfer, costs, success/failure effects, success_percent, bounded minutes, deterministic seed and rollback. Subtraction is negative add, not a separate DSL opcode. Existing NPC/organization/travel/knowledge paths have specialized contracts, not a universally writable operation library. F7 has two independent external effect primitives: configured opportunity opening and one-shot bounded resource grant. Claim, refusal/waiver, expiry, competition and composition are lifecycle/selection mechanisms, not additional independent primitives. F7's tested atomic pair combines a compatible private ordinary V1 opportunity and grant, under existing constraints; V3 grant may authorize up to seven existing opportunity alternatives within eight definitions. The composer is currently specialized, not an arbitrary recursive DSL. E09 fake-only primary proposal may recommend a valid authorized pair, not arbitrary executable code. Do not claim other examples below are implemented.

## 3. Candidate vocabulary, not a committed API

Reuse master plan §8.4 candidate vocabulary: CHECK, ADD, SUBTRACT, SET, TRANSFER, MOVE, COMPARE, CHANCE, UNLOCK, JOIN, LEAVE, RELATE, LEARN, REVEAL, TRIGGER, SCHEDULE, CREATE, REMOVE. Normalize synonyms and arithmetic rather than proliferate handlers. A language with useful compositional coverage does not imply Turing completeness or unbounded execution.

Candidate extension families (prioritize concrete consumers rather than counts):

| Family | Possible typed operations / semantics | Illustrative purpose |
|---|---|---|
| Resource | bounded add/debit/transfer, authorized supply/availability change | shortage, aid, trade |
| Attribute | bounded set/delta, reversible scoped modifier | equipment or environmental condition |
| Space | authorized travel, access grant/restriction | local closures, newly accessible places |
| Information | scoped notice, reveal existing evidence, discovery eligibility | a report, secret exposure, investigation |
| Organization | permitted membership/authority/policy changes, actor-owned group action | institutional response, changing access |
| Entity | typed creation/removal with reference and identity review | newly introduced location or object |
| Time | deadline, expiry, bounded due phase, optional recurrence | application deadline, recovery |
| Opportunity | open, capacity, claim, waiver, close/expiry | participation without forcing outcomes |
| Condition | checked objective state predicate; conditional trigger | activate a phase only when supported |
| Resolution | reference validated domain action and future URE solver | objective consequences without narrative overrides |

The twelve conceptual world families discussed also include relationships, goals, and conflict/competition. They normally belong to actor-owned decision and rule paths; they are NOT general director write permissions. Do not force emotion, allegiance, cooperation, betrayal, death, combat result, NPC goals, player participation or global endings. Information effects cannot manufacture true facts from rumors or expose private knowledge without a valid audience. A resource operation cannot make unauthorized value or bypass conservation. Never confuse operation taxonomy, event context labels, composition forms, and actual runtime capabilities.

## 4. Proposed architecture

```text
Accepted WorldBible + WorldState + authorized capability references
  -> local bounded eligibility/candidate generation
  -> optional DeepSeek typed composition proposal (existing budget only)
  -> schema, reference, authority, compatibility, time and cost validation
  -> normalized finite ranked candidates (or none)
  -> JEV choice of validated stable ID / local fallback / no intervention
  -> revalidate exact current snapshot + config + policy + restore fence
  -> F2 common action and F3 authoritative transaction/receipt
  -> F6 actor-local response, URE objective result where available and authorized
  -> F7 accepted-evidence story graph, player-visible narration and choices
```

Separate primitive effect, event composition, and presentation. A proposed registry is a versioned allowlist of implemented schemas/handlers with capability IDs, target kinds and scope, parameter bounds, required evidence and authority, read/write sets, compatibility/conflict rules, precondition and settlement contracts, visibility and replay policy, downstream consumer and tests. Registration is not automatic permission to use it in every world; WorldBible opts in to legal capabilities and references. Candidate generation uses explicit finite authorization, deduplication by normalized mechanical identity rather than text/name, deterministic tie-breaking and early pruning. Unsupported mechanism must be rejected/deferred, not simulated by fabricated event text.

A Narrative DSL is a restricted declarative data contract, not arbitrary Python/JS/SQL, dynamic plugins from a model, recursion, expression eval or access to secrets. An illustrative shape (NOT wire schema): version, candidate identity, world/snapshot/config/policy binding, approved source/scope/target refs, bounded typed effects, preconditions, optional bounded phase/deadline graph, knowledge policy, resolution predicate. Each effect references a registered capability and validated parameters. No free-form execution instructions. Keep templates and creative descriptions separate from immutable canonical mechanics. Versioned schemas and migration reviews required before persistence changes. Do not build generic abstractions without demonstrated consumer.

One phase may settle multiple compatible effects atomically (all or nothing). Distinct phases execute only at authorized future boundaries, never silently rollback already accepted prior consequences. Revalidate at each phase; distinguish one-shot deltas from reversible scoped modifiers. Expiry removes only its own modifier, not independent changes. Restrict active instances, candidate count, effect count, phase count, depth and game-time span; numerical caps require later review/test. No unbounded Cartesian product, cascading dispatch, second clock, indefinite retries, or automatic escalation. Missing/pruned evidence is unknown, not a fabricated terminal event; exact receipts control visibility, idempotency, and narrative. Preserve no-action and intentional quiet life.

## 5. Illustrative historical-fiction invasion

Product question from discussion: can elementary world primitives express an external invasion without an INVADE plot opcode? **Yes in principle**, provided the underlying world and authorized group/action/solver capabilities exist. Merely writing an invasion description is not executing an invasion.

Logical composition, not a script or current capability:
- Reference an existing hostile or potentially hostile group and relevant location; if a world explicitly allows new fictional entities, CREATE with typed identity and SET of validated attributes may be considered. Prefer existing entities; do not fabricate imported canon.
- Group decision/accepted action determines whether a conflict begins; a director may introduce an authorized external condition or opportunity, not force an actor's private motive or decide the outcome. MOVE/RELATE/TRIGGER refer to the actor-owned authorized domain paths, not arbitrary writes.
- Upon an actually accepted conflict occurrence, REVEAL an evidence-backed report only to eligible witnesses/recipients; resource and access effects are permitted only under corresponding domain rules and actual settlement.
- Use bounded conditional phases or SCHEDULE only after a real time consumer exists. Open legitimate opportunities for relevant characters (relief, public service, relocation, trade or investigation) with eligibility and expiry.
- F6 determines relevant characters' own goals and reactions; URE, when implemented and authorized, resolves objective numerical consequences; F2/F3 commit facts; F7 discovers military/political/economic/family story threads from accepted evidence.
- Possible outcomes include no conflict, negotiated resolution, prolonged crisis or resolution through actual actions. No forced winner, scripted ending, omniscient characters, or compulsory protagonist participation.

Similar compositions: famine (resource debit + scoped condition + bounded duration), scandal (authorized reveal + investigation opportunity), secret realm (authorized discovery/access + opportunity + deadline), expedition (opportunity + resource grant), commercial cooperation (actor-owned transfer/relationship updates). These are semantic sketches, not callable formulas or proof that all necessary mechanics exist. Fantasy/space/modern variants should share validated mechanisms but retain distinct world parameters. A static combination is not a story unless its effects have real downstream consequences.

## 6. Proposed incremental implementation and review

After current work and the applicable authorized planning checkpoint: audit current code and existing primitive/consumer coverage; preserve current V1/V2/V3 semantics. Start with a narrow additional capability (e.g. one bounded authorized resource debit) only if an actual legal consumer and evidence path exist. Then consider transfer and scoped notices, access changes, modifiers and conditional scheduling; entity/organization changes and multi-phase execution have higher reference/authority/time risk. Do not assume URE is required for all primitives, or that its implementation authorizes director effects. A general registry/composer refactor is justified only by real repeated integration needs. 20–30 primitives or 12 initial primitives were brainstorming targets, not obligations.

Finite acceptance for any future slice:
- exact allowed/disallowed actor, source, scope, target, config, schema/version and snapshot;
- same seed/state replay and stable normalized identity; dedup, invalid refs, no legal candidates, no-op, opt-out/cooldown/caps, stale choice and fallback;
- real F2/F3 accepted state and downstream actions, not merely a generated JSON or text; atomic partial-failure rollback; preserve prior legitimate effects;
- separate public/actor knowledge and director context; fabricated/missing/pruned evidence never becomes accepted success; no forced NPC/player action;
- saved and ephemeral paths, reload/restore, retry/idempotency/409, rollback using disposable SQLite, old saves compatibility and time/dispatch/usage bounds;
- at least two mechanically equivalent cross-genre fixtures using different real resources/labels, plus unsupported world rejection;
- local deterministic and fake model selection only before F10, exact API/Web/Windows PR and post-merge main gates under AGENTS. Long-run/gameplay quality is not proven by unit tests; use later F9/F10 gates as appropriate.

## 7. Handoff for this deferred document

Only this proposal document is added on an isolated docs branch. No production code, migrations, tests, runtime settings, user saves, provider requests, current phase/task or authoritative plan changes. No implementation tests run for the proposal itself; any CI triggered by the Draft is repository automation, not evidence that these proposed features exist. Keep Draft and unadopted until a later explicit planning decision reconciles it with then-current main. Current PROJECT_STATUS remains the active developer's authoritative handoff; this document must not overwrite it.
