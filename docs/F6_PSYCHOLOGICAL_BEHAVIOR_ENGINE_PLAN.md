# F6-PBE — current executable scope and finite acceptance

Current base `bebfd146cbcb3928dc31c1364ee2d42f44bfa98d`, [F5 exit #179](https://github.com/dghhjii/Project-Eden/pull/179#issuecomment-7313643611). [Original full design #173](https://github.com/dghhjii/Project-Eden/pull/173/files) at `33195ee3541e1736bcbe84367cb9f4fe53768742` is retained historical design, not merged verbatim. User now explicitly requests F6; original formula/cap details engineering proposals.

## Audit and reconciliation

- F5-E-next navigation obsolete; F5 reviewed immutable WorldBible now has durable literal spans, explicit initial relationships manual; no source extraction, model prose or quote implies psychological truth.
- Existing CharacterProfile personality/motivation, goals, schedules; WorldState v13 goals/plans/memories/directional relationships/travel and accepted events. Reuse those, no duplicate belief truth or stamina/resource ledger. No NPC-wide generic RulePackage execution assumed; current plan start handler supports existing primitives only.
- TurnCoordinator -> accepted primary -> EventDispatcher -> RuntimeScheduler -> social proposal -> StateTransitionService -> ActionExecutor -> final narrative -> one save transaction. Current social admission one batch/one model attempt, 4 NPC actions/2 faction/2 interactions, one actor per turn, major >=4/cooldown 3 or daily boundary. Current time <=720 minutes, travel arrival owned by existing engine; nontravel completion requires evidence, no invented completion or new clocks. F4 budget/usage separate authoritative runtime. JEV-disabled previously returns None; no local plan selection in actual social consumer.
- First slice deliberately combines smallest P01/P04/P05 concrete consumer (no isolated math library). Optional authored profile, 15 BFI-style facets and 10 Schwartz-inspired value keys, strict bounded partial ratings; omitted neutral 50 is gameplay default, not source fact. No clinical use or calibrated weights. Compiler strips provider-supplied profile, user can add through existing manual WorldBible revision then confirm. No implicit inference or schema migration; old worlds remain opted out.
- Local policy v1: existing supporting NPC with profile, due dispatch only when JEV disabled; known exact accepted plan/step evidence, own active goal, pending targetless travel/investigate/prepare/protect step, current presence, dependencies, known source and no future evidence, max 50 plans. Score = 100 × goal priority + action-mapped facet + value (0–100 each); stable tie order by plan creation then IDs, one candidate per actor, no new start while any active plan step is in progress, F4 arbitration and existing cap. No success assertion or arbitrary event fallback. Use existing social evaluation watermark as same-turn bookkeeping, not JEV call evidence. Zero additional time or calls. Enabled JEV and legacy worlds unchanged. No autonomous completion of nontravel steps, no new planning or emotion system; local-first enabled-JEV integration is a later slice.

## Remaining sequence / gates

| Task | Concrete obligation |
|---|---|
| First P01/P04/P05 slice | Accepted #180: authored profile and offline existing plan start with actual saved/ephemeral API and reload. |
| P02 | Candidate: shared eligible retained/actor-known event view, owner-specific subjective recollection linked to retained source, actual local/JEV/director consumers. No separate belief ledger or semantic correction; uncertainty stays explicit; later typed appraisal may consume this view. |
| P03 | One supported typed appraisal/need/affect feedback with replay/retention/time guarantees; only add persisted nonderived fields if justified and compatible. |
| P04/P05 remaining | Supported candidates, bounded scoring and goal choice including explicit wait, core relevance, local-first shared arbitration with enabled providers. No unsupported generic NPC rule adapter until audited. |
| P06 | Finite planning from supported primitives, existing goal/plan representation, dependency and no-path cases. |
| P07 | Existing travel/due completion and evidence-backed interruption; nontravel duration/settlement only if concrete supported consumer warrants it. No lifted action cap without explicit audit. |
| P08/P09 | Fake JEV/DeepSeek bounded semantic enhancement via current ports/ledger; no separate agent calls, no hidden retry, no arbitrary state writes. |
| P10 | Finite master-plan six-gate exit: motivated evidence-backed action; no unlearned info; no absent actors; no repeated stale trigger; bounded group behavior; no per-NPC calls. Actual saved/ephemeral several-turn feedback, restore, profile absent, contrast, caps, fake budget, atomic rollback and narrative. Verify exact PR/main CI. |

F6 not complete at first slice. Full historical ideas (derived domains, relative value weighting, goals/hysteresis, appraisal dimensions, interruption and duration) remain design inputs, not implemented facts; do not expand into unsupported features just to fill a table. F9 cross-genre long-run and F10 live provider acceptance unchanged. F6 -> F7 [#176](https://github.com/dghhjii/Project-Eden/pull/176) -> F8 [#170](https://github.com/dghhjii/Project-Eden/pull/170); the latter two are stale unmerged designs, not approvals/implementations. No historical approval attribution from #170.


P02 uses current known_by lists, source identity and accepted clock, filters malformed/future/duplicate evidence even before model prompt. Subjective memory is a linked recollection, not a verified proposition; no automated false-belief correction, no private recollection added to the shared JEV payload. Existing acceptance continues to validate proposals independently.
