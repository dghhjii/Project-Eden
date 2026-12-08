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

The harness enforces all of the following:

- Maximum **8 provider requests**.
- Maximum **US$0.10 conservative preflight estimate** for the entire run.
- World Compiler preserves the production request shape and leaves max_tokens unset; the cost guard reserves the provider's 64K thinking-mode default. Other explicit DeepSeek requests are capped at **8,192 output tokens**.
- Only the exact two model IDs and two exact provider endpoints above.
- Temporary SQLite database; no formal or user saves.
- No source novels, private materials, real player saves, prompts, completions, headers or API keys in logs or report artifacts.
- Diagnostic HTTP timeout is **180 seconds**. The production primary client remains at **60 seconds**; this difference is important to the result below.
- Sanitized JSON report retained for 7 days.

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

### Production blocker

The test harness used a 180-second HTTP timeout to isolate model capability. The existing production primary client still has a 60-second timeout. The successful world-compilation calls took approximately **159–171 seconds**, so the current production timeout can still trigger local fallback before the model finishes.

Therefore, the conclusion is:

- Real DeepSeek + JEV capability: **proven for the tested paths**.
- Current production integration settings: **not yet fully ready**, because the primary timeout is too short for world compilation.
- Large-scale NPC, multi-genre and 100-turn cost/performance: **not yet measured**.
- This is a diagnostic result, **not formal F10 acceptance**.

## How to run again

1. Keep the API key only as the repository Actions Secret **EDEN_TEST_API_KEY**; never put it in source files or chat.
2. Open the [manual diagnostic workflow](https://github.com/dghhjii/Project-Eden/actions/workflows/real-model-capability-cost.yml) on branch **experiment/real-model-capability-cost-20261208**.
3. Choose **full** for the complete DeepSeek + JEV matrix, or **jev-only** for a lower-cost JEV check.

The workflow is manual-only and restricted to this experiment branch. It does not run on normal project branches or main. Do not merge this diagnostic branch into the product line. After the final diagnostic, revoke the temporary key and delete the repository secret.
