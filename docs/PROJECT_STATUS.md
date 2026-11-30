# Project Eden 当前进度与聊天交接状态

> 本文件是动态状态快照。每次项目工作结束时必须更新。
> 产品和架构目标以 PROJECT_MASTER_PLAN.md 为准。

## 当前快照

- 日期：2026-11-30
- 仓库：dghhjii/Project-Eden
- main 当前基线（PR #43 合并后）：`ff10841da382d9955836f5be16c4f0064f57e568`
- F0 文档分支：`docs/restore-project-history-and-foundation-roadmap`
- F0 文档 PR：[#42](https://github.com/dghhjii/Project-Eden/pull/42)，已合并；merge commit：`459adde432204e2dc5f657356c1b219e881ef2fe`
- F1.2 实现分支：`feature/f1-generic-domain-kernel`
- F1.2 实现 PR：[#43](https://github.com/dghhjii/Project-Eden/pull/43)，已合并；merge commit：`ff10841da382d9955836f5be16c4f0064f57e568`
- F1.2 基线提交：`05e2fa2d4e5b3e6de2b28fd04b174c18cbdbcf63`
- F1.3 开发分支：`feature/f1-3-relationships-resources`
- F1.3 PR：[#44](https://github.com/dghhjii/Project-Eden/pull/44)，Open、Ready for review；PR #42 / #43 已合并，当前 base 为 `main`
- F1.3 当前 head（状态文档更新前）：`0aad563d0500a122ce20ead897ff8dfa208d64ce`
- 当前阶段：**F1 — 通用领域 / 数据内核**
- 当前子阶段：**F1.3 已实现；PR #44 已重定向 main，等待本次状态文档提交的 CI 后最终合并**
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

### F1.3 — 通用关系与资源领域模型

已在 PR #44 实现；PR #42 与 PR #43 已合并，PR #44 已重定向至 main，待最终合并：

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

- F1.3 的 Relationship / Resource 模型和旧数据兼容适配器已在 PR #44 实现，但仍是只读领域投影；尚未将它们加入 WorldBible / WorldState 的持久化集合，也没有替换现有运行时字段。这是为避免 F1 阶段双写、存档迁移和改变现有游戏行为而有意保留的边界。
- 通用领域模型尚未接入通用 Action 协议；扩展实体也尚未成为可执行通用行动目标。
- 既有人物、势力、地点的动态状态仍保留在旧字段；尚未统一迁移为通用组件。
- Knowledge、Goal、Plan、Task 等领域原语仍需后续阶段继续统一；现有系统继续通过兼容模型运行。
- SessionRuntimeMetadata 已建立领域模型并用于 usage / budget 计算，但当前仍通过兼容投影保存在 WorldState；独立表 / UsageLedger 持久化迁移尚未实施。
- WorldState v11 → v12 迁移已覆盖旧字段保留、幂等读取和备份 / 恢复测试；SQLite schema 未升级。
- StateEngine 只完成渐进式通用状态接入，没有进行大规模拆分。

## GitHub 依赖与分支注意事项

- PR #42：文档总方案，已合并至 main（merge commit `459adde432204e2dc5f657356c1b219e881ef2fe`）。
- PR #43：F1.1 / F1.2 实现，已重定向至 main 并合并（merge commit `ff10841da382d9955836f5be16c4f0064f57e568`）。
- PR #44：F1.3 实现，已重定向至 main，当前仍开放；最终 CI 通过后再合并。
- 仓库还存在旧分支 `feat/f1-generic-domain-kernel`。它与 PR #43 使用的 `feature/f1-generic-domain-kernel` 已分叉（相对比较：前者 ahead 6 / behind 13）；本次 F1.3 没有从该旧分支取代码。
- PR #42、#43、#44 均未发现待处理的 review 评论；不得把开放 PR 的内容描述为 main 已有能力。

## CI 验证

### PR #42 / #43 基线

- PR #42 workflow run [46366973223](https://github.com/dghhjii/Project-Eden/actions/runs/46366973223)：三项 CI 检查通过。
- PR #43 workflow run [46367120046](https://github.com/dghhjii/Project-Eden/actions/runs/46367120046)：API 174 passed；Web typecheck / production build 通过；Windows launcher / save persistence 通过。

### F1.3 最终验证

PR #44 最新代码提交 `3e895e1a0c88bdca5e37d16d5e7fe4f61f27eb25` 对应 workflow run [46371525911](https://github.com/dghhjii/Project-Eden/actions/runs/46371525911)：

- API tests：**196 passed，1 warning**。
- Web typecheck：通过。
- Web production build：通过。
- Windows launcher / save persistence：通过。

首次运行 [46371172483](https://github.com/dghhjii/Project-Eden/actions/runs/46371172483) 曾有 189 passed、2 failed；失败均来自新增关系适配器测试夹具缺少 WorldLocation.description。已修正测试夹具，最终验证提交及 run 46371525911 全部通过。该问题未要求改变生产模型。

以上结果不代表真实 JEV / DeepSeek 服务商已验收。

## 下一任务

**当前唯一下一项：完成 PR #44 在 main 基线上的最终 CI 验证，然后合并 PR #44。**

- 用户已明确授权按依赖顺序合并 PR #42、#43、#44；PR #42 与 #43 已完成合并。
- PR #44 已在 PR #43 合并后重新设置 base 为 main；必须确认最新 head 的全部 CI 成功、mergeable 为 true 后才合并。
- PR #44 合并后，F1.3 才视为进入 main 的已完成能力。
- PR #44 合并并核验 main 后，再开始 F2.1：统一 ActionRequest / ActionProposal 的基础契约；不得提前加入真实模型接入或正式视觉系统。

## 未验证事项

- F1.3 的通用关系 / 资源模型目前只做只读兼容投影，尚未接入统一 Action 生命周期或持久化。
- SessionRuntimeMetadata / UsageLedger 独立数据库持久化迁移尚未实施。
- 真实 DeepSeek / JEV API 连通性、模型权限、缓存命中和真实账单未验证。
- 真实多题材长回合游戏尚未完成端到端验收。
- 正式视觉资产尚未完善。

## 下一聊天窗口启动步骤

1. 先读 AGENTS.md。
2. 再读 docs/PROJECT_MASTER_PLAN.md、docs/PROJECT_STATUS.md、docs/ROADMAP.md 和 docs/FOUNDATION_CONTRACTS.md。
3. 检查 main、PR #42、PR #43、PR #44、最新 commits、CI 和 open issues。
4. 检查当前代码与测试，不把尚未合并的 PR 当作 main 已有能力。
5. 当前 PR #42 / #43 已在 main；PR #44 已重定向 main。先核验 PR #44 最终 CI 与合并结果，F1.3 进入 main 后再开始 F2。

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

### PR #44 — retargeted; final merge pending

- PR: [#44](https://github.com/dghhjii/Project-Eden/pull/44)
- Retargeted from `feature/f1-generic-domain-kernel` to `main` after #43 merged.
- Head before this status-document update: `0aad563d0500a122ce20ead897ff8dfa208d64ce`.
- GitHub compare after retarget: 5 commits ahead, 2 merge commits behind; expected 11 F1.3 files in the diff; GitHub reports mergeable after recalculation.
- Existing full-tree CI run [46372875252](https://github.com/dghhjii/Project-Eden/actions/runs/46372875252) passed all three jobs on the exact pre-update head.
- The status document is being corrected in this PR to reflect the actual merged dependency chain. This creates a new head and requires one final CI run before merge.
- Do not mark F1.3 complete on main until PR #44 is merged and the resulting main tree is verified.

### Main branch at this point

`main` head after PR #43: `ff10841da382d9955836f5be16c4f0064f57e568`.

No F2 work has started. Real model provider acceptance and formal visual-system work remain deferred to the final stages as previously agreed.
