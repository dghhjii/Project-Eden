# URE 2.0 — U11 AI recipe proposal interface

**Status:** IN PROGRESS — not locally accepted  
**Starting accepted producer:** U10 candidate `52018a9b100d494e85e72d8d2555a30b26743722`  
**Branch:** `feature/ure2-u11-ai-recipe-interface-20261205`  
**Formal contract:** [URE_2_ARCHITECTURE.md](URE_2_ARCHITECTURE.md) §6 U11 and §7 U11 row.

## Objective

Extend the existing F4/JEV structured port so a model can propose a genuinely new, bounded composition graph over capabilities already registered and approved by the backend. This is a proposal interface, not a model execution or authority interface.

## Existing implementation

The accepted U10 tree already contains the initial U11 modules and unit tests:

- `ure_recipe_admission.py`: versioned graph admission and operation allowlist.
- `ure_recipe_bridge.py`: strict extraction of the reserved JEV answer key.
- `ure_recipe_consumer.py`: Fake-JEV-shaped port consumer, bounded telemetry and no-provider outcome.
- `ure_recipe_dependencies.py`: schema/formula/world/permission dependency digests and cache invalidation.
- Corresponding admission, bridge, dependency and consumer tests.

These components are reusable foundations only. They are not yet wired to the actual player and NPC consumers, and the current operation allowlist is not a substitute for binding concrete rule IDs to the live RulePackage.

## Implementation requirements

1. **Capability binding.** Build a bounded catalog from current backend-reviewed RulePackage definitions and the actual WorldState. A proposal node must reference a registered capability/rule ID. Derive operation family, write set, permitted parameters, target and limits from backend definitions; never trust model-supplied IDs, write keys or authority.
2. **Strict graph admission.** Keep a versioned exact-key schema; reject unknown keys, unknown capability IDs, family mismatch, invalid node/edge references, cycles, duplicate identities, write conflicts, unsupported time modes, oversized graphs and budgets. Do not allow arbitrary code, formulas, recursive expansion or model-authored outcomes.
3. **Allowed proposal families.** Model proposals may use only registered U07 production, U08 allocation and U09 evolution capabilities. U05 contest and U06 progress remain excluded from model proposals and stay behind their existing trusted paths.
4. **F4/JEV integration.** Use the existing JEV port and task router. Local exact actions/recipes run first. Request a recipe only for an eligible explicit planning task, under existing budget/usage accounting, and batch questions where possible to avoid an unnecessary extra provider call. No live provider.
5. **Player consumer.** Return an admitted proposal through an actual player API flow, covering both ephemeral and saved sessions. The player must explicitly accept a proposal before it can become actionable. Revalidate current world, permissions, budgets and all referenced capabilities on acceptance.
6. **NPC consumer.** NPC-originated recipe plans must pass the existing F6 goal/plan acceptance rules. A model proposal alone never changes NPC plans or world state. Any resulting world effect continues through the existing F2/F3 authority path.
7. **Dependency-aware cache.** Cache normalized graph structure only. Bind schema, formula, world/snapshot and permission digests; invalidate on any incompatible change; re-admit and rebind on every invocation. Cache hits never grant eligibility or authorization.
8. **Telemetry and fallback.** Record bounded admitted/refused/no-provider/cache outcomes and integrate actual JEV usage with existing F4 budget and usage ledgers. If JEV is unavailable, continue local exact behavior; do not fabricate a proposal.
9. **No side effects from proposal.** Proposal generation and refusal are read-only. No costs, time, events, inventory, progress, evolution, plan or save writes occur until a separately accepted action reaches F2/F3 or F6 as appropriate.

## Required acceptance matrix

| Area | Required evidence |
|---|---|
| Novel valid graph | Fake JEV proposes a new legal graph using registered capability IDs; backend binds it to current rules and returns the normalized graph |
| Forged / unknown | Unknown capability, forged rule ID, operation-family mismatch, arbitrary write key, extra keys and model-authored authority are refused |
| Ambiguous / stale | Duplicate IDs, missing references, cycles, write conflicts, stale world/formula/schema/permission digest and changed snapshot are refused |
| Cache | Structure-only bounded cache; dependency change invalidates; every hit still revalidates the live proposal |
| Player | Actual ephemeral and saved API consumer; proposal is visible as a proposal, explicit acceptance required, no proposal-generation side effects |
| NPC | Actual NPC/F6 consumer; invalid or unaccepted proposal cannot create or update an NPC plan; F6 acceptance is required |
| Budget / telemetry | Local exact path avoids JEV; budget denial and unavailable JEV fall back safely; usage and bounded telemetry reflect actual calls |
| Authority | No model-issued world writes or outcomes; accepted effects remain under F2/F3; proposal failure leaves WorldState and SQLite unchanged |
| Compatibility | Existing U10 saved/ephemeral composition behavior, U05/U06 trusted paths and old saves remain unchanged |

## Delivery discipline

- Preserve every U10 and earlier commit. No force-push, overwrite, manual CI dispatch or waiting for GitHub Actions.
- Use Fake JEV and temporary databases only; no real provider credentials, real saves or real novels.
- The sole ChatGPT development chat writes all project files and GitHub commits. Codex only dispatches/checks/forwards. OpenCode only performs the final Windows-local acceptance after the whole U11 feature is frozen.
- Do not declare U11 complete until the actual player and NPC consumers, both API scopes, negative authority tests and the full local acceptance matrix pass.
