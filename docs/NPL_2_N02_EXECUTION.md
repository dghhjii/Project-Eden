# NPL2-N02 — Reviewed resources and ordinary item lifecycle

**2026-12-05** — code/test freeze under `feature/npl2-n02-chat-integrated-20261205`.
Base: N01 LOCAL_ACCEPTED `7605228082779583c63f7b5a1c8d19bf8305283f`.
Code/test checkpoint: `86fbeae495501ee98ed67c8179f0638435e78c5e`.
Full handoff commit: see branch exact HEAD (documentation successor to code checkpoint).
**Status: FROZEN_LOCAL_ACCEPTANCE_CANDIDATE; NOT LOCAL_ACCEPTED. Tests not run by development chat.**

## Actual implementation / boundaries

- Historical NPL1 V1–V5 grant/debit and V2/V3/V5 pair code remains authoritative.
  Reused `npl_resource_capabilities.py` selectively from the old N02 candidate,
  with a standalone dispatch adapter to N01's reviewed registry.
- N02 resource transfer: only one authored, deterministic, positive player-owned
  RulePackage `transfer` effect from the unique protagonist to a distinct
  reviewed target. Both sides share the same reviewed integer unit. F2 and F3
  independently check owner, rule version, target, prior values, bounds, equal
  debit/credit, conservation, normalized write set and action duration.
  Protected counters, arbitrary model amounts, missing consent, simultaneous
  nontrivial effects and unsupported transfer rules do **not** become new N02
  capabilities. Existing unrelated legacy rule semantics stay with their owner.
- Item lifecycle: exact pre-reviewed WorldBible `item` definition and
  `eden_npl_item_lifecycle` component; at most eight definitions, no per-item
  asset schema, mandatory source provenance and one existing known-by-player
  causal event for each transition. Finite introduce -> state_change -> depart,
  distinct causal receipts, never delete identity, never respawn.
  F2 detached candidate; F3 independently recomputes, appends authoritative
  event and validates extension states plus monotonic persistent record.
  Saved API owns its existing whole-turn SQLite append; no new writer, ledger
  or migration. Event retention may prune an old receipt while the durable
  entity state remains authoritative.
- New action precondition consumer refuses lifecycle items until actually
  introduced and after departure; `visible_items` is a bounded state-derived
  read projection. Existing item name/definition alone never grants action
  eligibility. The usual local director turn can select an eligible item stage
  only after pre-existing accepted causal evidence and within the existing F7
  intervention slot. Explicit no-intervention and injected port choices remain
  authoritative. No model-supplied lifecycle capability.
- Authored world review validates lifecycle definitions and unique sources.
  Model world compilation strips unsolicited lifecycle configurations.
- N01 historical event identities, schema v17, rule/actor authority, F2/F3,
  WorldState, saved/ephemeral wire and U12 numerical core stay unchanged.

Not implemented or claimed: arbitrary creation of new WorldBible definitions,
runtime new legacy characters/factions/locations, forced NPC motive changes,
major canon or population alteration, item inventory transfer, player-visible
item selection UI, automatic multi-item planning, other N03+ capability
families, real provider, real player saves. These require reviewed interfaces,
F5/URE/F6 consumers and separate tests; the three registered entity operations
are intentionally restricted to reviewed ordinary item lifecycle version 1.

## Changed paths

`apps/api/app/domain/actions.py`;
`apps/api/app/services/{action_executor,action_preconditions,npl_capability_registry,npl_entity_capabilities,npl_resource_capabilities,state_transition,turn_coordinator,world_compiler,world_review}.py`;
`apps/api/tests/{test_npl2_capability_registry,test_npl2_entity_lifecycle,test_npl2_n02_consumers,test_npl2_resource_capabilities}.py`.

## Windows OpenCode local selective acceptance (no GitHub Actions)

1. **Read-only**: verify remote head equals delivered final commit; `git fetch`
   named branch and create a clean, separate detached worktree at exact SHA.
   Do not touch original checkout or U12/N01 acceptance trees. Fake/mock
   clients and disposable SQLite only; no actual provider or player files.
2. From `apps/api`, run the **N02 focused matrix**:
   ```powershell
   python -m pytest -q tests/test_npl2_entity_lifecycle.py tests/test_npl2_resource_capabilities.py tests/test_npl2_n02_consumers.py tests/test_npl2_capability_registry.py
   ```
   Then **affected historical consumer / authority regression**:
   ```powershell
   python -m pytest -q tests/test_external_resource_grant.py tests/test_external_pair.py tests/test_npl_resource_debit.py tests/test_npl_narrative_program.py tests/test_director_opportunities.py tests/test_structured_actions.py
   ```
   Run `python -m pytest -q tests/test_ure2_schema_migration.py` only if the
   initial two batches reveal migration or retention interaction. Do not
   automatically run >4,000 unrelated backend tests for this feature.
3. Inspect actual Saved/Ephemeral authoritative outcomes: item introduction,
   changed state, departure and the consumer eligibility reversal; legal
   transfer conservation and refusal; negative permission/digest/causal/owner
   cases; replay, backup/reload, rollback after injected SQLite append failure.
   All specified N02 tests must pass. Report explicit evidence and any
   unexercised consumer/condition path.
4. Since no frontend files changed, execute targeted API/product smoke in
   `apps/web`: `npm run typecheck` and `npm run test:product-flow`
   (only if UI/API compatibility in the environment permits). Avoid unrelated
   Review Page/URE2 flow unless an actual failure indicates cross-module risk.
5. From the detached root, check the existing Windows isolation script:
   ```powershell
   pwsh -NoProfile -File .\scripts\Test-Ure2LocalWindows.ps1 -ExpectedSha (git rev-parse HEAD)
   git status --porcelain
   git rev-parse HEAD
   ```
   Distinguish script setup errors from functional errors. Set `PYTHON` to
   the actual isolated Python venv when needed. No real provider.
6. Report exact SHA, logs, commands, pass/fail/skips, exit codes, duration,
   Saved API rollback and original worktree unchanged. Disposition PASS /
   NOT PASS / INCOMPLETE. If failed, do not fix in OpenCode: report failures
   to the same ChatGPT development chat for new code SHA.

**Deliberately unverified in this selective pass:** full backend pytest,
all Web browser suites, independent U12 100-turn performance, real providers,
real-world saves, arbitrary new entity kinds. Stage joint integration or a
concrete systemic regression may require a broader rerun by explicit scope.
No GitHub Actions required.
