# Project Eden — Real Model Capability and Cost Diagnostic

Status: isolated diagnostic branch; **not formal F10 acceptance**.

## Purpose

Verify that the existing Project Eden model consumers can use the two approved real models to perform their intended work, then measure token usage and estimated cost. This is a one-off user-authorized diagnostic before the formal F10 phase; it does not change the official F11 → UI 2.0 → F10 sequence.

Baseline application code: F9 accepted commit \`7f2d9e16974e300a97e53104d1b55ebca21b8b07\`.

## Model allowlist

| Responsibility | Exact API model | Endpoint |
|---|---|---|
| World compilation and narrative reasoning | \`deepseek/deepseek-v4.1-flash\` | \`POST /provider/v1/chat/completions\` |
| Typed decisions, action routing, NPC/faction simulation | \`typesafe/jev-1.14.0\` | \`POST /provider/v1/systemone\` |

No other model IDs or provider endpoints are permitted by the test harness. The Command Code key is shared by both clients; JEV reuses \`LLM_API_KEY\` only because the base URL is the exact official Command Code Provider root.

## What “function use” means in this architecture

Project Eden does not give the model unrestricted authority to execute arbitrary Python functions or tools. The intended contract is:

1. DeepSeek returns a structured world/story proposal.
2. JEV returns typed choices/probabilities for bounded decision questions.
3. Existing game modules translate those outputs into candidate actions.
4. StateEngine, F2/F3 validation, permissions, evidence and transaction boundaries decide what is actually accepted.
5. Only accepted results change the game state.

The diagnostic therefore tests real consumer paths and accepted state effects, not just generic chat responses or unsupported arbitrary tool calling.

## Diagnostic matrix

1. DeepSeek provider connectivity and usage envelope.
2. JEV SystemOne connectivity and typed answer envelope.
3. World Compiler: actual world generation, schema validation, protagonist/NPC/faction/location presence.
4. StoryDirector through \`POST /api/game/turn\`: real narrative response, usage, and StateTransitionService acceptance.
5. JEV player-action routing: a clear rule action should be selected as a local rule, then settled by the existing deterministic rule engine.
6. JEV NPC/faction social batch: typed decisions must be consumed, recorded and included in the usage ledger.

A failure is reported as a failure; a local fallback is not counted as a successful real-model call.

## Cost and safety limits

The initial six-check diagnostic used a maximum of 8 provider requests and a US$0.10 preflight ceiling. The subsequent 20-turn diagnostic uses:

- Maximum **80 provider requests**.
- Maximum **US$0.25 conservative estimated run cost**.
- Primary model HTTP timeout defaults to **240 seconds**, configurable through `LLM_TIMEOUT_SECONDS` within 10–600 seconds. Invalid values revert to 240.
- World Compiler preserves the production request shape and leaves `max_tokens` unset; the cost guard reserves the provider's 64K thinking-mode default. Explicit gameplay DeepSeek requests are capped at **8,192 output tokens**.
- Only the exact two model IDs and two exact provider endpoints above.
- Temporary SQLite database; no formal or user saves.
- No source novels, private materials, real player saves, prompts, completions, headers or API keys in logs or report artifacts.
- Sanitized JSON reports retained for 7 days.

Cost estimates use conservative DeepSeek peak prices: input $0.30/M, output $1.20/M, cache read $0.006/M. Off-peak rates are lower: input $0.15/M, output $0.60/M, cache read $0.003/M. JEV 1.14.0 is budgeted at $0.042/M input and $0 output/cache. These are usage-based estimates, not an invoice. Reconcile exact charges in Command Code Studio → Usage.

Official references:
- Provider API and endpoint formats: https://commandcode.ai/docs/provider
- Current model catalog and rates: https://commandcode.ai/models
- JEV model and typed decision endpoint: https://commandcode.ai/models/jev

## Actual results — 2026-12-08

Two complete real-provider runs passed all six diagnostic checks.

| Run | GitHub run ID | Result | Usage-based estimate at conservative peak rates |
|---|---:|---|---:|
| Full DeepSeek + JEV | 47982913740 | **6/6 PASS** | **$0.0199** |
| Full DeepSeek + JEV | 47982943871 | **6/6 PASS** | **$0.0165** |

Evidence from the first complete run:

- World Compiler: **3 characters, 2 factions, 2 locations**, typed schema validation passed.
- World compilation latency: **171.36 seconds**.
- StoryDirector: real narrative output accepted; game state advanced to turn 1. Latency: **21.89 seconds**.
- JEV: player action routed to the local rule engine; energy settled from 50 to 49 and the world clock advanced.
- JEV NPC/faction simulation: **2 typed decisions** consumed and recorded in the runtime usage ledger.
- All six tests passed: provider connectivity, world generation, story/state acceptance, JEV connectivity, player routing, NPC/faction simulation.

The second full run independently reproduced the same six PASS results. World generation returned 3 characters, 1 faction and 2 locations; story/state acceptance and JEV consumers all passed.

### Cost interpretation

Across the first complete run, the report recorded 15,141 input tokens, 14,230 output tokens and 2,816 cached input tokens. The conservative all-peak estimate, corrected to the published peak cache-read rate, is approximately **$0.0199** for world construction, one story turn, JEV routing and NPC/faction simulation.

From the measured gameplay turn:

- DeepSeek StoryDirector: approximately **$0.00473** at peak rates.
- JEV player routing plus NPC/faction batch: approximately **$0.000091**.
- Combined: approximately **$0.00482 per turn** at the tested small-world scale.

A straight-line 100-turn projection is roughly **$0.25–$0.50**, including one initial world construction, depending on peak/off-peak pricing. This is an extrapolation from one gameplay turn, not a measured 100-turn run. More NPCs, factions, longer context and additional model calls can increase the cost.

### Follow-up: 20 real saved turns — 2026-12-08

GitHub run: [48001782978](https://github.com/dghhjii/Project-Eden/actions/runs/48001782978). The workflow conclusion is FAIL because its social-simulation coverage assertion was not met. The 20 gameplay turns themselves all completed and passed their saved-state checks:

- **20/20 turns committed and reloaded** from the same temporary SQLite session.
- **0 fallback turns**, **0 failed provider requests**, no budget block.
- 10 real DeepSeek narrative turns, 5 real JEV semantic routes, 5 deterministic local structured actions.
- Each turn's index, saved world state and current story turn matched after reload; clock and usage counters did not regress; event IDs remained unique.
- World Compiler returned a schema-valid world with **3 characters, 2 factions and 3 locations** in **121.79 seconds**.
- Average DeepSeek narrative latency: **28.50 seconds** (maximum 44.52s); JEV routing average **0.68s**; local structured action average **0.03s**.

Usage-based cost at conservative peak rates:

| Scope | Estimated cost |
|---|---:|
| World construction | **$0.0141933** |
| 20 gameplay turns | **$0.0429289** |
| Combined | **$0.0571222** |

The combined run used 84,003 input tokens, 28,071 output tokens and 1,280 cached input tokens across 16 provider calls (11 DeepSeek, 5 JEV). These are provider-usage estimates, not an invoice.

The 20-turn fixture did not trigger background NPC/faction simulation: no `social_simulation` usage entry or typed NPC decision was recorded. The harness created the session from the fixture's world but did not carry over its seeded initial state/request. This is a test-setup coverage gap; it is not evidence that the provider request failed. The run recorded 29 state warnings but intentionally retained only their count, not the warning text; their causes therefore remain unclassified.

### Follow-up: isolated JEV social consumer — 2026-12-08

GitHub run: [48003909332](https://github.com/dghhjii/Project-Eden/actions/runs/48003909332). **3/3 PASS**:

- JEV SystemOne returned typed decisions.
- JEV confirmed a clear player action; the local rule engine settled energy from 50 to 49 and advanced game time.
- JEV NPC/faction social batch was consumed; **2 typed decisions** were recorded, with both `action_routing` and `social_simulation` present in the usage ledger.

This focused check made 3 JEV calls (2,460 input tokens, 215 output tokens), estimated at **$0.00010332** using the published usage rates.

### Current conclusion

- Real DeepSeek world construction and narrative generation: **verified on the tested paths**.
- Real JEV action routing and local rule settlement: **verified**.
- Real JEV NPC/faction simulation: **verified separately; 2 typed decisions consumed**.
- Primary timeout: **240-second default is now configurable and the 121.79-second world compile completed successfully**.
- 20 consecutive saved turns: **20/20 passed persistence and continuity checks**, though the workflow remains marked FAIL because social simulation was not triggered in that particular session fixture.
- 29 state warnings from the 20-turn run remain unclassified because their text was not retained.
- 100-turn, multi-genre and large-NPC-scale performance/cost remain unmeasured.
- These are isolated diagnostics, **not formal F10 acceptance**.

## How to run again

- [20-turn real-model diagnostic](https://github.com/dghhjii/Project-Eden/actions/workflows/real-model-capability-cost.yml)
- [Focused JEV NPC/faction diagnostic](https://github.com/dghhjii/Project-Eden/actions/workflows/real-model-social-consumer.yml)

Both workflows are restricted to **experiment/real-model-capability-cost-20261208** and do not run on normal project branches or main. Do not merge this diagnostic branch into the product line. Keep the API key only as repository Actions Secret **EDEN_TEST_API_KEY**; after all required diagnostics, revoke the temporary key and delete the repository secret. The key previously pasted into chat should be considered exposed and must not be reused.

## Follow-up — 20 saved turns and real NPC social consumer (2026-12-08)

### 20-turn run

GitHub Actions run [48001782978](https://github.com/dghhjii/Project-Eden/actions/runs/48001782978) completed all **20/20** saved turns with real provider responses and zero fallback turns. Its job exit was nonzero only because the harness also required social-simulation coverage inside this particular turn mix; the fixed fixture did not schedule that background task. This was a coverage assertion, not a failure of the 20 turns.

- DeepSeek: 11 successful calls including world compilation; JEV: 5 successful calls.
- All 20 turns were reloaded from the temporary SQLite session and matched the returned snapshot/story.
- Total measured provider usage estimate: **$0.05712220** (peak published rates), 84,003 input tokens, 28,071 output tokens, 1,280 cached input tokens.
- World compilation: 121.79 seconds; 3 characters, 2 factions, 3 locations.
- No fallback turns and no failed provider requests.
- Narrative state warnings occurred on several DeepSeek turns; the harness counted them but did not classify each warning's semantic cause. They remain a separate quality-review item.
- The 20-turn harness did **not** consume an NPC social batch; that gap was then tested independently below.

### Real JEV NPC/faction social consumer

GitHub Actions run [48004704029](https://github.com/dghhjii/Project-Eden/actions/runs/48004704029) passed its offline preflight and one real-provider social-consumer invocation.

- Exact model: `typesafe/jev-1.14.0`; exact endpoint: `/provider/v1/systemone`.
- Production JEV timeout retained: **45 seconds**.
- One real JEV call returned HTTP 200 in **1.10 seconds**.
- Usage: 1,404 input tokens and 159 output tokens.
- Peak-rate usage estimate: **$0.00005897**.
- JEV evaluated one NPC intent and one faction strategy; both decisions were accepted by `StateTransitionService`, and the social-simulation usage entry was projected into the accepted state.
- NPC `worker` selected `continue_routine` at confidence 0.76.
- Faction `guild` selected `diplomacy` at confidence 0.39. This was recorded as a strategic tendency only; it did **not** cross the existing 0.80 faction-action confidence threshold and therefore did not execute diplomacy.
- Separately, the existing local-first planner proposed and the state transition accepted one NPC plan-step action. This is deterministic local execution, not a JEV-issued physical action.
- Zero warnings; temporary fixture only; no user save was accessed.

### Acceptance interpretation

The combined evidence now proves:
1. Real DeepSeek world compilation and narrative generation.
2. Real JEV player-action routing.
3. Real JEV NPC-intent and faction-strategy batch execution, decision recording, and authoritative state acceptance.
4. Local-first NPC plan execution under existing deterministic rules.

It does **not** prove that JEV will routinely select high-confidence autonomous physical NPC/faction actions, nor that every model-generated state proposal is semantically correct. The faction example above explicitly abstained from execution because confidence was below policy threshold. Multi-turn autonomous NPC/faction interaction and broad genre coverage remain untested.

All results remain on the isolated experiment branch. Nothing in this diagnostic has been merged to `main` or accepted as formal F10 completion.
