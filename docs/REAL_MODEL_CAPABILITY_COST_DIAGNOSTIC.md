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
- Maximum **2,048 output tokens per DeepSeek request**.
- Only the exact two model IDs and two exact provider endpoints above.
- Temporary SQLite database; no formal or user saves.
- No source novels, private materials, real player saves, prompts, completions, headers or API keys in logs or report artifacts.
- Sanitized JSON report retained for 7 days.

The test preflight uses conservative DeepSeek peak prices: input $0.30/M, output $1.20/M, cache read $0.003/M. JEV 1.14.0 is budgeted at $0.042/M input and $0 output/cache. These are pricing estimates, not an invoice. Exact charges must be reconciled in Command Code Studio → Usage.

Official references:
- Provider API and endpoint formats: https://commandcode.ai/docs/provider
- Current model catalog and rates: https://commandcode.ai/models
- JEV model and typed decision endpoint: https://commandcode.ai/models/jev

## How to enable the run

1. Revoke the API key previously pasted into chat; do not reuse it.
2. Add a newly generated temporary key as repository Actions Secret named \`EDEN_TEST_API_KEY\`.
3. The first branch push deliberately stops at the secret preflight if the secret is absent. After adding the secret, rerun the failed GitHub Actions job; no code change is needed.

The workflow is restricted to this experiment branch and does not run on normal project branches or main. Do not merge this diagnostic branch into the product line. After the diagnostic, revoke the temporary key and delete the repository secret.
