# Project Eden 当前进度与聊天交接状态

> 本文件是动态状态快照。每次项目工作结束时必须更新。
> 产品和架构目标以 PROJECT_MASTER_PLAN.md 为准。

## 当前快照

- 日期：2026-11-30
- 仓库：dghhjii/Project-Eden
- main 当前基线（PR #44 合并后）：`c665d37b2537aef61df8a55de3d82b407d7ff4ab`
- F0 文档分支：`docs/restore-project-history-and-foundation-roadmap`
- F0 文档 PR：[#42](https://github.com/dghhjii/Project-Eden/pull/42)，已合并；merge commit：`459adde432204e2dc5f657356c1b219e881ef2fe`
- F1.2 实现分支：`feature/f1-generic-domain-kernel`
- F1.2 实现 PR：[#43](https://github.com/dghhjii/Project-Eden/pull/43)，已合并；merge commit：`ff10841da382d9955836f5be16c4f0064f57e568`
- F1.2 基线提交：`05e2fa2d4e5b3e6de2b28fd04b174c18cbdbcf63`
- F1.3 开发分支：`feature/f1-3-relationships-resources`
- F1.3 PR：[#44](https://github.com/dghhjii/Project-Eden/pull/44)，已合并至 `main`；merge commit：`c665d37b2537aef61df8a55de3d82b407d7ff4ab`
- F1.3 PR head：`46989b5226941d10726cb6efbf8d0bf74c17f18b`；main merge commit：`c665d37b2537aef61df8a55de3d82b407d7ff4ab`
- 当前阶段：**F2 — 通用行动 / 规则内核**
- 当前子阶段：**F2.2 — 旧行动提议兼容适配器（代码与 CI 已通过，等待 PR 审阅 / 合并）**
- 当前开发分支：`feature/f2-2-legacy-action-adapters`，从 F2.1 分支 `feature/f2-1-action-contracts` 堆叠派生。
- F2.1 PR：[#46](https://github.com/dghhjii/Project-Eden/pull/46)，Draft / Open，base `main`，未合并。
- F2.2 PR：[#47](https://github.com/dghhjii/Project-Eden/pull/47)，Draft / Open，base `feature/f2-1-action-contracts`，未合并。
- PR #46 必须先合并；随后将 PR #47 的 base retarget 为 `main`。未经用户审阅不得合并。
- F0 状态：已完成；六项核心架构决策已由用户确认并记录在 PROJECT_MASTER_PLAN.md §0.5

## 最近完成的工作

用户已接受六项基础架构决策：模块化单体；事件暂留 WorldState 快照；session_turns 为权威回合记录、history_json 为派生缓存；usage / budget 逐步迁出 WorldState；单行动原子结算与整回合原子持久化；StateEngine 渐进拆分并保留兼容 Facade。

### F1.1 — 通用实体基础模型

1. 新增 app/domain/entities.py：EntityRef、AttributeDefinition、EntityProvenance、ComponentInstance、EntityDefinition、EntityState、EntityCatalog。
2. 新增 app/compat/legacy_entities.py：将既有人物、势力、地点适配为通用实体目录和状态视图。
3. RuleEngine mechanics-state builder 已通过通用实体投影构造现有人物 / 势力规则状态。
4. 组件 JSON 数据有深度、节点数、数组长度和字符串长度上限。

### F1.2 — 扩展实体持久化与运行时元数据边界

1. WorldBible.entities 保存 character / faction / location 以外的静态扩展实体；三个既有类别仍由原字段作为唯一事实来源。
2. WorldState.entity_states 保存扩展实体的动态属性、组件和位置引用；既有角色 / 势力状态继续留在原有字段，不双写。
3. WorldState 升级到 v12；读取旧 v11 及更早存档时执行幂等迁移，保留原有游戏状态、usage 和 budget 数据。
4. 迁移写入沿用 game_sessions.world_state_json；静态定义继续保存在 worlds.world_json。SQLite schema 仍为 v3，没有新增表。
5. 对旧 WorldDefinition JSON 做默认值规范化比较，避免新增空的 entities 字段后为同一世界创建重复记录。
6. 新增 SessionRuntimeMetadata、SessionBudgetMetadata、UsageLedgerEntry 领域模型；usage tracking 和 budget 初始化通过新模型处理，再投影到旧 WorldState 字段，独立数据库持久化暂缓。
7. 新增跨题材实体、状态持久化、WorldState v11 迁移、备份 / 恢复及运行时元数据兼容测试。

### F1.3 — 通用关系与资源领域模型（已合并至 main）

已在 PR #44 实现并合并至 main。该阶段保持只读兼容投影，不改写旧存档：

1. 新增 `Relationship` / `RelationshipCatalog`，使用 EntityRef 连接任意实体，显式区分 directed / undirected、relationship_type、strength 与强度范围、label、note、evidence_event_ids 和 last_updated_turn。
2. 关系身份由方向、source ref、关系类型、target ref 构成；无向关系要求规范化端点顺序，避免 A-B / B-A 重复。
3. 新增 `Resource`、`ResourceBalance` / `ResourceCatalog`，分离资源定义、所有者和余额；余额包含 amount、reserved_amount，并派生 available_amount；校验非负、预留量不超过总量、资源引用与所有者引用有效。
4. 新增 `build_legacy_relationship_catalog`：玩家旧关系分数保留为 `legacy_player_relation_score`，不擅自改名为 trust / affinity；NPC 的 familiarity / affinity / trust / respect / tension 分别投影为有向关系；势力关系投影为无向 faction_stance，并保留可用事件证据。
5. 新增 `build_legacy_resource_catalog`：玩家 InventoryItem 投影为由主角持有的 item ResourceBalance；势力 resource_levels 投影为由对应 faction 持有的 ResourceBalance。旧数据未提供的 transferable / reserved 信息不作推断，transferable 保持 unknown，reserved_amount 设为 0。
6. 势力资源余额按旧值原样投影，不在适配器中擅自截断或修改；资源上限仅在旧模型明确提供时约束。资源名称使用确定性 ID，跨势力相同名称映射到同一资源定义。
7. 增加领域校验、旧关系 / 资源只读投影、跨题材资源（奇幻、科幻、现代、校园、生存）测试。
8. 适配器不修改 WorldBible / WorldState；没有新增持久化字段、WorldState schema 版本或 SQLite 表。现有旧字段仍是唯一事实来源。

## 已有基础（main 审计基线）

- Windows 本地启动 / 停止、浏览器访问和简体中文界面。
- FastAPI、React、TypeScript、PixiJS。
- SQLite schema v3、本地世界和存档、自动保存、继续、备份和恢复。
- WorldBible、来源可信度、TXT / Markdown 小说索引和按需检索。
- WorldState v12；兼容读取和迁移旧 v11 及更早快照。
- NPC 时间、日程、离屏活动、记忆、目标、计划、旅行和互动。
- 关系与有限组织状态 / 行动。
- RulePackage v1；玩家规则行动已接入 StateEngine。
- JEV 客户端、保守玩家行动路由和事件驱动社会模拟。
- 模型 Token / cache usage 账本和单存档预算。
- ScenePlan 和最小 PixiJS 舞台。

## F1 当前边界与未完成项

- F1.3 的 Relationship / Resource 模型和旧数据兼容适配器已合并至 main，但仍是只读领域投影；尚未将它们加入 WorldBible / WorldState 的持久化集合，也没有替换现有运行时字段。这是为避免 F1 阶段双写、存档迁移和改变现有游戏行为而有意保留的边界。
- 通用领域模型尚未接入通用 Action 协议；扩展实体也尚未成为可执行通用行动目标。
- 既有人物、势力、地点的动态状态仍保留在旧字段；尚未统一迁移为通用组件。
- Knowledge、Goal、Plan、Task 等领域原语仍需后续阶段继续统一；现有系统继续通过兼容模型运行。
- SessionRuntimeMetadata 已建立领域模型并用于 usage / budget 计算，但当前仍通过兼容投影保存在 WorldState；独立表 / UsageLedger 持久化迁移尚未实施。
- WorldState v11 → v12 迁移已覆盖旧字段保留、幂等读取和备份 / 恢复测试；SQLite schema 未升级。
- StateEngine 只完成渐进式通用状态接入，没有进行大规模拆分。

## GitHub 依赖与分支注意事项

- PR #45：原 F1 状态修正文档 PR，已由 PR #46 完整包含并关闭（superseded）。
- PR #46：F2.1 ActionRequest / ActionProposal 契约，Draft / Open，base 为 main；等待用户审阅，未经授权不得合并。
- PR #47：F2.2 Legacy Action Adapters，Draft / Open，base 为 `feature/f2-1-action-contracts`；等待 PR #46 合并后 retarget 到 main。
- F2.2 开发分支 `feature/f2-2-legacy-action-adapters` 以 F2.1 分支为 base，保持 stacked PR 依赖，不将 F2.2 未审阅代码混入 main。
- PR #42：文档总方案，已合并至 main（merge commit `459adde432204e2dc5f657356c1b219e881ef2fe`）。
- PR #43：F1.1 / F1.2 实现，已重定向至 main 并合并（merge commit `ff10841da382d9955836f5be16c4f0064f57e568`）。
- PR #44：F1.3 实现，已合并至 main（merge commit `c665d37b2537aef61df8a55de3d82b407d7ff4ab`）。
- 仓库还存在旧分支 `feat/f1-generic-domain-kernel`。它与 PR #43 使用的 `feature/f1-generic-domain-kernel` 已分叉（相对比较：前者 ahead 6 / behind 13）；本次 F1.3 没有从该旧分支取代码。
- PR #42、#43、#44 在合并前均未发现待处理的 review 评论；三个 PR 现已合并，相关能力已进入 main。

## CI 验证

### PR #42 / #43 基线

- PR #42 workflow run [46366973223](https://github.com/dghhjii/Project-Eden/actions/runs/46366973223)：三项 CI 检查通过。
- PR #43 workflow run [46367120046](https://github.com/dghhjii/Project-Eden/actions/runs/46367120046)：API 174 passed；Web typecheck / production build 通过；Windows launcher / save persistence 通过。

### F1.3 最终验证（最终 PR head 与 main 合并后）

PR #44 最终 PR head `46989b5226941d10726cb6efbf8d0bf74c17f18b` 对应 workflow run [46374416023](https://github.com/dghhjii/Project-Eden/actions/runs/46374416023)：

- API tests：**196 passed，1 warning**。
- Web typecheck：通过。
- Web production build：通过。
- Windows launcher / save persistence：通过。

首次运行 [46371172483](https://github.com/dghhjii/Project-Eden/actions/runs/46371172483) 曾有 189 passed、2 failed；失败均来自新增关系适配器测试夹具缺少 WorldLocation.description。已修正测试夹具，最终验证提交及 run 46371525911 全部通过。该问题未要求改变生产模型。

以上结果不代表真实 JEV / DeepSeek 服务商已验收。

## 当前阶段

**F2.3-D — RulePackage / NPC plan / NPC interaction / group 专有前置校验：实现与完整 CI 已完成。**

- 实现分支：`feature/f2-3-d-payload-specific-validators`。
- 正式 PR：[#55](https://github.com/dghhjii/Project-Eden/pull/55)，Draft / Open，基于 F2.3-C PR #53；仍未合并。
- 最新验收代码 head：`c63adfe8585b2508328f58bba3dad2ef38a3aae9`。
- 完整 CI：[46409746587](https://github.com/dghhjii/Project-Eden/actions/runs/46409746587) — API **299 passed, 1 warning**；Web typecheck / production build 通过；Windows launcher / SQLite autosave / backup / restore / restart recovery / shutdown 通过。
- 临时验收 PR #56、#57、#58 均已关闭且未合并；没有合并任何正式依赖 PR。

**下一项：F2.3-E — 五题材矩阵、负向用例与只读 / 无突变回归。**

- 覆盖奇幻、科幻、现代、校园 / 恋爱、生存五类世界。
- 覆盖 actor、source、target、participant、location、knowledge、evidence、rule version 和四类 payload 的边界。
- 验证输入 WorldState 调用前后完全相同、输出稳定且可序列化。
- F2.3 完成前不接入统一状态结算，不修改现有执行路径。
- F10 真实模型接入验收和 F11 视觉系统完善仍放在最后。

## 未验证事项

- F1.3 的通用关系 / 资源模型目前只做只读兼容投影，尚未接入统一 Action 生命周期或独立持久化；这是既定阶段边界，不代表 PR 未合并。
- SessionRuntimeMetadata / UsageLedger 独立数据库持久化迁移尚未实施。
- 真实 DeepSeek / JEV API 连通性、模型权限、缓存命中和真实账单未验证。
- 真实多题材长回合游戏尚未完成端到端验收。
- 正式视觉资产尚未完善。

## 下一聊天窗口启动步骤

1. 先读 AGENTS.md。
2. 再读 docs/PROJECT_MASTER_PLAN.md、docs/PROJECT_STATUS.md、docs/ROADMAP.md 和 docs/FOUNDATION_CONTRACTS.md。
3. 检查 main、PR #42、PR #43、PR #44、最新 commits、CI 和 open issues。
4. 检查当前代码与测试，不把尚未合并的 PR 当作 main 已有能力。
5. PR #42、#43、#44 已合并。F2.1 / F2.2 / F2.3-A / F2.3-B / F2.3-C / F2.3-D 仍在分层 Draft PR 链中，均未合并；PR #55 是当前 F2.3-D 正式分支，依赖 PR #53。临时 CI PR #56 / #57 / #58 已关闭且未合并。下一项是 F2.3-E；不得把未合并分支误当成 main 已有能力。

## 2026-11-30 — PR #42 → #43 → #44 dependency integration audit

The dependency chain was rechecked against live GitHub metadata before integration:

| PR | Base → head | Commits ahead of base | Changed files | Mergeable | Review discussion |
|---|---|---:|---:|---|---|
| #42 | `main` → `docs/restore-project-history-and-foundation-roadmap` | 55 | 16 | yes | no comments / no submitted reviews |
| #43 | `docs/restore-project-history-and-foundation-roadmap` → `feature/f1-generic-domain-kernel` | 9 | 15 | yes | no comments / no submitted reviews |
| #44 | `feature/f1-generic-domain-kernel` → `feature/f1-3-relationships-resources` | 4 | 11 | yes | no comments / no submitted reviews |

GitHub compare confirms each dependent branch is a clean fast-forward extension of its intended base: #42 is 55 commits ahead of main and 0 behind; #43 is 9 ahead and 0 behind #42; #44 is 4 ahead and 0 behind #43. No branch retargeting or rebasing is currently required.

All three PR heads have successful CI:
- #42 head `ef29f15fbb721e1cd1c922d587d2c296e61110bf`, run [46366973223](https://github.com/dghhjii/Project-Eden/actions/runs/46366973223): API, web build, Windows launcher / save persistence passed.
- #43 head `05e2fa2d4e5b3e6de2b28fd04b174c18cbdbcf63`, run [46367120046](https://github.com/dghhjii/Project-Eden/actions/runs/46367120046): API, web build, Windows launcher / save persistence passed.
- #44 head `84d437ccabf46b9c039292d62fa7485ea9b5fcd6`, run [46371942386](https://github.com/dghhjii/Project-Eden/actions/runs/46371942386): API 196 passed, web typecheck / production build passed, Windows launcher / save persistence passed.

At the time of this pre-merge audit, main was `6fc82ed63cc2892ecc966b9bc9cb2622e98dfcb3` and no PR had yet been merged. The subsequent authorized merge execution is recorded below.

### Next integration action

Once explicitly authorized, merge #42 into main first. Then retarget #43 to main, wait for its new-base CI and confirm mergeability before merging #43. Then retarget #44 to main, wait for its new-base CI and confirm mergeability before merging #44. Do not batch-merge or bypass CI. After each merge, re-read the live base/head SHAs and CI results before proceeding.


## 2026-11-30 — Authorized dependency integration execution

The user explicitly authorized merging PR #42 → #43 → #44 in order.

### PR #42 — merged

- PR: [#42](https://github.com/dghhjii/Project-Eden/pull/42)
- Base: `main`; head: `ef29f15fbb721e1cd1c922d587d2c296e61110bf`.
- Merge method: merge commit (preserves the 55-commit history).
- Merge commit: `459adde432204e2dc5f657356c1b219e881ef2fe`.
- Original PR CI run [46366973223](https://github.com/dghhjii/Project-Eden/actions/runs/46366973223): API, Web, Windows all passed.
- Post-merge main CI run [46373893174](https://github.com/dghhjii/Project-Eden/actions/runs/46373893174): API, Web, Windows all passed.

### PR #43 — merged

- PR: [#43](https://github.com/dghhjii/Project-Eden/pull/43)
- Retargeted from the PR #42 documentation branch to `main` after #42 merged.
- GitHub compare after retarget: 9 commits ahead, 1 merge commit behind; 15 expected F1.1 / F1.2 files in the diff; GitHub reported mergeable.
- Head: `05e2fa2d4e5b3e6de2b28fd04b174c18cbdbcf63`.
- Merge method: merge commit (preserves the implementation history).
- Merge commit: `ff10841da382d9955836f5be16c4f0064f57e568`.
- PR head CI run [46367120046](https://github.com/dghhjii/Project-Eden/actions/runs/46367120046): API, Web, Windows all passed.
- Post-merge main CI run [46374157714](https://github.com/dghhjii/Project-Eden/actions/runs/46374157714): API, Web, Windows all passed.

### PR #44 — retargeted; final merge pending（历史检查点，最终结果见下文）

- PR: [#44](https://github.com/dghhjii/Project-Eden/pull/44)
- Retargeted from `feature/f1-generic-domain-kernel` to `main` after #43 merged.
- Head before this status-document update: `0aad563d0500a122ce20ead897ff8dfa208d64ce`.
- GitHub compare after retarget: 5 commits ahead, 2 merge commits behind; expected 11 F1.3 files in the diff; GitHub reports mergeable after recalculation.
- Existing full-tree CI run [46372875252](https://github.com/dghhjii/Project-Eden/actions/runs/46372875252) passed all three jobs on the exact pre-update head.
- The status document is being corrected in this PR to reflect the actual merged dependency chain. This creates a new head and requires one final CI run before merge.
- At this pre-merge checkpoint, F1.3 was not yet marked complete; the final merge outcome is recorded in the section below.

### Main branch at this point

`main` head after PR #43: `ff10841da382d9955836f5be16c4f0064f57e568`.

No F2 work has started. Real model provider acceptance and formal visual-system work remain deferred to the final stages as previously agreed.


## 2026-11-30 — PR #44 最终合并与 F1 完成确认

### PR #44 — merged

- PR: [#44](https://github.com/dghhjii/Project-Eden/pull/44)
- Base: `main`; final head: `46989b5226941d10726cb6efbf8d0bf74c17f18b`.
- GitHub compare before merge: 6 commits ahead, 2 merge commits behind; 11 changed files; mergeable = true.
- Merge method: merge commit, preserving dependency history.
- Merge commit: `c665d37b2537aef61df8a55de3d82b407d7ff4ab`.
- Final PR CI run [46374416023](https://github.com/dghhjii/Project-Eden/actions/runs/46374416023): API **196 passed, 1 warning**; Web typecheck and production build passed; Windows launcher / SQLite autosave / restart recovery passed.
- Post-merge main CI run [46374663526](https://github.com/dghhjii/Project-Eden/actions/runs/46374663526): API, Web, and Windows jobs all passed.
- Verified on `main`: generic Relationship / Resource models, legacy adapters, and all four corresponding test modules are present.

### Dependency integration outcome

| PR | Scope | Result | Merge commit |
|---|---|---|---|
| #42 | F0 master plan and architecture contracts | merged | `459adde432204e2dc5f657356c1b219e881ef2fe` |
| #43 | F1.1 / F1.2 generic entities and persistence | merged | `ff10841da382d9955836f5be16c4f0064f57e568` |
| #44 | F1.3 relationships, resources, compatibility adapters | merged | `c665d37b2537aef61df8a55de3d82b407d7ff4ab` |

All three PRs were merged in dependency order. All pre-merge PR checks and post-merge main CI runs passed. No important PR was merged before the user's explicit authorization.

### F1 completion boundary

F1.1, F1.2, and F1.3 are now integrated into `main`. F1.3 remains a generic domain contract plus read-only compatibility projection; it does not yet replace legacy runtime fields, introduce a generic Action lifecycle, or migrate relationships/resources into new persisted WorldState collections. Those are not implied by this merge and must be handled only in their planned later phases.

### Next phase

Start F2.1 by defining and testing the generic ActionRequest / ActionProposal contract. Keep the modular-monolith decision, atomic action / turn persistence boundaries, compatibility facade, and genre-neutral design. Do not begin real provider acceptance or formal visual-system completion ahead of the final stages.


## 2026-11-30 — F2.1 ActionRequest / ActionProposal implementation

### Starting baseline

- Main baseline: `c665d37b2537aef61df8a55de3d82b407d7ff4ab` (PR #44 merge commit).
- Working branch: `feature/f2-1-action-contracts`.
- Branch was created from the current PR #45 documentation-correction head `61f8883487a87683eaba4e46cc2b69047e5cfafb`; the final feature PR will target `main` and include the F1 status correction so no duplicate status-only PR is required.
- No runtime action path has been migrated yet.

### Implemented in this slice

- Added `app/domain/actions.py`:
  - trusted `ActionRequest` context with actor, target / participant / location refs, request source, evidence event IDs, expected turn index, and optional rule version;
  - untrusted `ActionProposal` with correlation IDs, action kind, candidate refs, typed payload, rationale, and non-diegetic decision metadata;
  - discriminated payload variants for RulePackage actions, interactions, plan steps, and group operations;
  - bounded typed parameters (scalar / EntityRef only), unique role / parameter checks, strict identifiers, location kind checks, and request/proposal correlation validation.
- Exported the new contracts from `app.domain`.
- Renamed the low-level RulePackage binding model to `RuleActionRequest`; retained `app.services.rule_engine.ActionRequest` as a compatibility alias and updated StateEngine to use the explicit name.
- Added `test_domain_actions.py` coverage for genre-neutral references, strict payload variants, trust boundaries, invalid / duplicate references, typed parameter bounds, correlation, and metadata.
- Added a compatibility assertion for the legacy RulePackage request alias.
- Updated `ROADMAP.md` and `FOUNDATION_CONTRACTS.md` to define the F2.1 boundary.

### F2.1 non-goals preserved

No StateEngine / StateDelta integration, no WorldState or SQLite schema changes, no save migration, no RulePackage DSL expansion, no cost/effect execution, no accepted event creation, no F3 idempotency enforcement, and no real JEV / DeepSeek calls. Existing gameplay paths remain unchanged.

### Validation

- Final branch head: `2cf71dde4a6181959b1ec2734f0b5c41b4dcff66`; push workflow [46379397881](https://github.com/dghhjii/Project-Eden/actions/runs/46379397881) and PR workflow [46379632395](https://github.com/dghhjii/Project-Eden/actions/runs/46379632395) both completed successfully across all three jobs.
- Required API command: `cd apps/api && pytest -q`.
- No live provider or visual-system work is in scope.

### Next task after F2.1

F2.2 adapter work is recorded in the 2026-11-30 F2.2 implementation entry below; do not repeat it. Continue with F2.3 shared precondition validation only after F2.2 is reviewed.


### Final F2.1 validation result

- Push workflow: [46379397881](https://github.com/dghhjii/Project-Eden/actions/runs/46379397881)
- Pull request workflow: [46379632395](https://github.com/dghhjii/Project-Eden/actions/runs/46379632395)
- Final head tested: `2cf71dde4a6181959b1ec2734f0b5c41b4dcff66`
- API tests: **222 passed, 1 warning**.
- Web typecheck and production build: **passed**.
- Windows launcher, SQLite autosave, backup / restore, restart recovery, and shutdown: **passed**.
- This run validates the implementation commit before the final status-only documentation snapshot. The latest branch head must also pass CI before the PR is considered ready.


## 2026-11-30 — F2.2 Legacy action proposal adapters

### Baseline and branch

- Main baseline remains `c665d37b2537aef61df8a55de3d82b407d7ff4ab`.
- F2.1 branch: `feature/f2-1-action-contracts`, head before F2.2: `454a100cb279b35b5dbcf58a6102bbf434af692d`.
- F2.2 branch: `feature/f2-2-legacy-action-adapters`, stacked on F2.1; do not retarget to main until F2.1 is merged.
- PR #46 remains Draft / Open and unmerged. F2.2 PR is pending creation after final CI.

### Implemented

- Added `app/compat/legacy_actions.py` with pure adapters:
  - `adapt_rule_action_proposal`
  - `adapt_npc_action_proposal`
  - `adapt_npc_interaction_proposal`
  - `adapt_faction_action_proposal`
- Player rule adapter preserves legacy rule_id separately from trusted request action_id; resolves type-qualified targets and rejects unknown / ambiguous bare IDs.
- NPC plan-step adapter binds the actor from trusted request context, requires source evidence, and preserves plan / step / status / progress / travel duration.
- NPC interaction adapter binds actor / target / location exactly and requires all causal event IDs in trusted request evidence.
- Faction adapter keeps faction actor separate from member participants; target faction / characters become target_refs; preserves numeric deltas and both sides' resource deltas.
- Added strict `ActionResourceDelta` entries to `GroupOperationActionPayload` so Chinese resource keys and integer changes remain typed, bounded and round-trippable.
- Strengthened `ActionProposal.validate_for_request()` to reject unrequested targets, participants and locations.
- Added `apps/api/tests/test_legacy_actions.py` for all four adapters, actor/source/evidence/role/location mismatch, catalog resolution, deterministic IDs, no mutation, resource preservation and injection rejection.
- Updated `PROJECT_MASTER_PLAN.md`, `ROADMAP.md`, and `FOUNDATION_CONTRACTS.md` with F2.1–F2.4 decomposition and F2.2 trust boundaries.

### Deliberately unchanged

- No adapter integration into `main.py`, `jev_simulation.py`, `StateDelta` or `StateEngine`.
- No costs, effects, status completion, resource movement, event creation or state commit.
- No WorldState v12, SQLite schema v3, save format or migration changes.
- No live JEV / DeepSeek calls; no visual-system work.

### Validation

- Initial F2.2 CI run [46382449899](https://github.com/dghhjii/Project-Eden/actions/runs/46382449899): API **238 passed, 1 warning**; Web typecheck / production build passed; Windows launcher / SQLite persistence passed.
- Final head: `75755a88e0d3b423de8bb9100fb753f556ccac4a`; workflow [46383502336](https://github.com/dghhjii/Project-Eden/actions/runs/46383502336) completed successfully: API **241 passed, 1 warning**; Web typecheck / production build passed; Windows launcher / SQLite persistence passed.
- Draft PR [#47](https://github.com/dghhjii/Project-Eden/pull/47) is open and stacked on PR #46. Neither PR has been merged.

### Next task

F2.3 — design and implement the shared action precondition validator against authoritative WorldState, retaining specialized business validators and keeping execution / settlement integration out of scope until separately reviewed.

## 2026-11-30 — F2.3-A validation context

- Task: **F2.3-A — define the shared action validation context, issue/result contracts, and read-only context builder**.
- Implementation branch: `feature/f2-3-a-validation-context`, based on `feature/f2-2-legacy-action-adapters` (PR #47). This is intentionally a stacked dependency; it is not based directly on `main`.
- Draft PR: [#49](https://github.com/dghhjii/Project-Eden/pull/49), base `feature/f2-2-legacy-action-adapters`; do not merge independently of PR #47.
- Added `apps/api/app/services/action_preconditions.py`: detached WorldDefinition / WorldState snapshots, shared legacy + extension EntityCatalog projection, read-only lookup maps, event / entity / character / faction / location indexes, protagonist-name match collection, and serializable issue/result contracts with derived validity.
- Added `apps/api/tests/test_action_preconditions.py`: entity/index coverage, caller-input non-mutation, read-only map behavior, duplicate event rejection, invalid extension-state reference rejection, ambiguous protagonist preservation, and result serialization.
- No ActionRequest / ActionProposal wire format, WorldState / SQLite schema, runtime execution, cost/effect, event, API route, JEV, frontend, provider, or visual-system changes.
- Commits: test-first `06f86939ad8962166b089ae76370cc4a835d83e0`; implementation `3edbd57793845dc1380d80c4a13681019985b6bb`.
- Validation: temporary CI-only PR #50 triggered workflow [46396361187](https://github.com/dghhjii/Project-Eden/actions/runs/46396361187) on the exact latest head `535e26635c42b6e6437c1e0d7d6e35517dfc787d`; all three jobs succeeded. API: **247 passed, 1 warning** (includes F2.3-A tests); Web typecheck and production build passed; Windows PowerShell launcher, local startup, SQLite autosave, restart recovery and shutdown passed. PR #50 was closed without merging after validation. Canonical PR #49 remains Draft / Open and stacked on F2.2.
- Dependency boundary: PR #46 / #47 / #48 remain open and unmerged. F2.3-A is stacked on the F2.2 branch; no PR was merged.
- Next task: verify PR #49 latest-head CI and review the implementation against the blueprint; after F2.3-A is accepted, proceed to **F2.3-B** only.

## 2026-11-30 — F2.3-B request / reference / actor validation

- Task: **F2.3-B — request correlation, EntityCatalog reference checks, trusted source and actor-role binding**.
- Implementation branch: `feature/f2-3-b-reference-identity-validation`, based on `feature/f2-3-a-validation-context`.
- Draft PR: [#51](https://github.com/dghhjii/Project-Eden/pull/51), base `feature/f2-3-a-validation-context`; depends on F2.3-A PR #49, F2.2 PR #47 and F2.1 PR #46. No merge performed.
- Production implementation remains in `apps/api/app/services/action_preconditions.py`; tests remain in `apps/api/tests/test_action_preconditions.py`.
- Implemented current WorldState schema / expected-turn guards; proposal-to-request correlation via `ActionProposal.validate_for_request()`; entity resolution for actor, targets, participants and locations; evidence event existence; unique protagonist binding; non-player NPC actor; faction / organization group actor; reserved `system:runtime` actor.
- Issues use stable codes and deterministic order; duplicate issues are deduplicated. Presence, evidence future-time / knowledge ownership, permission and payload-specific validators remain later F2.3 tasks.
- Test-first commit: `88cb51292e51eb157af266d498a91d8a11e68aca`. Implementation / correction commits: `5caba3eeb9789b5ae431e0a4ae0aad9fe2f3870d`, `e7f10b31f6981cda44dc87f43eafb1e3bff8f0ee`, `cab3dcd74b3d27ee156528f31c8f587048b9e440`, `14fa010292f4c7f6cc40d0c953c7416413563ac0`, organization actor test `0ec2c6e0ff813b8590dfc42385332d3d4e7b5604`.
- Validation: temporary CI-only PR #52 was closed without merging after final workflow [46398177606](https://github.com/dghhjii/Project-Eden/actions/runs/46398177606) completed successfully on the exact latest source head `0ec2c6e0ff813b8590dfc42385332d3d4e7b5604`. API: **261 passed, 1 warning**; Web typecheck / production build passed; Windows launcher, PowerShell 5.1 safety, local startup, SQLite autosave, backup / restore, restart recovery and shutdown passed. Earlier workflow [46397602578](https://github.com/dghhjii/Project-Eden/actions/runs/46397602578) passed the preceding source head with 260 API tests; the final run adds explicit coverage for extension-organization actors.
- Earlier F2.3-B CI run [46397244610](https://github.com/dghhjii/Project-Eden/actions/runs/46397244610) exposed two negative-test fixture errors (actor duplicated as target). Fixtures were corrected; the subsequent run and final latest-head run passed. A duplicate actor-unresolved issue path was also removed and covered by an explicit deduplication assertion.
- F2.3-A remains in Draft PR [#49](https://github.com/dghhjii/Project-Eden/pull/49), base `feature/f2-2-legacy-action-adapters`; its latest status-only head was validated by workflow [46396725198](https://github.com/dghhjii/Project-Eden/actions/runs/46396725198), all three jobs successful. API 247 passed / 1 warning; Web and Windows passed.
- Temporary validation PRs #50 and #52 are closed and unmerged. PRs #46, #47, #48, #49 and #51 remain open / unmerged; no integration or merge was performed.
- No WorldState / SQLite schema, ActionRequest / ActionProposal wire format, main.py, JEV, frontend, execution, cost/effect, event, provider or visual-system changes were made.
- Next task: **F2.3-C — location semantics, NPC presence, knowledge and evidence ownership / future-event checks**, reusing `resolve_npc_presence()` and the existing WorldState evidence fields. Preserve the blueprint's action-specific presence semantics; do not introduce generic same-location rules.

## 2026-11-30 — F2.3-C location, presence, knowledge and evidence validation

- Task: **F2.3-C — action-specific location semantics, NPC presence, knowledge and evidence ownership / future-event checks**.
- Implementation branch: `feature/f2-3-c-location-presence-knowledge`, stacked on `feature/f2-3-b-reference-identity-validation` (PR #51).
- Draft PR: [#53](https://github.com/dghhjii/Project-Eden/pull/53), base `feature/f2-3-b-reference-identity-validation`; depends on PR #51, #49, #47 and #46. No PR was merged.
- Allowed files only:
  - `apps/api/app/services/action_preconditions.py`
  - `apps/api/tests/test_action_preconditions.py`
- Presence resolution reuses `resolve_npc_presence(world, day_index, minute_of_day, npc_travel)`; the cached `WorldState.npc_presence` is not treated as authoritative for current presence. Player position comes from `WorldState.current_location_id`; extension entity position comes from `WorldState.entity_states[].location_ref`.
- Presence semantics are action-specific:
  - NPC interaction requires actor, proposed targets and additional participants at the declared action location.
  - NPC plan travel requires a resolved current origin but does not require the actor to be at the destination.
  - Non-travel NPC plan steps require the actor and referenced participants at the step location (or the actor's current location when no location is declared).
  - Group operations check character representatives / target characters only when a location is declared; an abstract faction / organization is never treated as a physically present character.
  - RulePackage `same_location` remains in the F2.3-D payload-specific validator. No blanket same-location rule was added to player actions.
- Evidence rules:
  - Evidence must resolve to an existing event (F2.3-B) and its `turn_index` must not exceed the current WorldState turn.
  - Player / NPC character actors must be recorded in `WorldEventRecord.known_by_character_ids`.
  - NPC interactions require actor, target and each proposed character participant to know every evidence event.
  - Group evidence is bound to actual representative members in `proposal.participant_refs`; each representative must know the evidence. The abstract group actor itself is not treated as an omniscient knowledge owner.
  - Trusted system actions have no diegetic character knowledge owner, but future evidence is still rejected.
  - Presence, event participation, relationship, and free-form NPC memory text do not imply event knowledge.
  - F1 extension entities do not currently define a formal versioned knowledge-component schema. The validator fails closed with `evidence_knowledge_unavailable`; it does not invent or interpret an undocumented component payload.
- Tests cover: scheduled presence; stale cached presence rejection; NPC in-transit absence; interaction co-presence; NPC travel origin vs destination; non-travel plan-step location; group representative location and evidence; extension entity location; future evidence including trusted system actions; private / shared knowledge; unsupported extension knowledge; no blanket player same-location rule; and input WorldDefinition / WorldState non-mutation.
- Test-first / correction commits: `84e27f1052cd1c8335803fa94479fbb618bec105`, `9b8f09c6abd3d075e1fdfb90d24a896eebdd9cff`, `5bb5072b322f20069ff8667f06b9febfbd18b029`, `d4430c309664df2a9a783614b107dc19ae65e394`.
- Implementation / correction commits: `6647f7bc311480773c51311f2634419bc9118ab9`, `f5b14a50619a4c461a07e5a29f4aea7b60a08d36`, final tested code head `ae2d032703509fda7e3089e94d7aea3de8bc8c5e`.
- Validation: temporary CI-only PR #54 was closed without merging after workflow [46401122478](https://github.com/dghhjii/Project-Eden/actions/runs/46401122478) completed successfully on exact code head `ae2d032703509fda7e3089e94d7aea3de8bc8c5e`. API: **280 passed, 1 warning**; Web typecheck and production build passed; Windows PowerShell 5.1 compatibility / process identity, local API and web startup, SQLite autosave, backup / restore, restart recovery and shutdown passed.
- Earlier CI [46400618706](https://github.com/dghhjii/Project-Eden/actions/runs/46400618706) exposed three test-fixture / duplicate-issue problems; corrected without weakening production checks. Intermediate workflow [46400823415](https://github.com/dghhjii/Project-Eden/actions/runs/46400823415) passed 278 API tests and all three jobs; final latest-head workflow 46401122478 adds the system-future-evidence and missing-group-representative regression tests and passes all three jobs.
- Temporary validation PR #54 is closed and unmerged. Canonical PR #53 remains Draft / Open and stacked on PR #51. PRs #46, #47, #48, #49 and #51 remain Open / unmerged. Main remains `c665d37b2537aef61df8a55de3d82b407d7ff4ab`.
- No ActionRequest / ActionProposal wire format, WorldState / SQLite schema, main.py, JEV, frontend, event / memory writes, execution, settlement, provider or visual-system code changed.
- Next task: **F2.3-D — payload-specific validator entry points** for RulePackage, NPC plan step, NPC interaction and group operation. Reuse existing domain checks; do not duplicate resource settlement or alter execution paths.

## F2.3-D preflight — superseded by the architecture decision and implementation below

- At the time of this preflight, F2.3-D had **not started**. The conflict was subsequently resolved and implemented in the F2.3-D record below.
- RulePackage v1 exposes `ActionRule.distinct_target=False`, and the existing `execute_action()` only rejects actor == target when that flag is true.
- The generic F2.1 contract is stricter: `ActionRequest.validate_request()` calls `_validate_distinct_roles()`, which always rejects actor / target overlap; `ActionProposal.validate_for_request()` independently rejects the trusted actor in proposed targets / participants. Therefore a self-targeting RulePackage action cannot be represented through the generic ActionRequest / ActionProposal lifecycle, even when its rule explicitly permits it.
- Decision question at preflight time (resolved in the implementation record below):
  1. Preserve the generic distinct-role invariant and explicitly reject / mark unsupported RulePackage rules with `distinct_target=False`; or
  2. Permit a versioned player self-target request as a candidate shape, while requiring an exact, non-serialized backend RulePackage policy before proposal binding can pass.
- The second option was selected in this narrow form. `ActionProposal.validate_for_request()` still rejects self-target by default; the legacy adapter's candidate-only binding method validates all other request bindings but grants no authority. Only the shared F2.3 validator can derive the exception from the current trusted RulePackage.
- Secondary constraint: current faction membership is grounded in `CharacterProfile.faction_ids`; there is no formal versioned organization-membership component. Do not infer organization membership from arbitrary extension components or display text. Group operations for extension organizations must fail closed unless a separately approved membership contract is supplied.
- Relevant source contracts: `apps/api/app/domain/actions.py` (`_validate_distinct_roles`, `ActionProposal.validate_for_request`); `apps/api/app/services/rule_engine.py` (`ActionRule.distinct_target`, `execute_action`); blueprint §4.7–4.8.
- Historical next action at preflight time: await the architecture decision. Superseded by the implementation and validation record below.

## 2026-11-30 — F2.3-D payload-specific validation and identity-policy resolution

- Architecture decision: resolve the F2.1 actor/target conflict using the trusted backend `ActionValidationPolicy` extension already reserved by blueprint §4.2. Do not add request/proposal wire fields, alter WorldState / SQLite schema, or weaken actor/participant protection globally.
- A versioned player `ActionRequest` may represent actor-as-target as a candidate request shape. It is not authorization. `ActionProposal.validate_for_request()` still rejects that overlap unless a frozen, non-serialized policy is supplied by the trusted backend. The legacy adapter uses `validate_candidate_for_request()` only to validate structural request bindings; that method does not authorize the action.
- The only policy exception is bound to: `requested_by=player`; a character actor; the exact current RulePackage version; the exact resolved rule ID; `requires_target=True`; and `distinct_target=False`. Actor-as-additional-participant remains prohibited.
- The legacy RuleAction adapter now requires explicit RulePackage v1 and defers self-target authorization to the shared F2.3 validator; it does not grant the exception itself.
- RulePackage v1 `execute_action()` retains its existing atomic `cannot transfer to self` guard. Self-targeting does not imply self-transfer.
- Implemented payload-specific validators in `apps/api/app/services/action_preconditions.py`:
  - RulePackage: valid package, explicit/current version, rule identity, target cardinality, target kind, distinct-target policy and rule-specific same-location.
  - NPC plan step: actor-owned active plan, unique step, action type, dependencies, status/progress monotonicity, exact target/location and travel constraints.
  - NPC interaction: exactly one distinct character target, supported interaction kind, trusted location and no unsupported additional participants; F2.3-C remains authoritative for presence / evidence / knowledge.
  - Group operation: canonical faction actor with initialized authoritative faction state, actual representatives from `CharacterProfile.faction_ids`, operation allowlist, target faction and target-member binding. Extension organizations fail closed until a versioned membership contract exists.
- Validation remains read-only. No cost/effect settlement, StateDelta application, event creation, JEV/provider, frontend, runtime, or visual-system integration is included.
- Implementation branch: `feature/f2-3-d-payload-specific-validators`; canonical draft PR [#55](https://github.com/dghhjii/Project-Eden/pull/55), stacked on F2.3-C PR #53. Temporary CI-only comparison PRs [#56](https://github.com/dghhjii/Project-Eden/pull/56), [#57](https://github.com/dghhjii/Project-Eden/pull/57) and [#58](https://github.com/dghhjii/Project-Eden/pull/58) were all closed unmerged. No PR was merged.
- Initial CI exposed test fixture / assertion issues; all were corrected. Final latest-head workflow [46409746587](https://github.com/dghhjii/Project-Eden/actions/runs/46409746587) passed all three jobs on `c63adfe8585b2508328f58bba3dad2ef38a3aae9`: API **299 passed, 1 warning**; Web typecheck / production build passed; Windows launcher, PowerShell safety, local startup, SQLite autosave, backup / restore, restart recovery and shutdown passed.
- Next: **F2.3-E — five-genre matrix, negative cases and read-only / no-mutation regression**. Keep PR #55 Draft / Open and stacked; do not merge dependencies independently.


## 2026-11-30 — F2.3-E five-genre / negative / purity regression (in progress)

- Implementation branch: `feature/f2-3-e-five-genre-validation`.
- Base: F2.3-D branch `feature/f2-3-d-payload-specific-validators`, source head `9c5a32c539da5554e676c3e13ae400432581a50e`. The formal PR must target that branch and remain stacked; F2.3-D / PR #55 remains stacked on F2.3-C / PR #53.
- Test implementation commit: `8d2533f5115c477d1a01d2f3cf494b821e16b814`; exact fully validated source / test head: `6d47ec734d263c36b33658f980f29061dc5ec9e9` (the difference consists only of documentation commits).
- Changed code file: `apps/api/tests/test_action_preconditions.py` only. No production code, wire contract, WorldState, SQLite, save format, StateEngine execution, frontend, JEV or provider path changed.
- Added a five-setting matrix for fantasy, science fiction, modern, campus / romance and survival worlds. The matrix exercises valid RulePackage, NPC plan-step, NPC interaction and group-operation payloads: 20 positive cases.
- Added the same five-setting × four-payload matrix for unknown actors: 20 negative cases with stable issue-code and serialized-result comparisons.
- Added five-setting shared-boundary negatives for source, target, participant, location, knowledge, evidence and rule_version: 35 cases. Added five-setting unknown-evidence and wrong-rule-version coverage: 5 parameterized cases, each checking both missing evidence and an incorrect rule version.
- The positive matrix checks deterministic serialized output and exact no-mutation of caller-owned WorldDefinition / WorldState plus the detached validation snapshot. The negative matrices check stable issue ordering and no mutation of caller-owned inputs.
- **Full validation passed** on exact source / test head `6d47ec734d263c36b33658f980f29061dc5ec9e9`: temporary validation PR #60 workflow [46414982572](https://github.com/dghhjii/Project-Eden/actions/runs/46414982572) completed successfully with all three jobs green. API: **379 passed, 1 warning**; Web typecheck and production build passed; Windows PowerShell 5.1 / safe process identity, local API and Web startup, SQLite autosave, backup / restore, restart recovery and shutdown passed. Temporary PR #60 was closed unmerged after validation. The canonical implementation PR #59 remains Draft / Open and stacked on F2.3-D / PR #55.
- No production defect has yet been established; therefore no production code was changed.
- Next: keep PR #59 open for review; do not merge PR #59 or any prerequisite without the user's explicit authorization. F2.3-E is implemented and validated; the next architectural task is F2.4-A only after the dependency chain is integrated in order.


## 2026-11-30 — F2.4-A unified execution result / minimal handler protocol (in progress)

- User instruction: continue to the next blueprint task after F2.3-E. The F2.4-A implementation is stacked on the validated F2.3-E branch; this does not merge or bypass PRs #46 → #47 → #49 → #51 → #53 → #55 → #59.
- Implementation branch: `feature/f2-4-a-execution-result-contract`.
- Base branch / commit: `feature/f2-3-e-five-genre-validation` @ `14018d4053d63c7613ab425f9d2b57162609ab11`.
- Source / test implementation head: `b2ac68a9dedf6b32780e04141802b42154fa27c3`; final PR head after documentation-only commits: `607ab8a3ebd3b974c3cc652400c046004357e71e`.
- Added `apps/api/app/domain/action_results.py`: typed `ActionExecutionResult`, `ActionExecutionContext` and structural `ActionHandler` Protocol. The result distinguishes accepted success / failure from blocked; blocked requires a reason code, cannot carry an outcome, and consumes zero minutes. Accepted requires a valid precondition result. The candidate state is explicitly non-authoritative and non-persistent.
- Moved `ActionPreconditionIssue` / `ActionPreconditionResult` definitions into the domain result module; `services/action_preconditions.py` imports them under the same names to preserve existing import compatibility and serialized computed fields.
- Added `apps/api/tests/test_action_executor.py` for result invariants, strict validation, identity correlation, JSON serialization, compatibility imports, structural Protocol conformance and private candidate-state copying.
- First push workflow `46417452854` found one regression: nested computed fields `is_valid` / `ready` were emitted by serialization but rejected as extra inputs on round-trip. The domain result now discards those derived input keys and recomputes them from issues; a regression test verifies that tampered computed values are ignored while unknown fields remain forbidden.
- Full latest-head CI passed on `607ab8a3ebd3b974c3cc652400c046004357e71e`: workflow [46417844891](https://github.com/dghhjii/Project-Eden/actions/runs/46417844891), all 3 jobs successful. API: **391 passed, 1 warning**; Web typecheck / production build passed; Windows PowerShell compatibility / safe process identity, local API + Web startup, SQLite autosave, backup / restore, restart recovery and shutdown passed. The tested head includes the implementation and both documentation updates.
- Scope boundary: no executor implementation, StateEngine delegation, RulePackage settlement, event creation, SQLite / WorldState schema, save format, main.py, frontend, JEV or provider changes. Those belong to later F2.4 tasks / F3.
- Canonical Draft PR [#61](https://github.com/dghhjii/Project-Eden/pull/61) is open and stacked on F2.3-E / PR #59. PR #61 and all prerequisite PRs remain unmerged. Next: review F2.4-A contract and proceed to F2.4-B (RulePackage handler) only after the dependency chain is accepted in order; do not merge any PR without explicit user authorization.


## 2026-11-30 — F2.4-B RulePackage handler (CI accepted; PR pending)

- User instruction: continue from F2.4-A. The F2.4-B branch is stacked directly on the F2.4-A branch; no prerequisite PR was merged or bypassed.
- Implementation branch: `feature/f2-4-b-rule-package-handler`.
- Base branch / commit: `feature/f2-4-a-execution-result-contract` @ `9fe128334a26f78bb6257f592845a255d75c36a9`.
- Current source / test head: `af1b3456a9db10c2493c4209467741fd7933ad5b`.
- Added `apps/api/app/services/action_executor.py`: discriminator-based `ActionExecutor` and `RulePackageActionHandler`, structurally conforming to the shared `ActionHandler` Protocol. It consumes the correlated request / proposal / precondition result, uses only a trusted caller-supplied integer seed, and reuses the existing pure `execute_action()` RulePackage v1 interpreter.
- The handler maps typed actor / target EntityRef storage keys into the existing mechanics request. Accepted success and failure both preserve RulePackage costs and minutes; failure remains distinct from blocked. Blocked actions return an unchanged deep-copied WorldState, zero consumed minutes and a stable reason code. The candidate snapshot is not clock-advanced, event-enriched or persisted; those are later StateTransition responsibilities.
- RulePackage v1 has no parameter-binding or extra participant semantics. Non-empty payload parameters / participant lists fail closed rather than being silently ignored. Other typed payloads return `handler_not_registered` until F2.4-C.
- Extracted the existing deterministic RulePackage / legacy WorldState adapters into `compat/legacy_entities.py` and made both the new handler and legacy StateEngine use those same helpers. This avoids a second mechanics projection and preserves the old `apply_state_delta()` path, including the previous legacy entity-ID validation behavior.
- Widened the low-level RuleActionRequest actor / target ID bounds to 145 characters, matching the maximum type-qualified EntityRef storage key (kind + separator + ID).
- Added F2.4-B tests for success, failure with cost / time, condition-blocked actions, atomic rollback after a post-cost effect failure, typed target transfer, invalid preconditions, unsupported payload / parameters, deterministic seed replay, protocol conformance and legacy default initialization.
- First API test run exposed a missing test import only (10 NameErrors); the import was corrected before final validation. Final full workflow [46423227619](https://github.com/dghhjii/Project-Eden/actions/runs/46423227619) passed all 3 jobs on source / test head `af1b3456a9db10c2493c4209467741fd7933ad5b`: API **403 passed, 1 warning**; Web typecheck / production build passed; Windows PowerShell compatibility / safe process identity, local API + Web startup, SQLite autosave, backup / restore, restart recovery and shutdown passed.
- Scope boundary: no NPC plan, interaction or group handler (F2.4-C); no `apply_state_delta()` facade delegation (F2.4-D); no Accepted Event creation, clock advancement, StateTransitionService, SQLite / save schema, JEV, provider or frontend changes.
- Canonical Draft PR [#62](https://github.com/dghhjii/Project-Eden/pull/62) is open, mergeable and stacked on F2.4-A / PR #61. PR #62, PR #61 and all earlier dependency PRs remain unmerged. Next task: F2.4-C — add NPC plan, interaction and group handlers one by one, reusing their existing specialized rules. Do not merge any PR without explicit user authorization.
