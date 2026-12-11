# URC — Universal Rule Configuration / 通用规则配置层

## Approved direction (2026-12-11)

Reuse the existing engines and accepted F2/F3 authority rather than build another simulator. DeepSeek interprets open-ended world facts, intent and creative needs; JEV selects from bounded backend-owned candidates; local typed compilation, review, preflight and existing consumers determine actual effects. Clear deterministic actions bypass both providers. No per-NPC model calls by default, no automatic paid testing, no model-authored state writes.

## Four work packages

| Package | Scope | Exit evidence |
|---|---|---|
| URC-01 | Contract inventory, registry projection, version identity, finite parameter presets and exact target binding | Real WCS compile/review/consumer tests; unknown/ambiguous/duplicate/conflicting selections refused |
| URC-02 | Reuse F4 JevDecisionPort, select relevant capability families and finite options in bounded batches, explicit abstention, typed response admission, WCS compiler integration and per-attempt budget accounting | Mock batch and failure paths, no authority grants or invented parameters, preserve intent/identity and required native validation |
| URC-03 | F4 route existing F2/F3 ordinary/institutional actions, URE/NPL recipe bindings and DeepSeek semantic plans through current-state revalidation | Accepted receipts and correct blocked states, zero-call deterministic path, independent consent and protected conditions preserved |
| URC-04 | Configuration coverage diagnostics, safe cache/version invalidation, UI2 review projection and integrated acceptance | Measured accuracy/cost/latency and cross-genre actual consumers, unified full regression only after completion |

The work packages are a development direction, not a declaration of implementation or full coverage. Proposed relative work estimate U05=100: 55/30/45/20, total 150, subject to actual adapter gaps.

## URC-01 implemented slice

`apps/api/app/services/urc_catalogue.py` exposes 60 inventory entries (35 native/compact contract records and 25 existing NPL registry operations). Inventory is descriptive; native-only and registered operations do not become executable just because catalogued. Each model-backed entry fingerprints the actual schema, and NPL rows retain the source registry authority and version. Eleven finite parameter presets currently cover market cadence, credit delay, governance mode/autonomy/cadence/ballot visibility, formation autonomy/cadence, merit visibility/nomination and rights transfer policy. They require a uniquely identified existing draft object and prerequisite policy; they never create identities, accounts, holdings or consent. Explicit values must match. Unknown or conflicting choices fail closed.

`WorldDesign.template_selections` is optional and bounded. Compilation expands the selected values into the existing typed design, revalidates and invokes existing native validators. WCS persists authored fields without materializing omitted defaults, so choices survive stage persistence and audit revision. Stage prompts expose the finite template catalogue, review evidence preserves selected IDs. The local candidate builder offers only unset fields on uniquely identified draft targets. A selected template does not itself confer runtime authority.

Verified candidate SHA `1b162d75982f76b1ebe48279baf38d8872e9c7b1`, [offline run 48715137115](https://github.com/dghhjii/Project-Eden/actions/runs/48715137115), job 149747687894, 45 passed/0 failed/1 warning in 8.41s. Actual synthetic WCS seven stages, review/edit/confirm, persistent session, and native AME period settlement with selected 60-minute cadence rather than 15 minutes; accounts and entities remain explicit. First run 48715013473 44 pass/1 fail identified authored-field omission lost during stage serialization; fixed persistence, not test weakening.

## Remaining boundaries

The 60 inventory rows are not 60 independently compiled templates. Eleven dimensions are only an initial configuration surface; broad mechanism selection, missing-parameter handling, advanced native configurations, NPL3 time/other special mechanisms and runtime routing require further adaptation. No new JEV provider call or model accuracy evidence yet. URC-02 is next, reusing existing port limits, budget and validation; never execute a choice solely because its confidence is high. No full regression, paid test, real save access or main merge in URC-01 slice. The previous WCS R1-R4 exact offline run 48709859406 passed 36 tests and frontend typecheck; real WCS/150-round acceptance remains unverified.


## URC-02 verified core and URC-03 current implementation (2026-12-11)

URC-02 exact candidate `2e7a4c2322795d23c5a1e4668153892394064793`: [57 offline tests passed](https://github.com/dghhjii/Project-Eden/actions/runs/48724347036), including WCS budget, retained selections and audit supersession. This is synthetic-provider evidence, not real JEV accuracy or a complete configuration catalogue.

URC-03 reuses F4 decision routing, F8 eligibility probes and F3 acceptance. The restricted semantic pool is filtered before capacity evaluation. It admits bounded actor-only ordinary actions and already-authored Work-v1 progress/production without separate gates, excluding special subclasses, protected writes, targets, promotions and opportunities. A selected work rule must match the recalculated eligible pool, original intent and isolated delta before the coordinator passes its canonical label to the existing explicit-label F3 gate. No raw model delta can bypass that gate. Exact affirmative aliases can bypass the JEV call. The native alias binder also searches at most three explicitly named, uniquely visible institution/rights targets through existing focused UI2 pages, with complete exact alias/terms matching; no implied parties, amounts, votes, signatures or authority. Native rights/governance execution still belongs to its existing consumer, not JEV. This is not general semantic institutional selection or arbitrary NPL binding.

Candidate `8fc050be0e6641f34b59db226fd83cc16c2e4c1d` requires targeted verification. Previous URC03 runs 48724850010 and 48725148277 each had 64 passes and one failure: the first demonstrated the explicit work-label gate, the second exposed a local import shadowing error; fixes are in the current candidate. Do not claim complete URC03 acceptance, broad NPL recipe coverage or paid-model results. No main merge or full regression.
