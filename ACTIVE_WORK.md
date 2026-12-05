# Project Eden — ACTIVE WORK

Updated: 2026-12-05  
Repository: `dghhjii/Project-Eden`

## Current accepted checkpoint

- URE2-U10 is **LOCAL_ACCEPTED** at `52018a9b100d494e85e72d8d2555a30b26743722`.
- Frozen source branch: `feature/ure2-u10-chat-integrated-20261205`.
- User-reported local acceptance: backend full suite 4288 passed / 3 existing conditional skips / 0 failed; U10 90 passed; repair regression module 21 passed; web typecheck, 21 unit tests, 4 review-page tests, 1 product-flow and build passed; Windows CheckOnly, isolated startup, save/restore, idempotency and port-shutdown checks passed.
- Exact local report: `C:\Users\欲望钟摆\Documents\Codex\2026-12-05\new-chat\work\eden-u10-acceptance-52018a9.md`.
- Keep the U10 candidate and all ancestors unchanged. LOCAL_ACCEPTED does not imply merged to main.

## Current feature: URE2-U11 AI recipe proposal interface

- New feature branch: `feature/ure2-u11-ai-recipe-interface-20261205`.
- Starting point: U10 accepted candidate SHA above, with current main documentation/workflow synchronized by an ancestry-preserving merge commit.
- Status: implementation in progress; not locally accepted.
- Formal contract: `docs/URE_2_ARCHITECTURE.md` §6 U11 and §7 U11 row.
- Execution plan: `docs/URE_2_U11_EXECUTION.md`.

### Existing partial implementation to preserve

- `apps/api/app/services/ure_recipe_admission.py`
- `apps/api/app/services/ure_recipe_bridge.py`
- `apps/api/app/services/ure_recipe_consumer.py`
- `apps/api/app/services/ure_recipe_dependencies.py`
- `apps/api/tests/test_ure_recipe_admission.py`
- `apps/api/tests/test_ure_recipe_bridge.py`
- `apps/api/tests/test_ure_recipe_dependencies.py`
- `apps/api/tests/test_ure2_recipe_consumer.py`

These files are scaffolding, not proof of U11 completion: actual player/NPC consumers and live capability binding still require implementation and real Fake-JEV consumer tests.

### U11 invariants

- JEV proposes only a bounded, versioned graph over currently registered and backend-approved capabilities.
- Backend rebinds every capability/rule ID and parameter against the current RulePackage and WorldState. Unknown, forged, ambiguous, stale or incompatible proposals are refused.
- Model proposals cannot create capabilities, outcomes, permissions, state writes or authorizations.
- Only U07 production, U08 allocation and U09 evolution are eligible for model proposals. U05 contest and U06 progress remain excluded from model-issued proposals; they remain accessible only through their existing trusted paths.
- Local exact action/recipe first; optional JEV proposal is budgeted and batched through the existing F4 port. No live provider.
- Cache stores normalized structure only; schema/formula/world/permission dependencies are rechecked on every invocation. No cached outcome or permanent authority.
- Player acceptance / NPC F6 acceptance is required before any proposed plan becomes actionable. World effects remain exclusively through F2/F3.
- Both saved and ephemeral API paths must be exercised with Fake JEV. No real player saves or provider credentials.

## Roles and write permissions

- Current ChatGPT ordinary chat: sole developer and sole project writer, including source, tests, docs, assets and GitHub commits.
- Codex: read-only dispatch, checks and evidence forwarding only; no project writes or Git operations that mutate refs.
- OpenCode: read-only Windows-local acceptance only; no development, repair, commits, branch changes, pushes or merges.
- No Work / Workbench, no parallel development chats, no force-push, no overwriting prior work, no manual or awaited GitHub CI.

## Next actions

1. Finish U11 capability catalog and backend binding using the real reviewed RulePackage definitions.
2. Wire the existing U11 consumer through actual player and NPC/F6 flows without bypassing F2/F3.
3. Integrate bounded telemetry and dependency-aware cache with the existing F4 budget/usage path.
4. Add actual saved/ephemeral API tests and Fake-JEV positive/negative consumer tests.
5. Freeze a complete U11 candidate SHA and hand it to OpenCode for full Windows-local acceptance.
