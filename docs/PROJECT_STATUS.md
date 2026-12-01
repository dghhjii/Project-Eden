# Project Eden 当前进度与聊天交接状态

> 本文件是动态状态快照。每次项目工作结束时必须更新。
> 产品和架构目标以 PROJECT_MASTER_PLAN.md 为准。

## 当前快照

- 日期：2026-12-02
- 仓库：dghhjii/Project-Eden
- 已验收 main 基线（#203）：`0a8164717498cb42f795cb51350715c482564d0e`，[有限验收](https://github.com/dghhjii/Project-Eden/pull/203#issuecomment-7325025694)，[actor 篡改复核](https://github.com/dghhjii/Project-Eden/pull/203#issuecomment-7325315226)；PR/main CI 46738966421 / 46739622886 三项均通过，main API attempt 2 独立复跑通过；API 1861 passed / 2 skipped / 1 warning，F7 211，F6 137。非完整阶段退出。
- 当前阶段：**F7 — 剧情图谱与叙事一致性（F0–F6 已正式验收）**。
- 当前唯一任务：**F7-E05/E06 共享名额的玩家个人拒绝**，`feature/f7-e05-e06-personal-shared-refusal`。显式 V4 配置，旧 V1/V2/V3 不变，不自动决定 NPC 胜者。
- 当前状态导航：F0–F6 正式接受；E01、有限 E02/E03-A/E03-B/E03-C、#199–#203 有限接受；E03 整体仍 OPEN。[F7 §26](F7_EMERGENT_NARRATIVE_DIRECTOR_PLAN.md) 个人拒绝候选，精确 CI 验收前不计完成。F8 #170 锁定，F9→F11 立绘与视觉验收→F10 真实 provider 最后。
- F2.4-D 已完成并合并：PR #68 玩家 RulePackage facade（`152a2290f5e7f18d3db4e0795e1ceb138d57818d`）；PR #70 组织行动 facade（`d181b7de82fe80640a7f5d71d4684f3503390ea0`）；PR #71 NPC 计划 facade（`0bd77a8fb98ade560bf1fea03c63e5fa2c801cc6`）；PR #72 NPC 互动 facade（`111d2da82fd759f6532383c4c465769f9d4d8ef6`）。
- PR #72 exact-head workflow [46478089734](https://github.com/dghhjii/Project-Eden/actions/runs/46478089734) API 513 passed / 1 warning，Web / Windows 成功；合并后 main CI [46478539646](https://github.com/dghhjii/Project-Eden/actions/runs/46478539646) 三项全部成功。
- F2.4-E 覆盖：ActionExecutor dispatch / detached candidate / blocked rollback；RuleEngine 同 seed 重放与失败效果原子回滚；StateEngine 互动、计划、组织行动、玩家规则完整 WorldState 重放；五类题材下新 facade 与旧 RuleEngine 结果等价。
- F2–F4 执行蓝图 `docs/F2_F4_ARCHITECTURE_EXECUTION_BLUEPRINT.md` 仍位于 Draft PR #48 的旧分支，未进入 main；其 §6 仅作为 proposed design detail，当前实现事实以 main 代码、测试和本文件为准。
- PR [#73](https://github.com/dghhjii/Project-Eden/pull/73) 已合并：`3e487c0d0f201f9101580bbc3c90eafcdf808f61`；exact head `8b11428de0d6cc209584758692c3f19968178ec9`，PR CI [46481863380](https://github.com/dghhjii/Project-Eden/actions/runs/46481863380) API 517 passed / 1 warning，Web / Windows success；main CI [46483022877](https://github.com/dghhjii/Project-Eden/actions/runs/46483022877) 三项 success。同 SHA 后续 run 46533524308 cancelled，不计为通过。
- PR [#74](https://github.com/dghhjii/Project-Eden/pull/74) 已合并至 main：`14b4f58cb2d5868688f1ab14c49fa7c6a1c8461c`；exact head `8832c1f9566feebde1326d297f48f63b940d4ea6`，PR CI [46533752117](https://github.com/dghhjii/Project-Eden/actions/runs/46533752117) API 529 passed / 1 warning，Web / Windows success；main CI [46534035142](https://github.com/dghhjii/Project-Eden/actions/runs/46534035142) 三项 success。主角任一参与者知情兼容规则与非主角 NPC 全参与者知情规则均有 12 个参数化重放用例。
- PR [#75](https://github.com/dghhjii/Project-Eden/pull/75) 已合并至 main：`b508923b2cdfca78808d2dc8c954efa2e1fe6f37`；exact head `cb29ddd6c75fa5ef09c599f9bde258dd04abd8ba`，PR CI [46534962384](https://github.com/dghhjii/Project-Eden/actions/runs/46534962384) API 534 passed / 1 warning、Web / Windows success；合并后 main CI [46535216244](https://github.com/dghhjii/Project-Eden/actions/runs/46535216244) 三项 success。F2.4-E 验收完成。
- PR [#76](https://github.com/dghhjii/Project-Eden/pull/76) 已合并：`ab0c1ebaaf6db4045948bae5319b5c641d04361b`；exact head `6866b09c89682d2c91f307509474b56825336f35`，PR CI [46536472629](https://github.com/dghhjii/Project-Eden/actions/runs/46536472629) API 537 passed / 1 warning、Web / Windows success；main CI [46536751060](https://github.com/dghhjii/Project-Eden/actions/runs/46536751060) 三项 success。F3-A 兼容迁移切片验收完成；最终 typed TransitionCommand/Result 仍未实现。
- F3-B 第一切片 PR [#77](https://github.com/dghhjii/Project-Eden/pull/77) 已合并：`7c3dd0bee16993b57bf33fbfb2cabd38481a50cf`；exact head `b4a4569e18a4ae44cf46f64dfc683f9c1b39ebe0`，PR CI [46537842466](https://github.com/dghhjii/Project-Eden/actions/runs/46537842466) API 547 passed / 1 warning、Web / Windows success；main CI [46538106916](https://github.com/dghhjii/Project-Eden/actions/runs/46538106916) API / Web / Windows 三项 success。
- F3-B 第二切片 PR [#78](https://github.com/dghhjii/Project-Eden/pull/78) 已合并：`2e3df56f9d09c9982ac6f0291abe159ae510e45a`；exact head `8e266d1429aae081c04f298a3087725b32863034`，PR CI [46542419991](https://github.com/dghhjii/Project-Eden/actions/runs/46542419991) API 552 passed / 1 warning、Web / Windows success；合并后 main CI [46542738494](https://github.com/dghhjii/Project-Eden/actions/runs/46542738494) 三项 success。F3-B 两个切片均已完成，WorldState v13 / SQLite v3 不变。
- PR [#86](https://github.com/dghhjii/Project-Eden/pull/86) 已合并：`8f32386880ec47844a5defda17ad0d423c2172a8`；exact head `dd2687c1dd0e6deb34e3d45c495ce3e3835f6bc6`；PR CI [46553666215](https://github.com/dghhjii/Project-Eden/actions/runs/46553666215) API 568 passed / 1 warning、Web / Windows success；合并后 main CI [46553907477](https://github.com/dghhjii/Project-Eden/actions/runs/46553907477) 三项全部 success。
- PR [#89](https://github.com/dghhjii/Project-Eden/pull/89) 已合并：`944ecb5a7d49a0b52eceb13fb1d06c5e5ee1f47b`；exact head `f130b598b26ffc26cfedd8fbb0a58dc5d03caaa6`；compare 3 ahead / 0 behind，仅修改 `state_transition.py` 与 `test_state_engine.py`；PR CI [46555232155](https://github.com/dghhjii/Project-Eden/actions/runs/46555232155) 与合并后 main CI [46555467875](https://github.com/dghhjii/Project-Eden/actions/runs/46555467875) 均为 API 572 passed / 1 warning、Web / Windows success。
- PR [#91](https://github.com/dghhjii/Project-Eden/pull/91) 已合并：`add73a8882d560b604e67104b5645edfd78e7e13`；exact head `11665e71ad667912cc81dcea88da9a8e5b21466f`；compare 3 ahead / 0 behind，仅修改 `state_transition.py` 与 `test_state_engine.py`；PR CI [46556710116](https://github.com/dghhjii/Project-Eden/actions/runs/46556710116) 与合并后 main CI [46556937953](https://github.com/dghhjii/Project-Eden/actions/runs/46556937953) 均为 API 580 passed / 1 warning、Web / Windows success。
- PR [#93](https://github.com/dghhjii/Project-Eden/pull/93) 已合并：`214f7cd42b1c4264e6289c6fa2bab20ff36f0a1f`；exact head `8e3ec184ad17b867ea9dd9a2b2635bca402fed6d`；compare 3 ahead / 0 behind，仅修改 `state_transition.py` 与 `test_state_engine.py`；PR CI [46557966285](https://github.com/dghhjii/Project-Eden/actions/runs/46557966285) 与合并后 main CI [46558187301](https://github.com/dghhjii/Project-Eden/actions/runs/46558187301) 均为 API 584 passed / 1 warning、Web / Windows success。
- PR [#95](https://github.com/dghhjii/Project-Eden/pull/95) 已合并：`15a20fdeb4a08782eb1ebe46aa6f6e07393d46c8`；exact head `96b06e3b4c8977b97ab084083bb1d11494ba43da`；compare 2 ahead / 0 behind，仅修改 `state_transition.py` 与 `test_state_engine.py`；PR CI [46558805233](https://github.com/dghhjii/Project-Eden/actions/runs/46558805233) 与合并后 main CI [46559132948](https://github.com/dghhjii/Project-Eden/actions/runs/46559132948) 均为 API 588 passed / 1 warning、Web / Windows success。
- PR [#96](https://github.com/dghhjii/Project-Eden/pull/96) 文档交接已合并：merge/main `c9c19d07e018d9a77f8e119dd4b7b80e574899b5`；exact head `6b20e96e05534c1494cfb5acbf0f3fdabea6c66f`；compare 4 ahead / 0 behind，仅更新四份交接文档；PR CI `46559823960` 与合并后 main CI `46560071337` 的 API / Web / Windows 均成功。
- PR [#97](https://github.com/dghhjii/Project-Eden/pull/97)（evidence-only duplicate-ID variant）已关闭，未合并；exact head `eafb35a7f78357972c565a76207af2dbb18269e5`。该方案被 PR #98 的状态转移入口 fail-closed 预检取代，避免保留两套重复 ID 处理策略。
- PR [#98](https://github.com/dghhjii/Project-Eden/pull/98) 已合并：merge/main `9b8e699245b69ebfc03a145683dbcc282d9489d0`；exact head `f499e5635e160fd2baaf02dbbb4ec55cd76fbf2c`；base `c9c19d07e018d9a77f8e119dd4b7b80e574899b5`；compare 2 ahead / 0 behind，仅修改 `apps/api/app/services/state_transition.py` 与 `apps/api/tests/test_state_engine.py`；PR CI `46560475029` 与合并后 main CI `46560640214` 均为 API 589 passed / 1 warning、Web / Windows success。
- PR [#99](https://github.com/dghhjii/Project-Eden/pull/99) 文档交接已合并：merge/main `16855f07bae5780c7d4c545a6ac3461f1c0d9393`；exact head `63b8aaf2e7a41c73f26c5d04a0f69ebe1280dbd8`；compare 1 ahead / 0 behind，仅更新四份交接文档；PR CI `46561414469` 与合并后 main CI `46561640924` 的 API / Web / Windows 均成功。
- PR [#100](https://github.com/dghhjii/Project-Eden/pull/100) 已合并：merge/main `7723a344fbbade8c3323520effa9dc44cc4a00e1`；exact head `4b8936592f4dbfaf4f7010a16b8a7856ee1621a5`；base `16855f07bae5780c7d4c545a6ac3461f1c0d9393`；compare 2 ahead / 0 behind，仅修改 `apps/api/app/services/state_transition.py` 与 `apps/api/tests/test_state_engine.py`；PR CI `46561949975` 与合并后 main CI `46562141301` 均为 API 593 passed / 1 warning、Web / Windows success。
- PR [#101](https://github.com/dghhjii/Project-Eden/pull/101) 文档交接已合并：merge/main `5932197cf8ad0c7c9451e3d538b4a3a37218ace0`；exact head `6877683724fe00b0203d6d0d79c1dd7890552557`；compare 1 ahead / 0 behind，仅更新四份交接文档；PR CI `46562593814` 与合并后 main CI `46562805484` 的 API / Web / Windows 均成功。
- PR [#102](https://github.com/dghhjii/Project-Eden/pull/102) 已合并：merge/main `90463d83333d5a61b0954c52873fed46f0fa28d3`；exact head `b2d38f38dd3db0bf1d833efb5eb5457620dc6d71`；base `5932197cf8ad0c7c9451e3d538b4a3a37218ace0`；compare 2 ahead / 0 behind，仅修改 `apps/api/app/services/state_transition.py` 与 `apps/api/tests/test_state_engine.py`；PR CI `46563148749` 与合并后 main CI `46563370838` 均为 API 597 passed / 1 warning、Web / Windows success。
- 本切片门槛：真实 actor action 与同一容量、saved/ephemeral 玩家/NPC 竞争胜负和实际奖励、来源/回合/权限/重复/伪造拒绝，旧配置兼容、409/原子回滚、单时钟单社会调度、精确 PR/main CI。

## 2026-12-01 — F3-B trusted event action references (PR #78)

- F3-B 第二切片把可信 ActionRequest 的 actor / targets / action ID 写入后端验收的事件；只在 ActionExecutor 接受且 facade 通过候选状态范围校验后绑定。玩家 RulePackage、派系、NPC 互动、NPC 计划步骤均有回归；玩家兼容路径不经过 NPC handler，不生成虚构 action ID。
- 日程派生事件只标记 WorldBible 定义的人物 actor；旅行抵达 actor 取自已接受的 NPCTravelRecord，source_action_id 仅从 actor、turn、event/action ID 匹配的类型化出发事件继承。模型故事事件和旧 v12 记录不从 participant / known_by / summary / 迁移字段推断角色。
- 不修改事件接受顺序、caused_by_event_ids、knowledge scope、记忆 / 关系副作用、事务、SQLite v3 或 WorldState v13；F3-C 保持独立。新增 player / faction / NPC / derived / legacy 回归测试。
- PR #78 最终精确 head `8e266d1429aae081c04f298a3087725b32863034` 的 PR CI [46542419991](https://github.com/dghhjii/Project-Eden/actions/runs/46542419991) API 552 passed / 1 warning、Web / Windows success；main CI [46542738494](https://github.com/dghhjii/Project-Eden/actions/runs/46542738494) 三项全部成功。

## 2026-12-01 — F3-B trusted event action references merged

- PR #78 merged as `2e3df56f9d09c9982ac6f0291abe159ae510e45a`; exact head `8e266d1429aae081c04f298a3087725b32863034`.
- Exact-head PR CI 46542419991 and post-merge main CI 46542738494 both passed API 552 / 1 warning, Web success, Windows success.
- Trusted ActionRequest actor / target / source action binding now covers player RulePackage, faction, NPC interaction and NPC plan actions. Protagonist compatibility, schedule and travel-derived event roles are bounded by canonical data. Legacy / model-authored story events are not promoted from participant / known-by / summary fields.
- F3-B is complete for this roadmap. Next is F3-C; event acceptance unification, causal and knowledge-scope changes were not included in #78.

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
- WorldState v11 / v12 → v13 迁移已覆盖旧字段保留、幂等读取和备份 / 恢复测试；SQLite schema 保持 v3。
- F3-A 已将兼容状态转移实现提取至 `StateTransitionService.apply_legacy_delta`，`state_engine.apply_state_delta` 保留兼容 facade；最终 typed TransitionCommand / Result 和更细粒度领域拆分尚未完成。

## GitHub 依赖与分支注意事项

- PR #45：原 F1 状态修正文档 PR，已由 PR #46 完整包含并关闭（superseded）。
- PR #46：F2.1 ActionRequest / ActionProposal 契约，已合并至 main；merge commit `1b6b942d4434b2930d710dee75bbbca19c56a9d1`。
- PR #47：F2.2 Legacy Action Adapters，已合并；merge commit `b6ee4751f041ceb4de352b2c5007c91b4507245e`。
- PR #49：F2.3-A Validation Context，已合并；merge commit `010b80d0ab333a0029ba00fc811a33c94d59af4b`。
- PR #51：F2.3-B Request / Reference / Actor validation，已合并；merge commit `0d49833dcc2513fe3bec2688fc5b62562e0a64d1`。
- PR #53：F2.3-C Presence / Knowledge / Evidence validation，已合并；merge commit `6111c5478636d1248cc6f9068549321ff223e1df`。
- PR #55：F2.3-D Payload-specific validators，已合并；merge commit `d20233abc43ac9d52ad93d7d6ffa49147af33b5d`。
- PR #59：F2.3-E Five-genre regression matrix，已合并；merge commit `72534e8ded79c1b04d1c0396a3da22ece1912462`。
- F2.2 开发分支 `feature/f2-2-legacy-action-adapters` 保留原始堆叠历史；PR #47 retarget main 后经 CI 验收合并。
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

## 历史下一任务记录（F2.4-E，已完成）

此处保留旧的 F2.4-E 任务说明作为历史记录；当前执行状态和下一项任务以本文顶部“当前快照”及末尾最新日期记录为准。F2.4-E 已完成并合并，后续已按依赖顺序进入 F3。
## 未验证事项

- F1.3 的通用关系 / 资源模型目前只做只读兼容投影，尚未接入统一 Action 生命周期或独立持久化；这是既定阶段边界，不代表 PR 未合并。
- SessionRuntimeMetadata / UsageLedger 独立数据库持久化迁移尚未实施。
- 真实 DeepSeek / JEV API 连通性、模型权限、缓存命中和真实账单未验证。
- 真实多题材长回合游戏尚未完成端到端验收。
- 正式视觉资产尚未完善。

## 当前聊天窗口启动步骤

1. 读取仓库根目录 `AGENTS.md`，核验 `main` 的最新 SHA，并读取 `PROJECT_MASTER_PLAN.md`、本文件、`ROADMAP.md`、`FOUNDATION_CONTRACTS.md`、`WORLD_STATE_ENGINE.md` 和可用的 F2–F4 蓝图细则。
2. 当前实现基线为 PR #124 merge SHA `679f5dc64db8bae87c0f91b4db77b52297f8bd4d`；PR #124 exact head `fb42396a32949fc3c7f27a88e5187a25c8944c81`，base `4068758aaee90df47fa2a7d3b26509855a9846f3`，compare 10 ahead / 0 behind；PR CI `46574711141` 与合并后 main CI `46574942709` 的 API / Web / Windows 均成功（API 623 passed / 1 warning）。
3. 当前代码切片：`reconcile_rejected_story_event_claims` 将 accepted identity 从 event_type + summary 收紧为 event_type + exact summary + raw `location_id` + unordered participant-character set。不同地点或参与者集合的同摘要历史事件不得授权当前提议。
4. 始终留在 Chat 聊天模式，不切换 Work；保持依赖顺序，不重做 F3-B，不提前扩大玩法、真实模型验收或正式美术。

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

F2.2 adapter work is recorded below and PR #47 has since been retargeted to main; continue F2.3 only after #47 merges.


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
- F2.1 branch head before merge: `454a100cb279b35b5dbcf58a6102bbf434af692d`; PR #46 merged to main at `1b6b942d4434b2930d710dee75bbbca19c56a9d1`.
- F2.2 branch: `feature/f2-2-legacy-action-adapters`, original parent is F2.1 head; PR #47 retargeted to main after #46 merged.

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
- PR [#47](https://github.com/dghhjii/Project-Eden/pull/47) remains Draft / Open, retargeted to main after #46 merged. Latest branch CI [46383921602](https://github.com/dghhjii/Project-Eden/actions/runs/46383921602): API 241 passed / 1 warning; Web and Windows jobs passed. Retargeted PR CI and post-merge main CI are being checked.

### Next task

F2.3 — design and implement the shared action precondition validator against authoritative WorldState, retaining specialized business validators and keeping execution / settlement integration out of scope until separately reviewed.


## 2026-11-30 — F2 dependency integration (in progress)

- User explicitly authorized autonomous, ordered review and merging of PRs #46 → #47 → #49 → #51 → #53 → #55 → #59 → #61, provided each passes project review and CI gates.
- PR #46 / F2.1 reviewed: no submitted reviews or inline comments; no merge conflict; 9 expected files; branch head `454a100cb279b35b5dbcf58a6102bbf434af692d`; API 222 passed / 1 warning, Web typecheck / build passed, Windows launcher / SQLite persistence passed (PR workflow [46379632395](https://github.com/dghhjii/Project-Eden/actions/runs/46379632395)). Merged using merge commit `1b6b942d4434b2930d710dee75bbbca19c56a9d1`.
- Post-merge main workflow [46425663038](https://github.com/dghhjii/Project-Eden/actions/runs/46425663038) completed successfully: API, Web and Windows jobs all passed.
- PR #47 / F2.2 reviewed: no submitted reviews or inline comments; 8 expected files, only adapter/domain contract/tests/docs; no WorldState / SQLite / save / execution-path mutation. Latest retargeted PR workflow [46426100004](https://github.com/dghhjii/Project-Eden/actions/runs/46426100004) passed all 3 jobs on head `79922f92daa83aec1e321ea960dc8cb2f347ed22`, API 241 passed / 1 warning; post-merge main workflow [46426539706](https://github.com/dghhjii/Project-Eden/actions/runs/46426539706) passed all 3 jobs. PR #47 merged with merge commit `b6ee4751f041ceb4de352b2c5007c91b4507245e`.
- GitHub branch-protection read returned 403 Resource not accessible by integration; no claim is made about protected-branch settings. Repo metadata confirms merge commits are allowed; historical F1 integration used merge commits.
- Next: wait for #46 post-merge main CI and #47 retargeted PR checks; then merge #47 with merge commit, run post-merge main CI, and continue #49 in order. No PR is merged out of dependency order.

## 2026-11-30 — F2.3-A validation context

- Task: **F2.3-A — define the shared action validation context, issue/result contracts, and read-only context builder**.
- Implementation branch: `feature/f2-3-a-validation-context`; originally stacked on F2.2, retargeted to main after F2.2 merged.
- PR: [#49](https://github.com/dghhjii/Project-Eden/pull/49), merged; final PR head `55d2ce59277436712dfc7ca27252f3e03ac0dd32`; merge commit `010b80d0ab333a0029ba00fc811a33c94d59af4b`.
- Added `apps/api/app/services/action_preconditions.py`: detached WorldDefinition / WorldState snapshots, shared legacy + extension EntityCatalog projection, read-only lookup maps, event / entity / character / faction / location indexes, protagonist-name match collection, and serializable issue/result contracts with derived validity.
- Added `apps/api/tests/test_action_preconditions.py`: entity/index coverage, caller-input non-mutation, read-only map behavior, duplicate event rejection, invalid extension-state reference rejection, ambiguous protagonist preservation, and result serialization.
- No ActionRequest / ActionProposal wire format, WorldState / SQLite schema, runtime execution, cost/effect, event, API route, JEV, frontend, provider, or visual-system changes.
- Commits: test-first `06f86939ad8962166b089ae76370cc4a835d83e0`; implementation `3edbd57793845dc1380d80c4a13681019985b6bb`.
- Original exact-head PR CI [46396725198](https://github.com/dghhjii/Project-Eden/actions/runs/46396725198) passed: API 247 passed / 1 warning; Web typecheck / build passed; Windows launcher / persistence passed.
- After retarget, the handoff conflict was resolved by a non-force two-parent merge commit. Latest PR workflow [46427357444](https://github.com/dghhjii/Project-Eden/actions/runs/46427357444) passed on final PR head `55d2ce59277436712dfc7ca27252f3e03ac0dd32`: API 247 passed / 1 warning; Web typecheck / build and Windows launcher / persistence passed.
- Post-merge main CI is recorded in workflow [46427744849](https://github.com/dghhjii/Project-Eden/actions/runs/46427744849); verify all three jobs before accepting the next dependent PR.

## 2026-11-30 — F2.3-B request / reference / actor validation

- Task: **F2.3-B — request correlation, EntityCatalog reference checks, trusted source and actor-role binding**.
- Implementation branch: `feature/f2-3-b-reference-identity-validation`, originally based on F2.3-A; PR #51 retargeted to main after PR #49 merged.
- Draft PR: [#51](https://github.com/dghhjii/Project-Eden/pull/51), retargeted to `main`; depends on merged F2.3-A PR #49, F2.2 PR #47 and F2.1 PR #46.
- Production implementation remains in `apps/api/app/services/action_preconditions.py`; tests remain in `apps/api/tests/test_action_preconditions.py`.
- Implemented current WorldState schema / expected-turn guards; proposal-to-request correlation via `ActionProposal.validate_for_request()`; entity resolution for actor, targets, participants and locations; evidence event existence; unique protagonist binding; non-player NPC actor; faction / organization group actor; reserved `system:runtime` actor.
- Issues use stable codes and deterministic order; duplicate issues are deduplicated. Presence, evidence future-time / knowledge ownership, permission and payload-specific validators remain later F2.3 tasks.
- Test-first commit: `88cb51292e51eb157af266d498a91d8a11e68aca`. Implementation / correction commits: `5caba3eeb9789b5ae431e0a4ae0aad9fe2f3870d`, `e7f10b31f6981cda44dc87f43eafb1e3bff8f0ee`, `cab3dcd74b3d27ee156528f31c8f587048b9e440`, `14fa010292f4c7f6cc40d0c953c7416413563ac0`, organization actor test `0ec2c6e0ff813b8590dfc42385332d3d4e7b5604`.
- Validation: temporary CI-only PR #52 was closed without merging after final workflow [46398177606](https://github.com/dghhjii/Project-Eden/actions/runs/46398177606) completed successfully on the exact latest source head `0ec2c6e0ff813b8590dfc42385332d3d4e7b5604`. API: **261 passed, 1 warning**; Web typecheck / production build passed; Windows launcher, PowerShell 5.1 safety, local startup, SQLite autosave, backup / restore, restart recovery and shutdown passed. Earlier workflow [46397602578](https://github.com/dghhjii/Project-Eden/actions/runs/46397602578) passed the preceding source head with 260 API tests; the final run adds explicit coverage for extension-organization actors.
- Earlier F2.3-B CI run [46397244610](https://github.com/dghhjii/Project-Eden/actions/runs/46397244610) exposed two negative-test fixture errors (actor duplicated as target). Fixtures were corrected; the subsequent run and final latest-head run passed. A duplicate actor-unresolved issue path was also removed and covered by an explicit deduplication assertion.
- F2.3-A PR [#49](https://github.com/dghhjii/Project-Eden/pull/49) is merged into main at `010b80d0ab333a0029ba00fc811a33c94d59af4b`; final PR CI [46427357444](https://github.com/dghhjii/Project-Eden/actions/runs/46427357444) passed all three jobs (API 247 passed / 1 warning; Web and Windows passed).
- Temporary validation PRs #50, #52 and #54 are closed and unmerged. PRs #46, #47, #49 and #51 are merged in order. PR #48 remains a separate documentation-only Draft / Open PR and is not part of the user's requested integration chain. PR #53 remains open pending retargeted CI.
- No WorldState / SQLite schema, ActionRequest / ActionProposal wire format, main.py, JEV, frontend, execution, cost/effect, event, provider or visual-system changes were made.
- Next task: **F2.3-C — location semantics, NPC presence, knowledge and evidence ownership / future-event checks**, reusing `resolve_npc_presence()` and the existing WorldState evidence fields. Preserve the blueprint's action-specific presence semantics; do not introduce generic same-location rules.


## 2026-11-30 — F2.3-C location, presence, knowledge and evidence validation

- Task: **F2.3-C — action-specific location semantics, NPC presence, knowledge and evidence ownership / future-event checks**.
- Implementation branch: `feature/f2-3-c-location-presence-knowledge`, originally stacked on F2.3-B; PR #53 retargeted to main after PR #51 merged.
- Draft PR: [#53](https://github.com/dghhjii/Project-Eden/pull/53), retargeted to `main`; depends on merged PR #51, #49, #47 and #46.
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
- Temporary validation PR #54 is closed and unmerged. PR #53 is merged into main. PR #48 remains a separate documentation-only PR and is not part of the requested chain.
- No ActionRequest / ActionProposal wire format, WorldState / SQLite schema, main.py, JEV, frontend, event / memory writes, execution, settlement, provider or visual-system code changed.
- Next task: **F2.3-D — payload-specific validator entry points** for RulePackage, NPC plan step, NPC interaction and group operation. Reuse existing domain checks; do not duplicate resource settlement or alter execution paths.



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
- Implementation branch: `feature/f2-3-d-payload-specific-validators`; PR [#55](https://github.com/dghhjii/Project-Eden/pull/55) is merged into main at `d20233abc43ac9d52ad93d7d6ffa49147af33b5d`. Temporary CI-only comparison PRs #56 / #57 / #58 were closed unmerged. F2.1 through F2.3-C prerequisites were merged before #55.
- Initial CI exposed test fixture / assertion issues; all were corrected. Final retargeted PR workflow [46429833453](https://github.com/dghhjii/Project-Eden/actions/runs/46429833453) passed all three jobs on `a10e702997da435cafbc58c951554292c25e7cba`: API **299 passed, 1 warning**; Web typecheck / production build and Windows launcher / persistence passed.
- Next: **F2.3-E — five-genre matrix, negative cases and read-only / no-mutation regression**; PR #59 is the active dependent PR.


## 2026-11-30 — F2.3-E five-genre / negative / purity regression

- Implementation branch: `feature/f2-3-e-five-genre-validation`.
- Base: F2.3-D branch `feature/f2-3-d-payload-specific-validators`; PR #59 has now been retargeted to `main` after PR #55 merged.
- Test implementation commit: `8d2533f5115c477d1a01d2f3cf494b821e16b814`; exact fully validated source / test head: `6d47ec734d263c36b33658f980f29061dc5ec9e9` (the difference consists only of documentation commits).
- Changed code file: `apps/api/tests/test_action_preconditions.py` only. No production code, wire contract, WorldState, SQLite, save format, StateEngine execution, frontend, JEV or provider path changed.
- Added a five-setting matrix for fantasy, science fiction, modern, campus / romance and survival worlds. The matrix exercises valid RulePackage, NPC plan-step, NPC interaction and group-operation payloads: 20 positive cases.
- Added the same five-setting × four-payload matrix for unknown actors: 20 negative cases with stable issue-code and serialized-result comparisons.
- Added five-setting shared-boundary negatives for source, target, participant, location, knowledge, evidence and rule_version: 35 cases. Added five-setting unknown-evidence and wrong-rule-version coverage: 5 parameterized cases, each checking both missing evidence and an incorrect rule version.
- The positive matrix checks deterministic serialized output and exact no-mutation of caller-owned WorldDefinition / WorldState plus the detached validation snapshot. The negative matrices check stable issue ordering and no mutation of caller-owned inputs.
- **Full validation passed** on exact source / test head `6d47ec734d263c36b33658f980f29061dc5ec9e9`: temporary validation PR #60 workflow [46414982572](https://github.com/dghhjii/Project-Eden/actions/runs/46414982572) completed successfully with all three jobs green. API: **379 passed, 1 warning**; Web typecheck and production build passed; Windows PowerShell 5.1 / safe process identity, local API and Web startup, SQLite autosave, backup / restore, restart recovery and shutdown passed. Temporary PR #60 was closed unmerged after validation. The canonical implementation PR #59 is merged into main at `72534e8ded79c1b04d1c0396a3da22ece1912462`; F2.3-D / PR #55 is merged.
- No production defect has yet been established; therefore no production code was changed.
- Latest retargeted PR workflow [46430645739](https://github.com/dghhjii/Project-Eden/actions/runs/46430645739) passed all three jobs on head `668f970095230233e3f05aca5e0421a16463d540`: API 379 passed / 1 warning; Web / Windows passed. PR #59 merge commit `72534e8ded79c1b04d1c0396a3da22ece1912462`.


## 2026-11-30 — F2.4-A unified execution result / minimal handler protocol (completed)

- Task: **F2.4-A — ActionExecutionResult and minimal Handler Protocol**.
- PR [#61](https://github.com/dghhjii/Project-Eden/pull/61) merged to main at `1be2ee5e4056093547f565bb1ee91f49031918f7`; merge parents are main `72534e8ded79c1b04d1c0396a3da22ece1912462` and tested PR head `67f0ce6cf1609bb72d84642354f525b672ca0407`.
- Latest exact-head CI [46433018274](https://github.com/dghhjii/Project-Eden/actions/runs/46433018274): API 391 passed / 1 warning; Web typecheck / production build passed; Windows launcher, PowerShell safety, startup, SQLite autosave, backup / restore, restart recovery and shutdown passed.
- Post-merge main workflow [46433880300](https://github.com/dghhjii/Project-Eden/actions/runs/46433880300) passed.
- Added `ActionExecutionResult`, `ActionExecutionContext` and `ActionHandler` Protocol; moved precondition result models into domain result contracts while preserving the service import path.
- No executor, StateEngine delegation, RulePackage settlement, event creation, SQLite / WorldState schema or save-format changes were included.

## 2026-11-30 — F2.4-B RulePackage handler hardening and final CI gate

- Task: **F2.4-B — establish the RulePackage handler and reuse the existing `execute_action()` interpreter**.
- Branch: `feature/f2-4-b-rulepackage-handler`, based on post-PR #61 main `1be2ee5e4056093547f565bb1ee91f49031918f7`.
- Active PR: [#63](https://github.com/dghhjii/Project-Eden/pull/63), Draft / Open, base `main`; current head `2ee90c7d5833ff429b0adc4667b2ef1fc7cb9d69`; compare is 11 commits ahead / 0 behind, GitHub reports mergeable.
- PR #62 is a superseded stacked variant on `feature/f2-4-a-execution-result-contract`; it is not the active branch and currently reports `mergeable=false`. Keep it open until #63 is accepted, then close it as superseded.
- New `apps/api/app/services/action_executor.py`: typed `ActionExecutor` dispatches by payload discriminator; `RulePackageActionHandler` is the only registered default handler. Other payload kinds fail closed as `handler_unavailable` until F2.4-C.
- Reuses `RulePackage`, `RuleActionRequest` and existing `execute_action()`; no new DSL or duplicate rule interpreter. Deterministic seed preserves the old StateEngine contract: world ID + expected turn + rule ID.
- Actor / target bind from trusted `ActionRequest`; RulePackage version and typed payload are checked. Same-location rules require authoritative `npc_presence_by_id` from the validation context; stale cached `WorldState.npc_presence` is cleared from the mechanics projection.
- Hardening commits `2ee90c7d5833ff429b0adc4667b2ef1fc7cb9d69` and `07f5e8c67e422a2388fef9859a01a260f90f2aad`:
  - Widened low-level actor / target storage-key bounds to 145, matching maximum `EntityRef.storage_key`.
  - Preserves the F2.2 legacy player-rule adapter contract: allows exactly one integer `importance` hint in the existing 1–5 range; rejects other / additional RulePackage v1 parameters and all extra participants. The hint remains metadata for downstream transition handling, not a RulePackage DSL input.
  - Preserves legacy RulePackage attribute initialization / invalid-value sanitization on a private candidate snapshot.
  - Enforces that handlers do not mutate the supplied context state and blocked results return an unchanged, independent candidate snapshot.
  - Added 7 focused regression tests for these boundaries, including the real legacy adapter → RulePackage handler path; the focused test module contains 20 test functions (before parameter expansion).
- Candidate state remains a private in-memory copy. Rule effects update only legacy character / faction `entity_attributes`; consumed time is returned separately. The handler does not advance world time, create events / memories, mutate the supplied snapshot, write SQLite, change WorldState schema / save format, or delegate / rewrite StateEngine.
- Historical validation on implementation head `112b4b4bd48f1d4d5191ff44c8880264581ac77d`: workflow [46435312095](https://github.com/dghhjii/Project-Eden/actions/runs/46435312095) passed all three jobs: API **404 passed / 1 warning**; Web typecheck / production build passed; Windows PowerShell 5.1 compatibility / safe process identity and local API + Web startup, SQLite autosave, backup / restore, restart recovery and shutdown passed. This is a valid pass for that earlier implementation head only.
- Exact latest-head CI is currently **not executed**. On the last checked PR head `07f5e8c67e422a2388fef9859a01a260f90f2aad`, push run [46442186883](https://github.com/dghhjii/Project-Eden/actions/runs/46442186883) and PR run [46442202621](https://github.com/dghhjii/Project-Eden/actions/runs/46442202621), including PR retry attempt 2, show all three jobs failing before runner allocation: `runner_id=0`, empty runner name, `steps=[]`, and no job logs. The earlier code-head runs [46439087712](https://github.com/dghhjii/Project-Eden/actions/runs/46439087712) / [46439101331](https://github.com/dghhjii/Project-Eden/actions/runs/46439101331) and documentation-only head runs [46439886083](https://github.com/dghhjii/Project-Eden/actions/runs/46439886083) / [46439899311](https://github.com/dghhjii/Project-Eden/actions/runs/46439899311) have the same result. The public GitHub Status page reported Actions operational and no incident on 2026-11-30; this evidence does not identify the account / repository-level cause. Do not label these as code-test failures or successes. Re-run the exact PR head after runner allocation is restored / account restrictions are resolved.
- No PR reviews or unresolved review threads were present at the last inspection. Merge only after all three exact-head jobs succeed.
- Next after F2.4-B: **F2.4-C — NPC / interaction / group handlers**, each delegating its existing specialized rules.

## 2026-11-30 — Billing blocker and independent F2.4-C preparation

- Main remains `1be2ee5e4056093547f565bb1ee91f49031918f7` (#61); #46/#47/#49/#51/#53/#55/#59/#61 integrated. #63 Draft/Open, base main; no unresolved review threads at inspection. During this session head advanced from `74def00c1804b689a275d8191aa9a22f86478d7a` to `1c58e9ecc605cbab535a7773bc4537298eb86d30`; commits `5a7dd724521fb01b00dec157ed143c3b4c8f3768` and `1c58e9ecc605cbab535a7773bc4537298eb86d30` correct the execution seed to expected_turn_index + 1 and test its parity. Both preserved.
- Old head PR run 46442844208 attempt 3 failed before runner allocation. New head [push run 46446183716](https://github.com/dghhjii/Project-Eden/actions/runs/46446183716) and [PR run 46446192262](https://github.com/dghhjii/Project-Eden/actions/runs/46446192262) all three jobs failure, runner_id=0, steps=[]; no tests executed. API check [141944190778](https://github.com/dghhjii/Project-Eden/actions/runs/46446183716/job/141944190778) independently verified as exact-head API check with one annotation. User supplied annotation text: “The job was not started because recent account payments have failed or your spending limit needs to be increased. Please check the Billing & plans section in your settings”. Connector rejects annotations endpoint; annotation wording is user-supplied evidence. Classify as ACCOUNT BILLING BLOCKER, not code-test failure; stop manual retries until account owner resolves payment/spending limits. User should review https://github.com/settings/billing and payment history / budgets. No settings or charges changed.
- Static corrections on this branch: test imports build_legacy_entity_catalog from app.compat.legacy_entities (actual definition); empty snapshot default energy expected 40 for NPC and faction (RulePackage default, not saved 30/25 from make_state). Only test code changed, plus these handoff docs; no production changes in this commit. New exact head requires full API/Web/Windows verification. Historical 404-pass applies only to 112b4b4; do not report as current.
- User clarified independent F2.4-C work may proceed before B merges, while B and C merge gates remain intact. The existing plan, interaction, group validators and legacy action paths are on main, so extraction of deterministic domain rules can proceed in a separate branch from main; integrated executor registration depends on B, may use a stacked branch later. No direct SQLite, no facade rewrite, no event or memory creation in new candidate helpers. Keep #62 open until #63 accepted.
- Extraction inventory: NPC plan step loop state_engine.py ~1340–1592 (owned plan, dependencies, progress, departure/travel, authoritative presence, event evidence); interaction ~457–556 (distinct co-present members, causal knowledge, deduplication; event/memory side effects deferred); faction/group ~569–835 (membership, evidence, resource bounds, both-sided trade conservation, influence/cohesion/relations). Use existing F2.3 validators and F2.2 adapters, maintain legacy semantics, preserve start-of-turn vs post-clock order. Group resource settlement validation is separable from event and persistence, suitable for the first independent extraction. Test both accepted/rejected resource deltas, no input mutation, exact legacy warnings, trade conservation and negative balances. Existing test_state_engine.py plan, interaction and faction/trade regressions remain required. Plan/travel event-linked fields and actual source-evidence subset must be audited before full candidate handler integration; do not fabricate accepted event IDs.
- Next: independent C resource-rule extraction and tests, while billing blocks hosted CI. Full C executor integration/merge remains gated by actual B contracts and verification; neither B nor C marked completed without evidence.

### F2.4-C independent group-resource extraction — implementation checkpoint

- Draft [PR #64](https://github.com/dghhjii/Project-Eden/pull/64), branch `feature/f2-4-c-group-resource-rules`, commit `982936fe8617dd7500a614cff6e728b72732203e`, from merged main, no dependency on B implementation.
- New `apps/api/app/services/group_resource_rules.py`: pure validation of actor/target resources, integer changes, bounds, bilateral conservation and non-trade restriction; preserves legacy messages. `state_engine.py` delegates only its existing validation block; acceptance/effects/event/memory code stays in place. New `apps/api/tests/test_group_resource_rules.py`.
- Actual local test: Python 3.13.5, pytest 9.0.2, PYTHONPATH=. python -m pytest -q tests/test_group_resource_rules.py => **14 passed in 0.08s**. Git blob SHA of local tested helper and test files matches uploaded bytes: 5a3476c303ec598ede85f5cde334da231d2f1618 / 53b3ea73bdd22df8bdd114de0843cf793bfbeab1.
- Limits: local isolated source only, no full private repo checkout, no Windows PowerShell runner. Existing faction/trade integration tests, full API pytest, Web build and Windows remain pending. #63 fixture corrections also not executed. Billing restriction still applies; no further manual CI retry. Push/PR events may automatically create workflows; do not modify workflow triggers or billing settings to avoid them.
- Next: independent NPC/interaction extraction after evidence/accepted-event boundary audit, or resume exact-head B/C validation when billing restored. C is partial, neither PR merged.

## 2026-11-30 — F2.4-B accepted; F2.4-C settlement extraction continues

- Main baseline `1595163a6b8b6159e9d00da6b983dc4ddc8a65d2`: PR #63 merged with merge commit; superseded #62 closed. Exact head dc7607fc5c2fa2594159342b8b3b95c724aaaec2 passed [CI 46447345084 attempt 2](https://github.com/dghhjii/Project-Eden/actions/runs/46447345084): API 411 passed / 1 warning, Web and Windows passed. Repository visibility changed to public at user's direction; runner allocation recovered. Merge review found no outstanding review threads and branch was 19 ahead / 0 behind. Post-merge main CI was running at inspection.
- Active F2.4-C PR #64 branch `feature/f2-4-c-group-resource-rules`: preserve original resource extraction head `982936fe8617dd7500a614cff6e728b72732203e` and integrate merged B baseline without force-push. Add pure `group_settlement_rules.calculate_group_social_values` for influence/cohesion/relation bounds and missing-target rejection; legacy StateEngine delegates numeric calculation only. Keep resource application, accepted-event evidence, relation-record creation, memory, and timestamps at original acceptance point. Add 12 focused parametrized cases, including exact boundaries and legacy warning order, in `tests/test_group_settlement_rules.py`.
- Original #64 pure resource tests: 14 passed in isolated Python environment as recorded earlier. New integrated head tests not yet run at time of commit; required full API, Web, Windows CI and review. No C handler registration, facade delegation, schema or persistence change. Do not mark C complete.
- Next: validate integrated #64; then implement the typed group handler over extracted numeric rules with authoritative evidence checks and explicit candidate/accepted-event boundary; audit plan and interaction paths before registering them.

## 2026-11-30 — F2.4-C typed group handler checkpoint

- #63 merged at 1595163a6b8b6159e9d00da6b983dc4ddc8a65d2; exact head dc7607fc5c2fa2594159342b8b3b95c724aaaec2 CI 46447345084 attempt 2 passed API/Web/Windows; #62 closed unmerged. Main workflow 46451432284 all three passed. Billing blocker is historical, no current account changes.
- #64 exact head 6797fcfa87b74ead2007724128d362491526f45d CI 46451779668 **437 passed, 1 warning**; Web/Windows success. Review and dependency checks satisfied. Merged to main at `444fc6e7b22d22cb757a23026169ec52e4fa38f8`.
- Branch `feature/f2-4-c-group-operation-handler`: action_executor.py registers group_operation with shared preconditions, explicit source evidence and bounded typed parameters; applies resource/social values via existing pure helpers. legacy_actions.py preserves selected source_event_id; test_legacy_actions.py updates expected metadata. Label classification extracted unchanged into group_settlement_rules.py and reused by legacy state_engine.py. New test_group_operation_handler.py covers actual adapter pipeline, trade conservation, deterministic replay, strict parameters, ambiguous source, rollback, candidate isolation and no event/time mutation.
- No authoritative events, memories, time stamps, SQLite, schema or provider changes. Existing per-turn dedup and accepted event linkage remain in legacy facade until F2.4-D/F3. Local full checkout unavailable (DNS blocked); new code/tests pending exact-head CI. C incomplete; next exact-head validation then NPC plan/interaction.

## 2026-11-30 — F2.4-C NPC plan handler checkpoint

- #65 exact head d60339c4d842c8421a1f13b51a87f2607dc5e440 passed [CI 46453780771](https://github.com/dghhjii/Project-Eden/actions/runs/46453780771): API 445 passed / 1 warning; Web/Windows success, real runner steps. Review threads empty, 1 ahead / 0 behind; main unprotected, rulesets empty. Marked ready and merged at `0c56e1be17b5c207fe1b21c959fd5d4c3d1abe65`. No active billing blocker.
- New branch `feature/f2-4-c-npc-plan-handler`: action_executor registers NpcPlanStepHandler. New npc_plan_rules.py shares legacy step progress/completion and departure effects, with legacy state_engine assigning existing accepted metadata at original acceptance point. Legacy adapter preserves selected source_event_id. Handler rechecks trusted preconditions, selected source, summary, parameter constraints and actual step location, applies candidate progress or unaccepted journey; no authoritative time advancement, accepted events, memories, SQLite or schema changes. Test module covers real adapter/validator pipeline, deterministic isolated progress, completion, travel, dependency, evidence, invalid location, active journey and rollback.
- Limits: candidate journey capacity 100 fails closed rather than bypass schema; legacy acceptance compaction equivalence remains for D/E. Deduplication, event IDs, departure metadata, accepted timestamps and arrival effects remain legacy/F3 responsibilities. New code not yet tested on exact head at commit time. Next: validate and merge this slice, then interaction handler. F2.4-C still partial.

## F2.4-C interaction integration checkpoint

- #66 exact head c707d62ca18675a36916bec913f28b04dc8cbc82 PR CI 46454977718 API 457 passed / 1 warning, Web/Windows success; no unresolved reviews or ruleset, merged at `8674ad6ab437a20d61d61b12721cdc56ae311f77`. #67 standalone head 5310217eb7893eeb134f80a99771c325a426df92 passed three checks on old baseline, not sufficient for integration.
- #67 branch `feature/f2-4-c-npc-interaction-handler` integrates #66 main without rewriting history. Default executor registers all four kinds. Legacy adapter retains exact selected ordered causes in bounded InteractionActionPayload.caused_by_event_ids, never authorizes causes beyond request.evidence_event_ids. Shared validation rejects invalid/duplicate/untrusted causes even for forged green handler inputs. New regression covers optional empty selection, multi-evidence subsets, invalid wire data, strict shared knowledge and protagonist authoritative location; old unavailable-handler test uses explicit empty registry. No WorldState/save schema change, accepted effects or event creation.
- F2.3 knowledge policy (all authorized evidence known to both actual NPC interaction participants) remains stricter than legacy any-participant causal filtering; protagonist current_location authoritative vs legacy schedule-only. D/E must audit parity, not silently weaken authorization. Exact-head CI pending. Next merge only after complete validation; then F2.4-D player rule facade slice.

## F2.4-D player rule facade delegation checkpoint

- #67 integrated exact head 692f3ba5edee84cda38abca6b430cd9103ac8e38 passed PR CI 46457279636 and push CI 46457263426: API 489 passed / 1 warning, Web and Windows success. No review threads/submissions, 2 ahead/0 behind. Ready and merged at `432071edd5071b1d9571b2875a8321e9b1e1282c`. F2.4-C four typed handlers merged. Main post-merge CI 46457641517 API/Web success, Windows running at inspection.
- Branch `feature/f2-4-d-player-rule-facade`: state_engine player rule loop delegates actual settlement through legacy adapter, shared preconditions and ActionExecutor, applies only candidate entity_attributes. Legacy event IDs, duplicate prevention, outcome labels, witness memories and max action elapsed remain at original acceptance points. Remove duplicate mechanics projection/store/direct execute_action from state_engine. Handler supports explicit trusted legacy execution turn for seed parity, default remains expected_turn_index+1. No model-provided seed, schema or persistence change.
- Tests: real facade spy checks delegation for sequential actions, success/failure costs, blocked no effects, existing event IDs, elapsed max, input immutability; explicit legacy turn seed replay; stale presence fails closed. Existing rule/legacy tests required. Stricter shared preconditions reject stale cached presence and ambiguous protagonist; document as intentional authority boundary, not claim exact legacy parity for invalid input. Remaining group/plan/interaction paths and all D/E acceptance pending. Exact-head new CI not yet executed at commit time.
- Initial #68 push head 4a4a24ab8284f2759b85fff14015edbec68d229f CI 46458102658 API failed at pytest collection: test_domain_entities.py imported removed StateEngine private projection helper. Retain the regression and redirect it to the actual executor projection helper. No test deleted. New exact head requires all three checks. #67 post-merge main workflow 46457641517 all three passed.
- Second #68 head 7b5b3dad6f28f42322d4c64a46b627c5c0166a32 API 491 passed / 1 failed: new fixture violated StateDelta.rule_actions max_length=1. Revised regression to exercise success, failure and blocked across three consecutive turns, preserving the one-player-rule-action-per-turn contract, checking turn-specific IDs, time and input immutability. No production schema relaxation. Re-run exact-head CI.

## 2026-11-30 — F2.4-D player RulePackage facade accepted

- PR #68 exact head `f317120607ee954f95ab7a49fc44d8085226fa95`: PR workflow 46458743114 API **492 passed / 1 warning**, Web and Windows all success; push workflow 46458726915 also all success. No review submissions or unresolved review threads; 3 ahead / 0 behind, mergeable. User authorized merge after exact-head gate; Draft changed to Ready and merge-commit completed at `152a2290f5e7f18d3db4e0795e1ceb138d57818d`.
- Main post-merge workflow 46460524134 on exact main SHA: API, Web and Windows all completed/success. No schema, SQLite, provider or persistence changes. Player RulePackage path delegates through adapter → shared preconditions → ActionExecutor → private candidate; facade retains event IDs, accepted-event creation, witness memories and clock acceptance. Seed parity and one-rule-action-per-StateDelta limit are covered.
- PR #69 independent group-facade audit head `2a8ea80299b54df88add8fddd39948ddc2ee3576` passed API 491 / 1 warning, Web and Windows success in workflow 46459235541; no reviews or threads. It was 4 commits behind new main, so this branch is being integrated with #68 main via a two-parent merge commit without file overlap; new exact-head CI is required. Keep #69 Draft until revalidation and review.
- Current next task: group-action facade delegation. Preserve the external future-evidence gate. Only events accepted earlier in the same `apply_state_delta` invocation may be admitted through a narrowly scoped trusted same-turn evidence set. Keep legacy event/memory/time acceptance in facade; apply only candidate faction numeric fields and update/rebuild live indexes to avoid stale balances. Do not alter schema or allow SQLite writes in handlers.

## 2026-11-30 — F2.4-D group facade delegation implementation

- PR #69 exact head `2061e9b2f1c5afd6411bfd629976d9c633b51334` passed workflow 46461361428: API **494 passed / 1 warning**, Web and Windows success; no reviews/threads, 2 ahead / 0 behind. Ready and merge-commit merged at `f72107b88467985e0e7071eb9dde4bfd59925ab8`.
- New branch `feature/f2-4-d-group-facade`: shared context now has a default-empty trusted `accepted_same_turn_event_ids` scope plus exact `application_turn_index`; builder verifies each ID already exists in the detached snapshot and its turn exactly matches the application turn. Only the facade populates this scope from events newly appended since entry to this `apply_state_delta` call. Pre-existing future events remain rejected.
- Group facade now adapts canonical source aliases into a trusted request, validates and delegates numeric settlement to GroupOperationHandler, then accepts only faction states/relations from the detached candidate. Live indexed record identities are preserved; events, memories, causal links, last-event metadata and time remain in the facade. New executor-spy tests cover same-turn evidence subsets, candidate immutability, sequential balances and blocked-then-valid same-faction behavior. Exact-head CI pending; D not complete.
- Additional group parity hardening: GroupOperationHandler now matches legacy last-write-wins faction/relation indexes; relation-only action against a defined faction beyond the 50-state projection remains supported, while target resource transfer without an authoritative target balance is rejected. Added regressions. New exact head CI pending.


### 2026-12-01 — F2.4-D NPC plan merged; NPC interaction separated

- PR [#70](https://github.com/dghhjii/Project-Eden/pull/70) 组织行动 Facade 已合并：`d181b7de82fe80640a7f5d71d4684f3503390ea0`；合并后 main CI 三项成功。
- PR [#71](https://github.com/dghhjii/Project-Eden/pull/71) NPC 计划 Facade 已合并：`0bd77a8fb98ade560bf1fea03c63e5fa2c801cc6`；合并后 main CI API 504 passed / 1 warning，Web / Windows 成功。
- PR #71 合并前存在明确拆分提交 `revert(F2.4-D): split NPC interaction facade into next PR`；互动委派不属于 #71 的合并内容，单独在 PR [#72](https://github.com/dghhjii/Project-Eden/pull/72) 开发。
- PR #72 仅委派非主角 NPC 发起的互动；主角发起的互动保留玩家兼容路径。NPC 互动由后端解析 cause alias 为规范事件 ID，并以可信 evidence 交给 ActionExecutor；双方知情条件由共享前置校验再次验证。
- InteractionActionHandler 不得改变候选 WorldState；事件、因果、参与者知情范围、目击者记忆和回合元数据继续由 facade 接受。
- 同回合证据只允许本次 `apply_state_delta()` 中更早成功接纳、且 turn 精确匹配的事件；预先存在的未来事件始终拒绝。相关测试同时覆盖 player path 与 NPC path。
- PR #72 文档交接前代码 head API 510 passed / 1 warning，Web / Windows 全部成功；包含状态 / 路线 / 审计文档的新 head 必须重跑三项 CI。PR Open，等待用户审查；未合并。
- 下一项 F2.4-E：确定性重放、原子回滚、可信 seed 复现及跨题材旧 / 新行为等价；依赖 PR #72 审查和合并。


## 2026-12-01 — PR #72 protagonist presence hardening

- PR #72 remains Draft / Open on `feature/f2-4-d-npc-interaction-facade`; the previous code-and-documentation head `afee9dde168670abadae962950e6ca8c517b7133` passed API 510 passed / 1 warning, Web and Windows, but a final source review found that the legacy start-of-turn NPC presence map omitted a protagonist without an NPC schedule.
- The interaction facade now builds a local presence view: the unique protagonist is resolved from `WorldState.current_location_id`, replacing any schedule-derived entry for interaction actor / target / witness checks. This local view does not mutate global NPC presence or change group / plan presence semantics.
- Added regressions for protagonist-as-actor, protagonist-as-target, and protagonist-as-witness. The protagonist remains a player and is never sent to the NPC InteractionActionHandler.
- The protagonist player compatibility path retains its legacy causal-knowledge behavior; the strict F2.3 all-participant knowledge requirement remains asserted for non-protagonist NPC actions. Both paths keep the strict current-invocation / exact-turn evidence boundary.
- The new code-and-documentation head requires a fresh exact-head API / Web / Windows run before PR #72 can be marked ready or merged.


## 2026-12-01 — PR #72 merged; F2.4-E replay / atomicity started

- PR #72 merged at `111d2da82fd759f6532383c4c465769f9d4d8ef6`. Exact PR workflow [46478089734](https://github.com/dghhjii/Project-Eden/actions/runs/46478089734) passed API 513 passed / 1 warning, Web and Windows; post-merge main workflow [46478539646](https://github.com/dghhjii/Project-Eden/actions/runs/46478539646) passed all three jobs.
- F2.4-D is complete: player RulePackage, group operation, NPC plan and NPC interaction facades are all merged. Candidate snapshots remain non-persistent; events, memories, causal links and time remain facade-owned.
- F2.4-E PR [#73](https://github.com/dghhjii/Project-Eden/pull/73), branch `feature/f2-4-e-deterministic-replay-atomicity`, adds test coverage for deterministic ActionExecutor dispatch, private candidate snapshots, blocked-result rollback, RuleEngine seed replay / effect rollback, and StateEngine full-state replay.
- Cross-genre equivalence is tested by comparing the player RulePackage facade with the legacy RuleEngine result under the same trusted seed across fantasy, science-fiction, modern, campus/romance and survival settings.
- No production changes are planned unless these tests expose a concrete defect. Next Task ID will be read from the F2–F4 blueprint after F2.4-E passes.


## 2026-12-01 — F2.4-E merged / interaction compatibility replay supplement

- PR [#73](https://github.com/dghhjii/Project-Eden/pull/73) 已合并：`3e487c0d0f201f9101580bbc3c90eafcdf808f61`；exact head `8b11428de0d6cc209584758692c3f19968178ec9`，PR CI [46481863380](https://github.com/dghhjii/Project-Eden/actions/runs/46481863380) API 517 passed / 1 warning，Web / Windows success；main CI [46483022877](https://github.com/dghhjii/Project-Eden/actions/runs/46483022877) 三项 success。同 SHA 后续 run 46533524308 cancelled，不计为通过。
- F2.4-E 补充验收分支 `feature/f2-4-e-interaction-compatibility-replay`：测试提交 `223fd2275475e37bcd44d466b2d9b81f6d560f39`，仅扩展 `apps/api/tests/test_npc_interaction_facade_migration_audit.py` 和交接文档。12 个参数化用例明确比较主角兼容路径（任一参与者知情）与非主角 NPC 路径（双方知情），并验证双方均不知情、外部预存当回合及更远未来事件拒绝、完整快照及警告重放、输入不变、接受事件与记忆、拒绝无部分副作用。既有同调用精确 turn 证据测试保留。未改变生产代码。新 head CI 尚待验证；不得提前声明通过或合并。
- 蓝图下一任务 **F3-A**：渐进提取 StateTransitionService，保留 apply_state_delta facade；必须在本补充验收满足门禁后开始，不引入 schema / SQLite / provider 变动。


## 2026-12-01 — #74 accepted; legacy evidence turn boundary defect reproduction and fix

- PR [#74](https://github.com/dghhjii/Project-Eden/pull/74) 已合并至 main：`14b4f58cb2d5868688f1ab14c49fa7c6a1c8461c`；exact head `8832c1f9566feebde1326d297f48f63b940d4ea6`，PR CI [46533752117](https://github.com/dghhjii/Project-Eden/actions/runs/46533752117) API 529 passed / 1 warning，Web / Windows success；main CI [46534035142](https://github.com/dghhjii/Project-Eden/actions/runs/46534035142) 三项 success。主角任一参与者知情兼容规则与非主角 NPC 全参与者知情规则均有 12 个参数化重放用例。
- 独立 PR [#75](https://github.com/dghhjii/Project-Eden/pull/75)，Draft/Open，分支 `feature/f2-4-e-legacy-evidence-turn-boundary`：F2.4-E 发现并修复旧版直接 StateDelta 证据校验缺口。Test-only head `f1ea3690d77fc53b401098df4af71ea379de5833` 的 PR CI [46534576662](https://github.com/dghhjii/Project-Eden/actions/runs/46534576662) API 3 failed / 531 passed / 1 warning，三项失败均实际复现预存未来事件被保留为普通事件因果来源。修复提交 `e494370c75e05d8f23bc860941b7a95485a0fd21` 增加可信回合判断：初始存在的事件仅在 turn <= 输入权威 turn 时可作证据；本调用新接受事件必须 turn 精确匹配 application turn。普通事件只剔除无效因果引用，保留既有无效引用处理语义；计划状态 / 创建、记忆、目标、任务、NPC 关系直接来源不接受不可信未来事件。旧测试的真实历史事件夹具补齐权威 turn，不删除测试；保留四类 typed facade、主角知识差异、正常回合结算、schema / SQLite / provider 边界。最新 code+doc head 尚待完整 CI 验收，不声明已合并。
- 下一项 **F3-A**：#75 精确 head 三项成功、审查合并、main 验证后再渐进提取 StateTransitionService，保留 apply_state_delta 兼容 facade。F3-C 仍负责统一事件 ID / 因果、knowledge scope、接受后副作用及损坏快照中内部 travel/event ID 冲突等未覆盖边界，不把本修复视为 F3-C 完成。


## 2026-12-01 — F2.4-E accepted / F3-A extraction

- PR [#75](https://github.com/dghhjii/Project-Eden/pull/75) 已合并至 main：`b508923b2cdfca78808d2dc8c954efa2e1fe6f37`；exact head `cb29ddd6c75fa5ef09c599f9bde258dd04abd8ba`，PR CI [46534962384](https://github.com/dghhjii/Project-Eden/actions/runs/46534962384) API 534 passed / 1 warning、Web / Windows success；合并后 main CI [46535216244](https://github.com/dghhjii/Project-Eden/actions/runs/46535216244) 三项 success。F2.4-E 验收完成。
- 当前 F3-A：独立 PR [#76](https://github.com/dghhjii/Project-Eden/pull/76)，Draft / Open，分支 `feature/f3-a-state-transition-service`，代码提交 `a0b4ad53ba66ba3fd559d64cd4915b34a83360f7`。新增 `apps/api/app/services/state_transition.py`，StateTransitionService.apply_legacy_delta 持有原先完整的结算、事件接受与状态验证实现；`state_engine.apply_state_delta` 保留签名与 tuple 返回值并单次委派。机械移动校验：还原方法名称和类缩进后，原 2018 行结算函数逐字符一致。初始化和 fallback 保留在原模块，共用辅助函数和常量旧 import 路径兼容。没有新增候选状态提交入口、改变权限、规则、结算顺序、事件、因果、时间、记忆、schema 或 SQLite / provider 边界。
- 新增 `test_state_engine.py` 三个实际用例（一次委派及可信布尔参数传递；包含 / 不包含预存未来事件时的完整重放、一次成本/时间/事件/记忆效果、输入和返回快照隔离）。旧 F2.4-E 回归全部保留；最终 head 尚待 API/Web/Windows 三项 CI 与精确差异审查。此为 F3-A 兼容迁移切片，不宣称蓝图最终 typed TransitionCommand / TransitionResult 和统一事件接纳接口已实现。
- 下一项：#76 完整验收并合并，核对 main CI；随后 **F3-B**（WorldEventRecord 通用引用与 v12 → v13 迁移）；F3-C 负责事件/因果/knowledge scope、副作用与已识别的异常快照边界。


## 2026-12-01 — F3-B event reference migration first slice

- PR [#76](https://github.com/dghhjii/Project-Eden/pull/76) 已合并：`ab0c1ebaaf6db4045948bae5319b5c641d04361b`；exact head `6866b09c89682d2c91f307509474b56825336f35`，PR CI [46536472629](https://github.com/dghhjii/Project-Eden/actions/runs/46536472629) API 537 passed / 1 warning、Web / Windows success；main CI [46536751060](https://github.com/dghhjii/Project-Eden/actions/runs/46536751060) 三项 success。F3-A 兼容迁移切片验收完成；最终 typed TransitionCommand/Result 仍未实现。
- F3-B 第一切片 PR [#77](https://github.com/dghhjii/Project-Eden/pull/77) 已合并：`7c3dd0bee16993b57bf33fbfb2cabd38481a50cf`；exact head `b4a4569e18a4ae44cf46f64dfc683f9c1b39ebe0`，PR CI [46537842466](https://github.com/dghhjii/Project-Eden/actions/runs/46537842466) API 547 passed / 1 warning、Web / Windows success；main CI [46538106916](https://github.com/dghhjii/Project-Eden/actions/runs/46538106916) API / Web / Windows 三项 success。
- F3-B 第二切片 PR [#78](https://github.com/dghhjii/Project-Eden/pull/78) 已合并：`2e3df56f9d09c9982ac6f0291abe159ae510e45a`；exact head `8e266d1429aae081c04f298a3087725b32863034`，PR CI [46542419991](https://github.com/dghhjii/Project-Eden/actions/runs/46542419991) API 552 passed / 1 warning、Web / Windows success；合并后 main CI [46542738494](https://github.com/dghhjii/Project-Eden/actions/runs/46542738494) 三项 success。F3-B 两个切片均已完成，WorldState v13 / SQLite v3 不变。
- 下一项：F3-C 统一事件接纳、因果引用校验、knowledge scope 与接受后副作用边界；保持独立任务，先核对架构和失败原子性，再选最小切片。

## 2026-12-01 — F3-C first slice: backend-authoritative story-event knowledge (PR #80)

- PR [#80](https://github.com/dghhjii/Project-Eden/pull/80) merged as `bc2a3177deeff18a4a37fa66fd6f434047146511`; exact head `5dc65026fcc128ff90921152635306d3941f59a2`.
- Generic `story_event` proposals no longer control `known_by_character_ids`. At the post-transition event time, the backend resolves presence from schedules / accepted travel and the authoritative protagonist location. With a location, only declared participants actually present there are retained; knowledge is derived from those participants plus verified co-located witnesses. Locationless proposals retain declared participants but infer no additional witnesses.
- NPC memory proposals continue to require a trusted source event and owner membership in the resulting knowledge scope. The regression proves an absent model-claimed participant is filtered and receives neither event knowledge nor memory, while a scheduled co-located witness is included and may receive a memory.
- Existing tests that describe a character as present now provide the authoritative current location / schedule instead of relying on model claims. No WorldState / SQLite schema change, F3-B identity change, causal graph rewrite, relationship redesign or request idempotency work.
- Exact-head PR CI [46545629867](https://github.com/dghhjii/Project-Eden/actions/runs/46545629867) and same-head push CI [46545616952](https://github.com/dghhjii/Project-Eden/actions/runs/46545616952): API 553 passed / 1 warning, Web and Windows all success. Post-merge main CI [46545958262](https://github.com/dghhjii/Project-Eden/actions/runs/46545958262): API 553 passed / 1 warning, Web and Windows all success.
- F3-C remains in progress; this slice does not claim global event acceptance, causal graph integrity, relationship / memory redesign, whole-delta atomicity or request-level exactly-once processing.

## 2026-12-01 — F3-C second slice: world-time causal ordering (PR #82)

- PR [#82](https://github.com/dghhjii/Project-Eden/pull/82) merged as `9ec2773165b25b3b750beee8168b282edc58afe2`; exact head `cd5c8657012a4d49e282af0565c31889962072dc`; base main was `d4b33d6d90d8ffec740c44806fdc488f6e870688`.
- Audit confirmed `_resolve_causal_event_ids` already resolves proposal aliases to existing canonical events, enforces event existence / turn trust where supplied, requires at least one current participant to know the cause, deduplicates and caps at eight. Existing tests cover historical-turn evidence, externally pre-existing future-turn events and same-invocation same-turn causal chains.
- Gap fixed: a source event could have a historically valid `turn_index` but a `day_index/minute_of_day` later than the event being accepted. The shared resolver now accepts an absolute-world-minute cutoff and rejects source events strictly later than the target event time. This is applied to NPC interactions, faction actions, generic story events, NPC travel departures and NPC plan actions. Equal timestamps remain allowed to preserve opening-scene evidence and ordered same-turn chains.
- Added a parameterized regression: equal timestamp accepted; one-minute-later same-day and next-day source events rejected. Existing cross-turn and same-turn replay tests remain.
- Exact-head PR CI [46547899803](https://github.com/dghhjii/Project-Eden/actions/runs/46547899803) and same-head push CI [46547846583](https://github.com/dghhjii/Project-Eden/actions/runs/46547846583): API 556 passed / 1 warning, Web success, Windows success. Post-merge main CI [46548237572](https://github.com/dghhjii/Project-Eden/actions/runs/46548237572): API 556 passed / 1 warning, Web success, Windows success.
- Side-effect boundary audit: transition works on a detached migrated WorldState candidate; typed NPC / faction action candidates are checked before acceptance; memories, goals, tasks and NPC-NPC relationships use separate event / knowledge / turn / domain checks; `append_turn` persists snapshot, current turn and history under `BEGIN IMMEDIATE` plus expected-turn-count CAS. Whole-StateDelta acceptance is still per-proposal, not whole-delta rollback. Time eligibility for non-causal `source_event_id` side effects remains a separate next F3-C slice.
- No WorldState / SQLite migration, event-ID scheme change, causal-cycle repair, historical duplicate-ID repair, side-effect redesign or F3-D request idempotency change. F3-C remains in progress.

## 2026-12-01 — F3-C third slice sub-slice: NPC-NPC relationship evidence world-time gate (PR #84)

- PR [#84](https://github.com/dghhjii/Project-Eden/pull/84) merged as `e9923567f81680d9026fdbe81c00b1aa6f3f91be`; exact head `9aa8d30353c010d6e05bc9584a062b647c164689`; base main `5065619a24c54bc862e41fad00e984a7a6e9b66e`.
- Audit gap: NPC-NPC relationship changes already require a trusted event, `npc_interaction` type, both characters as actual participants and both in the event knowledge set, and turn-based freshness. They did not compare source `day_index/minute_of_day` with the current post-transition WorldState clock. A valid historical `turn_index` with a future world timestamp could therefore create a relationship or change trust.
- The relationship validator now rejects a source interaction whose absolute world minute is later than the current WorldState time. The guard is local to NPC-NPC relationship side effects; it does not modify `_resolve_causal_event_ids` / `caused_by_event_ids` or other side-effect paths. Existing directionality, participation, knowledge, event-type, turn and duplicate checks remain.
- Regression covers one-minute-earlier, equal, one-minute-later and next-day source timestamps, each with both absent and pre-existing relationships (8 cases). Earlier / equal evidence is accepted; future evidence creates no relationship and does not mutate an existing trust score. The input snapshot remains unchanged.
- Exact-head PR CI [46550252069](https://github.com/dghhjii/Project-Eden/actions/runs/46550252069) and same-head push CI [46550221814](https://github.com/dghhjii/Project-Eden/actions/runs/46550221814): API 564 passed / 1 warning, Web success, Windows success. Post-merge main CI [46550529908](https://github.com/dghhjii/Project-Eden/actions/runs/46550529908): API 564 passed / 1 warning, Web success, Windows success.
- At the time of PR #84, this was one bounded non-causal `source_event_id` sub-slice, not completion of the full third slice. NPC Memory was subsequently addressed by PR #86; Goal, Task and Plan still require separate world-time audits. Historical event graph / duplicate IDs / cycles and whole-StateDelta rollback remain separate F3-C work. No WorldState v13 / SQLite v3 schema change; F3-D request idempotency remains separate.


## 2026-12-01 — F3-C third-slice sub-slice: NPC Memory evidence world-time eligibility (PR #86)

- PR [#86](https://github.com/dghhjii/Project-Eden/pull/86) merged at `8f32386880ec47844a5defda17ad0d423c2172a8`; exact head `dd2687c1dd0e6deb34e3d45c495ce3e3835f6bc6`; base main `130296eea5f21eab6722cef7cef19ccfe3f728bb`.
- Audit gap: NPC memory proposals already checked source-event existence, trusted historical turn eligibility, and whether the memory owner belonged to the event's knowledge set. They did not compare the source event's absolute world time with the current post-transition WorldState clock. A source with a valid historical `turn_index` but a future `day_index/minute_of_day` could therefore create a memory prematurely.
- The memory side-effect validator now computes the source and current absolute world minutes and rejects only when the source is strictly later. The guard runs before appending the memory and is local to NPC Memory; earlier and equal-time evidence remain valid.
- Four parameterized regressions cover one-minute-earlier, equal, one-minute-later, and same-time-next-day evidence. All fixtures use a valid historical turn and include the memory owner in `known_by_character_ids`. Future evidence creates no memory; the input WorldState remains unchanged.
- Exact-head PR CI [46553666215](https://github.com/dghhjii/Project-Eden/actions/runs/46553666215): API 568 passed / 1 warning, Web typecheck / production build success, Windows launcher / persistence success. Post-merge main CI [46553907477](https://github.com/dghhjii/Project-Eden/actions/runs/46553907477): API 568 passed / 1 warning, Web and Windows success.
- Exact compare: 3 commits ahead / 0 behind; exactly `apps/api/app/services/state_transition.py` and `apps/api/tests/test_state_engine.py` changed. Reviews: none; unresolved review threads: none.
- Explicit non-goals preserved: no Goal / Task / Plan changes; no changes to `_resolve_causal_event_ids`, `caused_by_event_ids`, or the PR #84 NPC-NPC relationship cutoff; no WorldState v13 / SQLite v3 migration, historical event-graph repair, whole-StateDelta rollback or F3-D idempotency work.
- F3-C remains in progress. Next: audit NPC Goal evidence time eligibility as its own bounded slice; Task and Plan remain separate follow-ups.


## 2026-12-01 — F3-C NPC Goal update evidence world-time eligibility (PR #89, merged)

- PR [#89](https://github.com/dghhjii/Project-Eden/pull/89) merged at `944ecb5a7d49a0b52eceb13fb1d06c5e5ee1f47b`; exact head `f130b598b26ffc26cfedd8fbb0a58dc5d03caaa6`, based on `7b357d03fbf6faa87c76165d3a7f8d16f0b98f7b`. Exact compare: 3 ahead / 0 behind; only `apps/api/app/services/state_transition.py` and `apps/api/tests/test_state_engine.py` changed.
- The NPC Goal update validator now rejects a trusted, owner-known source event when its absolute world minute is later than the current post-transition WorldState clock. Earlier and equal-time evidence remains accepted. Rejection occurs before GoalRecord mutation and leaves the complete `npc_goals` collection unchanged.
- Regression cases cover offsets -1, 0, +1 and +1440 minutes with a valid historical `turn_index`; the test also verifies input snapshot immutability and that accepted evidence updates progress, current step, last event and updated turn.
- Exact-head PR CI [46555232155](https://github.com/dghhjii/Project-Eden/actions/runs/46555232155) and post-merge main CI [46555467875](https://github.com/dghhjii/Project-Eden/actions/runs/46555467875) both passed API 572 / 1 warning, Web typecheck / production build, and Windows launcher / persistence.
- No Task or Plan changes; no changes to PR #82's causal resolver, PR #84's NPC-NPC relationship cutoff, PR #86's Memory cutoff, WorldState v13 or SQLite v3.
- Current main baseline: `944ecb5a7d49a0b52eceb13fb1d06c5e5ee1f47b`. Next isolated slice: Task `task_updates` source-event world-time eligibility.


## 2026-12-01 — F3-C NPC Task evidence world-time eligibility (PR #91, merged)

- PR [#91](https://github.com/dghhjii/Project-Eden/pull/91) merged at `add73a8882d560b604e67104b5645edfd78e7e13`; exact head `11665e71ad667912cc81dcea88da9a8e5b21466f`, based on `bdebe528eec5e9e943ed009a14ce31c5259e4230`. Exact compare: 3 ahead / 0 behind; only `apps/api/app/services/state_transition.py` and `apps/api/tests/test_state_engine.py` changed.
- The `task_updates` validator now rejects a trusted source event when its absolute world minute is later than the current post-transition WorldState clock. Earlier and equal-time evidence remains accepted. Rejection occurs before either creating a new `WorldTaskRecord` or mutating an existing one.
- Eight parameterized regressions cover offsets -1, 0, +1 and +1440 minutes for both new-task creation and existing-task update. They assert accepted task fields / related event evidence, rejected full task-collection equality, and input snapshot immutability.
- Exact-head PR CI [46556710116](https://github.com/dghhjii/Project-Eden/actions/runs/46556710116) and post-merge main CI [46556937953](https://github.com/dghhjii/Project-Eden/actions/runs/46556937953) both passed API 580 / 1 warning, Web typecheck / production build, and Windows launcher / persistence.
- No Plan status update or Plan creation changes; no changes to PR #82's causal resolver, PR #84's NPC-NPC relationship cutoff, PR #86's Memory cutoff, PR #89's Goal cutoff, WorldState v13 or SQLite v3.
- Current main baseline: `add73a8882d560b604e67104b5645edfd78e7e13`. Next isolated slice: NPC Plan status updates `npc_plan_status_updates`; Plan creation remains separate.


## 2026-12-01 — F3-C NPC Plan status update evidence world-time eligibility (PR #93, merged)

- PR [#93](https://github.com/dghhjii/Project-Eden/pull/93) merged at `214f7cd42b1c4264e6289c6fa2bab20ff36f0a1f`; exact head `8e3ec184ad17b867ea9dd9a2b2635bca402fed6d`, based on `4e6c8cea9c3aa6cfa5edd2671a2aa93ba148820e`. Exact compare: 3 ahead / 0 behind; only `apps/api/app/services/state_transition.py` and `apps/api/tests/test_state_engine.py` changed.
- The `npc_plan_status_updates` validator now rejects a trusted source event when its absolute world minute is later than the current post-transition WorldState clock. Earlier and equal-time evidence remains accepted. Rejection occurs before changing plan status, reason, last event ID or updated turn.
- Four parameterized regressions cover offsets -1, 0, +1 and +1440 minutes using a valid existing plan and a valid historical source turn. The input snapshot remains unchanged; future evidence leaves the full `npc_plans` collection unchanged.
- Exact-head PR CI [46557966285](https://github.com/dghhjii/Project-Eden/actions/runs/46557966285) and post-merge main CI [46558187301](https://github.com/dghhjii/Project-Eden/actions/runs/46558187301) both passed API 584 / 1 warning, Web typecheck / production build, and Windows launcher / persistence.
- No Plan creation changes; no changes to Task, Goal, Memory, NPC-NPC relationship or PR #82's causal resolver; WorldState v13 / SQLite v3 unchanged.
- Current main baseline: `214f7cd42b1c4264e6289c6fa2bab20ff36f0a1f`. Next isolated slice: `npc_plan_creations` source-event world-time eligibility.


## 2026-12-01 — F3-C NPC Plan creation evidence world-time eligibility (PR #95, merged)

- PR [#95](https://github.com/dghhjii/Project-Eden/pull/95) merged at `15a20fdeb4a08782eb1ebe46aa6f6e07393d46c8`; exact head `96b06e3b4c8977b97ab084083bb1d11494ba43da`, based on `72dd195797a9111cef02c62c927836db2d6be2c5`. Exact compare: 2 ahead / 0 behind; only `apps/api/app/services/state_transition.py` and `apps/api/tests/test_state_engine.py` changed.
- The `npc_plan_creations` validator now rejects a trusted, owner-known source event when its absolute world minute is later than the current post-transition WorldState clock. Earlier and equal-time evidence remains accepted. Rejection occurs before appending the new plan.
- Four parameterized regressions cover offsets -1, 0, +1 and +1440 minutes with a valid historical `turn_index`; accepted evidence creates the active plan and binds its last event / created / updated turn, while future evidence leaves `npc_plans` unchanged. The input snapshot remains unchanged.
- Exact-head PR CI [46558805233](https://github.com/dghhjii/Project-Eden/actions/runs/46558805233) and post-merge main CI [46559132948](https://github.com/dghhjii/Project-Eden/actions/runs/46559132948) both passed API 588 / 1 warning, Web typecheck / production build, and Windows launcher / persistence.
- This completes the identified non-causal source-event world-time gates for NPC-NPC relationship changes (#84), Memory (#86), Goal (#89), Task (#91), Plan status updates (#93) and Plan creation (#95). Faction actions and NPC plan-step actions bind causes through the #82 causal resolver with the current absolute-world-minute cutoff. No WorldState v13 / SQLite v3 change.
- Remaining F3-C audits are historical event-graph identity / cycles and whole-delta atomicity. Next isolated audit: duplicate historical `WorldEventRecord.id` handling.

## 2026-12-01 — F3-C historical event ID uniqueness preflight (PR #98, merged)

- PR #98 merged at `9b8e699245b69ebfc03a145683dbcc282d9489d0`; exact head `f499e5635e160fd2baaf02dbbb4ec55cd76fbf2c`, base `c9c19d07e018d9a77f8e119dd4b7b80e574899b5`. Exact compare: 2 ahead / 0 behind; only `apps/api/app/services/state_transition.py` and `apps/api/tests/test_state_engine.py` changed.
- `StateTransitionService.apply_legacy_delta` now checks the authoritative input `current_state.events` IDs before `migrate_world_state`, indexing or any transition side effect. Duplicate historical IDs cause a deep copy of the unchanged input snapshot to be returned with one explicit warning.
- Regression creates two conflicting historical `WorldEventRecord` instances with the same ID but different summaries / knowledge scopes, then submits a delta that would change location, advance time and create a memory. The returned state and original input both remain unchanged; the duplicate-ID warning is asserted.
- Exact-head PR CI [46560475029](https://github.com/dghhjii/Project-Eden/actions/runs/46560475029) passed API 589 / 1 warning, Web typecheck / production build, and Windows launcher / persistence. Post-merge main CI [46560640214](https://github.com/dghhjii/Project-Eden/actions/runs/46560640214) passed all three jobs.
- No `WorldState` schema validator, history rewrite or migration was added; WorldState v13 / SQLite v3 remain unchanged. PR #97's narrower evidence-only alternative was closed as superseded; PR #98 is the single canonical duplicate-ID policy.
- Next isolated F3-C task: detect self-loops and multi-node cycles in the existing historical `caused_by_event_ids` graph at the transition boundary. Do not combine with dangling-reference repair, causal time ordering, whole-StateDelta atomicity or F3-D request idempotency.

## 2026-12-01 — F3-C historical causal-cycle preflight (PR #100, merged)

- PR #100 merged at `7723a344fbbade8c3323520effa9dc44cc4a00e1`; exact head `4b8936592f4dbfaf4f7010a16b8a7856ee1621a5`, base `16855f07bae5780c7d4c545a6ac3461f1c0d9393`. Exact compare: 2 ahead / 0 behind; only `apps/api/app/services/state_transition.py` and `apps/api/tests/test_state_engine.py` changed.
- After the duplicate historical event-ID preflight, `StateTransitionService.apply_legacy_delta` now builds an unambiguous event index and runs a DFS over existing `caused_by_event_ids` edges. Self-loops and multi-node cycles are rejected before migration or any state side effect; a deep copy of the unchanged input plus a specific warning is returned.
- Edges to IDs not present in the same input snapshot are ignored by this cycle-only check. No dangling-reference repair or event-history rewrite is performed.
- Regressions cover self-loop, two-node cycle and three-node cycle; each asserts that location / time changes do not apply and that both input and returned snapshots remain unchanged. An acyclic three-event historical chain is accepted.
- Exact-head PR CI [46561949975](https://github.com/dghhjii/Project-Eden/actions/runs/46561949975) passed API 593 / 1 warning, Web typecheck / production build, and Windows launcher / persistence. Post-merge main CI [46562141301](https://github.com/dghhjii/Project-Eden/actions/runs/46562141301) passed all three jobs.
- No changes to `WorldEventRecord` / `WorldState` schema, `_resolve_causal_event_ids`, WorldState v13 or SQLite v3.
- Next isolated F3-C task: validate the world-time ordering of retained historical causal edges whose parent and child both exist in the input snapshot. Earlier / equal-time parents remain valid; a strictly future parent is rejected before transition side effects. Do not combine with dangling-reference repair or whole-StateDelta atomicity.

## 2026-12-01 — F3-C retained historical causal-edge world-time ordering (PR #102, merged)

- PR #102 merged at `90463d83333d5a61b0954c52873fed46f0fa28d3`; exact head `b2d38f38dd3db0bf1d833efb5eb5457620dc6d71`, base `5932197cf8ad0c7c9451e3d538b4a3a37218ace0`. Exact compare: 2 ahead / 0 behind; only `apps/api/app/services/state_transition.py` and `apps/api/tests/test_state_engine.py` changed.
- After duplicate-ID and historical-cycle preflights, the StateTransition boundary now checks every retained `caused_by_event_ids` edge whose parent and child records both exist. The parent's absolute world minute must be no later than the child's; earlier / equal-time parents are accepted, strictly future parents reject the input snapshot before migration or any state side effect.
- Missing parent IDs are ignored; no dangling-reference repair, event-history rewrite or retention behavior change is included. PR #82's resolver for newly proposed causal edges remains unchanged.
- Parameterized regression offsets are -1, 0, +1 and +1440 minutes. Earlier / equal-time cases accept the unrelated location change; future-parent cases return an unchanged deep copy and a specific warning. The input snapshot remains unchanged in all cases.
- Exact-head PR CI [46563148749](https://github.com/dghhjii/Project-Eden/actions/runs/46563148749) passed API 597 / 1 warning, Web typecheck / production build, and Windows launcher / persistence. Post-merge main CI [46563370838](https://github.com/dghhjii/Project-Eden/actions/runs/46563370838) passed all three jobs.
- No schema changes; WorldState v13 / SQLite v3 remain unchanged.

### F3-C acceptance / atomicity clarification

- `apply_state_delta` / `StateTransitionService` deep-copies the input WorldState; rejected preflight conditions return an unchanged deep copy, so the caller's input snapshot is never mutated.
- Within one StateDelta, validation is intentionally per proposal: invalid location / event / memory proposals are rejected with warnings while independent valid proposals may still be accepted. Existing regression `test_invalid_ids_and_uninformed_npc_memories_are_rejected` explicitly asserts this mixed valid / invalid behavior. Do not silently convert this to all-or-nothing whole-StateDelta rejection.
- A persisted turn is committed atomically by `append_turn`: StoryTurn, history cache, turn_count, WorldState snapshot and `session_turns` are written under `BEGIN IMMEDIATE` with the `expected_turn_count` conditional update. This is the persistence transaction boundary.
- Therefore the F3-C event-acceptance contract is per-proposal validation plus atomic turn persistence; a different global rollback policy would be a separate architecture decision, not an unimplemented fix to apply opportunistically.

### Blocked stage — F3-D1 request idempotency (approval required)

Draft PR #48 §6.5 proposes SQLite schema v3 → v4 with nullable `session_turns.request_id` / `request_hash` columns and a unique `(session_id, request_id)` index, plus migration / backup / restore tests. The blueprint explicitly marks this a PROPOSED DEFAULT and says migration details require user review. Do not implement or merge the migration until the user approves this exact schema change.

## 2026-12-01 — F3-D1 preparation: turn persistence rollback (PR #104, merged)

- PR #103 docs-only handoff merged at `93cce0238296f6c1131ea2b4dcb9ae0984a63a10`; exact head `7fe08220dcb03b9bef9bf66115a49c4b4f2ddf9a`; PR CI 46564254884 and main CI 46564460681 passed API / Web / Windows.
- PR [#104](https://github.com/dghhjii/Project-Eden/pull/104) merged at `387261727ba76bc3b4aa8873829471d5ba26b89b`; exact head `ac05f691a59c0e158a0b45a10521b18d43e6653a`; base `93cce0238296f6c1131ea2b4dcb9ae0984a63a10`; branch `test/f3-d-preflight-turn-atomicity-rollback`; compare 1 ahead / 0 behind; only `apps/api/tests/test_session_turn_atomicity.py` added. Reviews and review threads empty before merge.
- The regression injects a SQLite INSERT failure via a trigger only in a disposable test database, after the session UPDATE. Reopening verifies the complete persisted session row and existing ledger rows are unchanged; removing the fault allows the same expected turn to commit consistently. This verifies the existing persistence transaction contract, not request idempotency or whole-StateDelta rollback.
- Exact-head [PR CI 46564706760](https://github.com/dghhjii/Project-Eden/actions/runs/46564706760) and [main CI 46564901816](https://github.com/dghhjii/Project-Eden/actions/runs/46564901816) passed API 598 / 1 warning, Web typecheck / production build, and Windows launcher / persistence. No local repository test execution claimed.
- No production code, provider, frontend, schema, or migration changes. WorldState v13 / SQLite v3 remain unchanged. Draft #48 is not merged.

### Blocked task — F3-D1 migration approval gate (PROPOSED, not implemented)

- Scope: SQLite v3 → v4 only; nullable TEXT `session_turns.request_id` and `request_hash`, unique index on `(session_id, request_id)`. Preserve all old rows with NULL in both fields; do not backfill fabricated IDs. Retain existing turn-index uniqueness. No WorldState version change. Use an explicit atomic migration transaction/savepoint; set `PRAGMA user_version=4` only after the required DDL succeeds. Keep backups consistent and preserve the existing restore-validation boundary.
- Acceptance: new database and supported v1/v2/v3 upgrades reach v4; repeated open is idempotent; existing session/turn/source rows remain intact; multiple legacy NULL IDs and same IDs in distinct sessions are permitted, duplicate non-NULL ID in one session is rejected; injected failure rolls back schema and version; v3 backup restores and upgrades, v4 backup restores without losing new fields. Old app versions reject v4; rollback requires a pre-upgrade consistent backup and may lose later v4 writes. No downgrade migration proposed.
- Isolated in-memory SQLite experiment (not repository implementation or CI): a savepoint around both ALTER TABLE statements, unique index creation and user_version update rolled back all DDL/version changes after injected failure; successful execution preserved two old records with NULL new fields.
- F3-D2 and D3 remain separate: server canonical request hash / duplicate vs conflict checking before provider work and within final short transaction, then frontend stable request ID reuse. The contract is at-most-once fact submission, not exactly-once external model billing.
- **Obtain explicit user approval for this exact migration before editing production schema or migration code.** No approval has been inferred from autonomous PR/merge authority. F3-F outcome-first narrative design is separate and not implemented here. Do not jump to F4.


## 2026-12-01 — F3-F accepted-location narrative reconciliation (PR #106, merged)

- PR [#106](https://github.com/dghhjii/Project-Eden/pull/106) merged at `03941663cc4ad17e25bb2e91a194876e1e0a2e8a`; exact head `258b085d9c0d6d6c4dbbfdbdc7511b01e51648c4`; base `e1df35e2558ff8774eba885c08d31419f96cec56`; exact compare 9 ahead / 0 behind; three files changed (`main.py`, `story_director.py`, `test_api.py`). Reviews and review threads were empty before merge.
- The StoryDirector may draft narration and a StateDelta before the backend accepts the proposed state. This slice addresses one concrete contradiction: if a proposed `current_location_id` is not the accepted WorldState location, the backend replaces the chapter, narration and dialogue with deterministic wording grounded in the accepted location. An accepted destination preserves the original narrative; malformed whitespace-only destinations are treated as rejected.
- The reconciliation runs in both `POST /api/game/turn` and `POST /api/sessions/{session_id}/turns`, after StateTransition and social simulation and before the existing scene normalization / persistence path. The original StoryTurn is not mutated.
- Exact-head PR CI [46566849661](https://github.com/dghhjii/Project-Eden/actions/runs/46566849661) passed API **603 passed / 1 warning**, Web typecheck / production build, and Windows launcher / save persistence. Post-merge main CI [46567031198](https://github.com/dghhjii/Project-Eden/actions/runs/46567031198) passed all three jobs.
- This is one narrow F3-F consistency slice, not completion of the broader outcome-first narrative contract. No StateTransition acceptance semantics, prompt version, provider call count, WorldState v13, SQLite v3, schema, migration, request idempotency, F3-D2 or F3-D3 changed.

### Historical next-step note — superseded by PR #109 and PR #111

- The proposed NPC-interaction claim audit was completed in PR #111: accepted summaries and unordered participant pairs are matched against accepted `npc_interaction` event records.
- The current next safe task is to consolidate the three post-transition guards in a dedicated typed reconciliation service.

### F3-D1 migration technical assessment — proposed only, approval not granted

- Current `apps/api/app/database.py` is SQLite schema v3. `_ensure_schema()` is used both by normal `get_connection()` startup and by `restore_database_backup()` on a temporary database before atomic replacement. A v3 → v4 migration must work identically in both paths.
- Proposed additive schema remains limited to nullable TEXT `session_turns.request_id` and `request_hash` columns plus a unique index on `(session_id, request_id)`. SQLite unique indexes permit multiple NULL values, so all legacy rows can remain NULL; do not fabricate or backfill request IDs. Preserve the existing `UNIQUE(session_id, turn_index)` contract.
- Migration implementation must use an explicit write transaction (`BEGIN IMMEDIATE`), re-read `PRAGMA user_version` after obtaining the SQLite write lock, inspect columns before `ALTER TABLE`, create the unique index, and set `user_version=4` only after all DDL succeeds. Avoid `executescript()` for this migration because it implicitly commits pending transactions. Re-reading the version after lock acquisition also avoids two processes both observing v3 and racing to add the same columns.
- The existing restore path first validates a temporary backup, runs `_ensure_schema()`, checks SQLite integrity and foreign keys, then replaces the live database. A failed v3 backup migration must fail before `os.replace`, leaving the live database unchanged. The online backup API already captures committed WAL contents.
- Required tests: fresh DB and v1 / v2 / v3 upgrades reach v4; repeated open is idempotent; old session / turn / source rows remain intact with NULL request metadata; duplicate non-NULL request IDs within one session fail while the same ID across sessions is allowed; injected migration failure rolls back columns, index and user_version; v3 backup restores and upgrades; v4 backup round-trip preserves request metadata.
- Rollback limitation: current v3 application code rejects a database with `user_version > 3`. Therefore application rollback after v4 requires restoring a consistent pre-migration v3 backup; any writes made after the v4 migration would be lost. Do not promise an in-place downgrade unless a separate, tested downgrade design is approved.
- Runtime contract from Draft PR #48 §6.5 remains proposed: read-only duplicate preflight before provider calls with no connection / process lock held across network I/O; repeat the request ID + canonical request hash check inside the final short `BEGIN IMMEDIATE` transaction before expected-turn-count handling; same ID + same hash is already committed, same ID + different hash is a 409 conflict. Stable frontend ID reuse is a separate D3 task. Guarantee is at-most-once world-fact submission, not exactly-once external model billing.
- **No production schema, migration code, D1, D2 or D3 implementation is authorized by this assessment. Obtain explicit user approval before starting the v3 → v4 change.**


## 2026-12-01 — F3-F rejected story-event claim reconciliation (PR #109, merged)

- PR [#109](https://github.com/dghhjii/Project-Eden/pull/109) merged at `b649a6c04777ab86382769fad721568706d5b75c`; exact head `c94c0c4d6d373b442385acbc3914d747207d9b8c`; base `cc87a40715f83339975e2af5c4eed59eadf97c6a`; compare 6 ahead / 0 behind; three files changed (`main.py`, `story_director.py`, `test_api.py`). Reviews and review threads were empty before merge.
- A `StateDelta.events` entry is a proposal, not an accepted fact. After StateTransition and social simulation, the new helper compares proposed summaries with accepted `WorldState.events`. If a summary is absent from accepted events and appears verbatim in chapter, narration or dialogue, the matching claim is qualified as unconfirmed. Accepted summaries preserve the original StoryTurn; empty / whitespace-only summaries are a no-op. No fuzzy paraphrase detection is attempted.
- Applied to both `POST /api/game/turn` and `POST /api/sessions/{session_id}/turns`. Regression tests cover rejected unknown-location events, accepted event preservation, empty summaries, and both endpoints.
- Exact-head PR CI [46568348926](https://github.com/dghhjii/Project-Eden/actions/runs/46568348926) passed API **607 passed / 1 warning**, Web typecheck / production build, and Windows launcher / save persistence. Post-merge main CI [46568544634](https://github.com/dghhjii/Project-Eden/actions/runs/46568544634) passed all three jobs.
- This remains an exact-summary guard, not the complete outcome-first narrative architecture. No event acceptance rules, WorldState v13, SQLite v3, schema, migration, request idempotency, prompt version, provider call count, D1 / D2 / D3 changed.

### Historical next-step note — completed by PR #111

- PR #111 now reconciles rejected NPC interaction claims using exact summary and unordered participant-pair matching.
- The next safe task is the behavior-preserving typed accepted-outcome reconciliation service; F3-D1 / D2 / D3 remain blocked pending explicit SQLite v3 → v4 approval.


## 2026-12-01 — F3-F rejected NPC-interaction claim reconciliation (PR #111, merged)

- PR [#111](https://github.com/dghhjii/Project-Eden/pull/111) merged at `3df772837cf875faacd93cabc28ec55143f07273`; exact head `3793a795e832b518706eeffd7004d2c6d60f6c55`; base `09594e5a7854bd84427340dc7eec6fe853bbe3cf`; compare 4 ahead / 0 behind; three files changed (`main.py`, `story_director.py`, `test_api.py`). Reviews and review threads were empty before merge.
- The reconciliation matches a proposed NPC interaction by exact summary and the unordered actor / target participant pair against accepted `npc_interaction` event records. If no matching accepted interaction exists and the summary appears verbatim in chapter / narration / dialogue, the claim is qualified as unconfirmed. A matching accepted interaction preserves the original StoryTurn; an unrelated `story_event`, different participant pair, or empty summary does not authorize it.
- Applied to both `POST /api/game/turn` and `POST /api/sessions/{session_id}/turns`, after StateTransition / social simulation and before scene normalization / persistence. No NPC-interaction acceptance rule changed.
- Exact-head PR CI [46569691390](https://github.com/dghhjii/Project-Eden/actions/runs/46569691390) passed API **613 passed / 1 warning**, Web typecheck / production build, and Windows launcher / save persistence. Post-merge main CI [46569872893](https://github.com/dghhjii/Project-Eden/actions/runs/46569872893) passed all three jobs.
- Together with PR #106 and #109, F3-F now has three narrow exact-outcome guards. They remain incremental protections, not the complete outcome-first narrative architecture. No WorldState v13, SQLite v3, schema, migration, request idempotency, prompt version, provider call count, D1 / D2 / D3 changed.

### Historical next task — consolidate accepted-outcome reconciliation (completed by #113)

- Extract the location, story-event and NPC-interaction guards from `story_director.py` into a dedicated `narrative_consistency.py` service with a typed internal accepted-outcome context (world, pre-transition state, proposed StateDelta, post-transition accepted state).
- Keep the existing rules and exact-match boundaries unchanged; route both turn endpoints through one reconciliation entry point. Preserve StoryTurn immutability and the current API response / persisted JSON contract.
- This is a behavior-preserving F3-F structural step toward the full outcome-first `NarrativeDraft` contract. It must not add model calls or touch WorldState / SQLite schema.
- F3-D1 / D2 / D3 remain blocked pending explicit user approval of SQLite v3 → v4.

## 2026-12-01 — F3-F typed accepted-outcome reconciliation (PR #113, merged)

- PR [#113](https://github.com/dghhjii/Project-Eden/pull/113) exact head `d643eb5c2c928c18c1b2eaf7f6612ff38a7a5b96`, base `4b640efb582a2b87a0ddec6a778dcbd6cf2afe16`, compare 4 ahead / 0 behind; merged main `4bfd14e26d2e592c47246c9dfdc02e3b4cfe6deb`. Four files: main.py, narrative_consistency.py, story_director.py, test_api.py. Independent review and review-thread checks found no submissions or threads.
- The frozen internal AcceptedNarrativeContext and reconcile_story_turn centralize existing deterministic guards for both endpoints before scene normalization/persistence; no changes to the accepted-state rules, provider calls, or wire format. This is not the full outcome-first NarrativeDraft contract.
- Exact-head PR CI [46570945950](https://github.com/dghhjii/Project-Eden/actions/runs/46570945950): API 614 passed / 1 warning, Web and Windows success. Post-merge main CI [46571170944](https://github.com/dghhjii/Project-Eden/actions/runs/46571170944): all three jobs completed/success.
- Concurrent duplicate PR [#114](https://github.com/dghhjii/Project-Eden/pull/114) was closed without merging after #113 entered main. Exact head `0361a52ebd46cf5b2948bc1f2be1d498f31b8a1b`; its branch is not a source of current implementation. Do not combine competing services.
- Migration gate: PR #107 remains closed/unmerged, head `db60bf1c9d4c08c6f053dc59581860f34a81895e`; its approval claim is erroneous and not user authorization. No SQLite v3 → v4 changes, D2 or D3 until explicit user approval.
- Completed by PR #119: accepted story-event summaries are now restricted to `event_type == story_event`; a same-summary `npc_interaction` no longer authorizes a story-event proposal. Exact summary matching and all other guards remain unchanged.
- Completed by PR #122: NPC-interaction accepted-event identity now requires normalized location ID in addition to exact summary and unordered participant pair.
- Completed by PR #124: `faction_action` claims require accepted event type, typed faction actor / target refs, unordered participant set, normalized location and exact summary.
- Current isolated code slice (branch `fix/f3-f-story-event-location-participant-identity`): require exact raw `location_id` and unordered participant-character set in addition to `event_type == story_event` and exact summary. Do not normalize proposal location IDs; StateTransition validates and stores them as supplied.


## 2026-12-01 — F3-F accepted story-event type qualification (PR #119, merged)

- PR [#119](https://github.com/dghhjii/Project-Eden/pull/119) merged at `2e7b736895c90d611378ab30f532c62e7e665e72`; exact head `31e9d98cd3a5d1bb2f63feaf673a8239bb89d515`; base `c534150f1e042a255f03d5ed96f0803791b8bb7d`; compare 2 ahead / 0 behind; two files changed (`narrative_consistency.py`, `test_api.py`).
- The accepted-summary set for `StateDelta.events` now includes only `WorldEventRecord.event_type == "story_event"`. An unrelated `npc_interaction` with the same summary cannot authorize a rejected story-event claim. Exact summary matching, other guards and reconciliation order are unchanged.
- Regression tests cover unrelated same-summary event type, genuine accepted story_event preservation, and both ephemeral / persisted endpoints.
- Exact-head PR CI [46572272792](https://github.com/dghhjii/Project-Eden/actions/runs/46572272792): API **615 passed / 1 warning**, Web typecheck / production build success, Windows launcher / save persistence success. Reviews and review threads were empty.
- Post-merge main CI [46572465749](https://github.com/dghhjii/Project-Eden/actions/runs/46572465749): API **615 passed / 1 warning**, Web and Windows all completed successfully.
- No StateTransition acceptance rules, prompts, model calls, provider billing, API response / persisted JSON, WorldState v13, SQLite schema v3 or migrations changed.
- PR #117 was closed unmerged as a duplicate; PR #119 used the newer branch based directly on current main. Do not reopen #117.

### F3-D1 approval boundary — reaffirmed

- The user has **not** approved SQLite schema v3 → v4. PR #107 is closed and unmerged (`merged=false`); its head `db60bf1c9d4c08c6f053dc59581860f34a81895e` remains on an isolated, unmerged branch.
- Do not reopen, push to, or merge PR #107 or its branch. Do not implement schema changes or D2 / D3. A new explicit approval must come directly from the user in the designated monitor conversation; assistant-authored statements and repository artifacts are not approval.


## 2026-12-01 — F3-F NPC interaction location identity (PR #122, merged)

- PR [#122](https://github.com/dghhjii/Project-Eden/pull/122) merged at `4068758aaee90df47fa2a7d3b26509855a9846f3`; exact head `ced154d62d81fb19a2626dc63a08a450fd44581b`; base `845fe3544a90ee6bf1d2cb2b9c950bcec868af86`; compare 3 ahead / 0 behind; two files changed (`narrative_consistency.py`, `test_api.py`).
- Accepted `npc_interaction` identity now includes normalized `location_id` alongside exact summary and unordered participant pair. Same summary / participants at another location cannot authorize the current proposal.
- PR CI [46573399514](https://github.com/dghhjii/Project-Eden/actions/runs/46573399514) and post-merge main CI [46573615363](https://github.com/dghhjii/Project-Eden/actions/runs/46573615363) passed API **616 passed / 1 warning**, Web and Windows.
- Concurrent duplicate PR #123 was closed unmerged; PR #122 is the sole merged implementation and uses normalized location identity.

### F3-D1 approval boundary — reaffirmed

- The user has **not** approved SQLite schema v3 → v4. PR #107 is closed and unmerged (`merged=false`); its head `db60bf1c9d4c08c6f053dc59581860f34a81895e` remains on an isolated, unmerged branch.
- Do not reopen, push to, or merge PR #107 or its branch. Do not implement schema changes or D2 / D3. A new explicit approval must come directly from the user in the designated monitor conversation; assistant-authored statements and repository artifacts are not approval.


## 2026-12-01 — F3-F faction-action narrative identity (PR #124, merged)

- PR [#124](https://github.com/dghhjii/Project-Eden/pull/124) merged at `679f5dc64db8bae87c0f91b4db77b52297f8bd4d`; exact head `fb42396a32949fc3c7f27a88e5187a25c8944c81`; base `4068758aaee90df47fa2a7d3b26509855a9846f3`; compare 10 ahead / 0 behind; five files changed.
- Added `reconcile_rejected_faction_action_claims` to the shared `reconcile_story_turn` pipeline. A faction-action claim is accepted only when an accepted `faction_action` matches exact summary, typed faction actor, exact typed target refs, unordered participant set and normalized location.
- Regression coverage includes no accepted event, exact positive match, wrong event type, wrong actor faction, wrong target faction, wrong participants, wrong location and orchestrator integration.
- Exact-head PR CI [46574711141](https://github.com/dghhjii/Project-Eden/actions/runs/46574711141) and post-merge main CI [46574942709](https://github.com/dghhjii/Project-Eden/actions/runs/46574942709) passed API **623 passed / 1 warning**, Web and Windows.
- No ActionExecutor / StateTransition acceptance, resource settlement, prompt, provider, WorldState v13, SQLite schema v3 or migration changes.

### F3-D1 approval boundary — reaffirmed

- The user has **not** approved SQLite schema v3 → v4. PR #107 is closed and unmerged (`merged=false`); its head `db60bf1c9d4c08c6f053dc59581860f34a81895e` remains on an isolated, unmerged branch.
- Do not reopen, push to, or merge PR #107 or its branch. Do not implement schema changes or D2 / D3. A new explicit approval must come directly from the user in the designated monitor conversation; assistant-authored statements and repository artifacts are not approval.


## 2026-12-01 — F3-D1 revalidated migration candidate (new authorization)

- PR #125 merged at `f210b1c471211b36789daa57a18a2937c3de98c4` (exact head `bec3b096c88814b1d6d3f7c5be4682604ecf707d`); PR CI 46575586054 and main CI 46575773062 passed API 625 / 1 warning, Web and Windows. Story-event identity uses exact summary, raw location and unordered participant set.
- **Current authorization supersedes historical blocked-stage notes above:** the user newly authorized autonomous evaluation and necessary implementation of SQLite v3 → v4 in this conversation on 2026-12-01. The historical approval claim in PR #107 remains erroneous; #107 is closed/unmerged and was not reopened, pushed or merged.
- New branch `feature/f3-d1-v4-request-identity-revalidated` based on current main. PR #107 is 5 ahead / 32 behind; all three affected implementation/test files were byte-identical between its old base and current main. Reuse only reviewed migration/test contents, not old documents or branch history.
- Candidate adds nullable request_id / request_hash and unique (session_id, request_id) index in one savepoint with user_version; legacy rows remain NULL. Tuple/Row-compatible v1 migration supports restore. Tests cover v1/v2 direct/restore, populated v3 row preservation and reopen, fresh v4, session-scoped uniqueness, DDL failure rollback and retry, v3/v4 backups, failed restore preserving live database. Existing turn-index uniqueness, WorldState v13 and turn commit flow unchanged.
- Implementation commits: `31b27c3aba412426e6af12fcb2f0bab174e483c0`, `9f348cd64d51f72844f46881a4d169891c86d41c`, `4fa908eaebaa71d16268cae4ed7c86b97d0cf61b`. Candidate CI not yet verified; main remains SQLite v3 until merge. No actual user save has been migrated; use a pre-upgrade backup for rollback to older application versions.
- Next gate: exact-head PR diff, reviews, threads, API/Web/Windows CI, then merge and post-merge main CI. Only then proceed to F3-D2 repository/API request identity, leaving D3 and v5 separate.

## F3-D1 migration integration and lock hardening (2026-12-01)

- PR [#126](https://github.com/dghhjii/Project-Eden/pull/126) merged at `bac494ceaf0d210a832cda5cb986c667f9722dfd`; exact head `04c3a4c74dc70ca672cf191ec1f6320399a63ec6`; PR CI [46576451443](https://github.com/dghhjii/Project-Eden/actions/runs/46576451443) and post-merge main CI [46576675081](https://github.com/dghhjii/Project-Eden/actions/runs/46576675081) both passed API 633 / 1 warning, Web and Windows. SQLite v4 is now implemented on main; WorldState remains v13. Old #107 remains closed/unmerged; the new authorization is not retroactive.
- A follow-up audit found the savepoint alone did not recheck user_version after acquiring a database-wide write lock. Branch `fix/f3-d1-v4-migration-lock-recheck` adds BEGIN IMMEDIATE, locked version recheck, fail-closed partial-schema inspection and rollback. Regressions force a competing independent connection to finish migration between the initial read and lock acquisition, and reject incomplete v3 schema without altering data. These follow-up changes are pending CI and merge.
- Next: verify the follow-up PR and main CI, then implement F3-D2 repository/API request identity (preflight before provider work, final transaction recheck before optimistic turn-count update, canonical hash conflict distinction). D3 frontend and v5 remain separate. No real user save has been migrated or inspected.

## F3-D2 request identity candidate (2026-12-01)

- PR [#127](https://github.com/dghhjii/Project-Eden/pull/127) merged at `fcf6eb2c464a6d5e4dd212dc39966a293a92bc84`; exact head `a9a34dbe1307052a569713dcddeb6a951b9775cc`; PR CI [46577111782](https://github.com/dghhjii/Project-Eden/actions/runs/46577111782) and post-merge main CI [46577275980](https://github.com/dghhjii/Project-Eden/actions/runs/46577275980) both passed API 635 / 1 warning, Web and Windows. F3-D1 lock/recheck integration verified; #107 stays closed/unmerged.
- Candidate branch `feature/f3-d2-session-request-identity` adds an optional bounded request_id to SessionTurnRequest, server-side SHA-256 of canonical JSON containing the exact validated player_action, read-only duplicate/conflict preflight before routing/provider work, and transaction recheck before the existing expected-turn-count CAS. The same transaction writes request ID/hash with the turn. Absent IDs preserve legacy NULL semantics; no synthetic historical IDs.
- HTTP 409 detail distinguishes request_already_committed (reload_required=true, committed turn index) and idempotency_conflict (same ID, different action). Existing unrelated stale-turn HTTP 409 remains unchanged. Duplicate responses never pretend that the original result is the latest save. Provider billing is not exactly-once across concurrent in-flight requests or crashes.
- Tests in test_session_request_identity.py cover preflight and final recheck, exact action hash, same-ID conflict, different-ID stale turn, session scope, legacy NULLs, insert rollback/retry, provider-free duplicate preflight, deterministic final commit race, invalid ID validation. Pending exact-head CI and review; D3 frontend and SQLite v5 are separate. No real user database or provider calls.
- Next: review the candidate diff and exact-head API/Web/Windows CI, merge only when green, verify main CI, then F3-D3 stable frontend request ID lifecycle and 409 handling.

## F3-D3 frontend request lifecycle candidate (2026-12-01)

- PR [#128](https://github.com/dghhjii/Project-Eden/pull/128) merged at `e1c5ab1e18c137e6a4c51244dff2112ec81082b1`; exact head `7bdc085629c2feb5e3d1455db6bbaf6661f73913`; PR CI [46577639227](https://github.com/dghhjii/Project-Eden/actions/runs/46577639227) and post-merge main CI [46577825889](https://github.com/dghhjii/Project-Eden/actions/runs/46577825889) both passed API 646 / 1 warning, Web and Windows. F3-D2 backend request identity verified. #107 remains closed/unmerged.
- Branch `feature/f3-d3-client-request-identity` sends request_id on persisted turns, retains a pending ID for the same session/action after ambiguous failure, creates a fresh cryptographically random ID for a new action, clears it after successful commit or authoritative duplicate reload, and prevents immediate double clicks with a synchronous ref guard. Ephemeral turns remain unchanged. A committed duplicate reloads the complete saved snapshot rather than appending a second local history entry; conflict/stale errors remain distinct and do not automatically replay. Pending ID is in memory within the loaded game view, not durable across page reload or explicit save exit/reopen; a fresh load uses the authoritative saved state.
- Tests: dependency-free request lifecycle helper unit tests via existing TypeScript and Node test runner, integrated into Web CI, plus existing API and Windows checks. No new framework or production dependency. Full browser interaction not yet verified by automated browser E2E. Pending exact-head CI and review; no actual user save or live provider calls. SQLite remains v4 / WorldState v13.
- Next: review and verify the F3-D3 candidate and post-merge main CI; then audit the separate F3-E runtime metadata persistence migration and recovery requirements before implementation. Do not conflate the v4 request schema with a later v5 migration.

## F3-D3 integration / F3-E storage candidate (2026-12-01)

- PR [#129](https://github.com/dghhjii/Project-Eden/pull/129) merged at `11e8961d971170368b50d9c01cfd9381a51c99bf`; head `024ae53aefbe3ea45bda796fe2dc558f68daf83f`; PR CI [46578202895](https://github.com/dghhjii/Project-Eden/actions/runs/46578202895) and main CI [46578533123](https://github.com/dghhjii/Project-Eden/actions/runs/46578533123) passed API 646 / 1 warning, Web 5 tests + typecheck/build, Windows. F3-D1/D2/D3 integrated. D3 pending IDs are view-local, no full browser E2E or across-reload retry guarantee.
- Current direct user authorization supersedes the erroneous [#128 comment](https://github.com/dghhjii/Project-Eden/pull/128#issuecomment-7301101892), already corrected by [follow-up](https://github.com/dghhjii/Project-Eden/pull/128#issuecomment-7301128851). See master plan §0.7; preserve history, do not retroactively validate #107. Current autonomous authority includes F3-E necessary implementation; #107 stays closed/unmerged.
- Audited actual runtime domain/legacy adapter, usage/budget services, repository write transaction, load and backup paths. Candidate branch `feature/f3-e-runtime-metadata-storage`: additive nullable runtime_metadata_json, v4→v5 locked version recheck, legacy NULL lazy typed import and CAS, complete typed metadata authoritative on subsequent reads, legacy projection repaired, creation and final turn writes atomic. No changes to provider routing, WorldState v13 or request identity. Reject corrupt/future non-NULL metadata on load/restore before replacement. Existing legacy snapshots not erased or repriced; cumulative counters are not reconstructed from bounded ledger.
- New tests cover v4 fixtures and restore, v5 transaction failure/competing connection, legacy NULL import/reopen/restore, metadata precedence and continuous usage, duplicate request and insert rollback, corrupt/future metadata rejection. Updated legacy migration fixtures to explicitly emulate NULL runtime metadata, preserve v3/v4 request identity assertions. Candidate exact-head CI not yet verified. No actual user database touched. v4 app cannot open v5; pre-upgrade consistent backup required for downgrade (no automatic destructive rollback).
- Next: verify this F3-E storage PR diff, reviews, exact-head and post-merge CI; then audit remaining runtime-only consumers and compatibility projection boundaries before F3-G. Do not claim full F3 completion.

## F3-E storage integration / typed runtime consumers candidate (2026-12-01)

- PR [#130](https://github.com/dghhjii/Project-Eden/pull/130) merged at `32b71fd065bbe8353914d5b7cd151c06b161543d`; head `d654e94d820108facc5153dea40ae6948b6b83a6`; compare 2 ahead / 0 behind, 11 files, empty reviews and threads; exact-head CI [46579044133](https://github.com/dghhjii/Project-Eden/actions/runs/46579044133) and post-merge main CI [46579620580](https://github.com/dghhjii/Project-Eden/actions/runs/46579620580) all passed (API 658 / 1 warning; Web and Windows). SQLite v5 storage and master plan §0.7 authorization correction integrated. #107 remains closed/unmerged. No actual user save migration.
- Candidate `feature/f3-e-typed-runtime-consumers`: repository returns typed runtime metadata internally; saved-turn handler owns one detached per-turn ledger, supplies it to route/story/social budget consumers, accumulates calls via typed runtime usage, and explicitly commits it atomically with accepted world state and request identity. Budget preparation/checks and usage updates no longer require WorldState. Compatibility adapters preserve old ephemeral and public response fields; stale projection cannot erase explicit ledger at commit. No schema or prompt changes, no provider routing policy changes, no live model calls.
- Regression tests exercise typed budget/usage isolation, stale projection at repository commit, and mock saved-turn routing/story/social accumulation, duplicate rejection and backup/restore. Existing mock signatures adapted only to accept the new optional keyword. Exact-head CI pending; no claim of F3 exit. Next: finish candidate review/CI, then F3-G integrated transaction/recovery matrix and audit remaining F3-F outcome-first contract gaps before declaring phase completion.

## F3-E typed consumers integration / F3-G lifecycle regression candidate (2026-12-01)

- PR [#131](https://github.com/dghhjii/Project-Eden/pull/131) merged at `fbb3130c8d608d2bcda05b4e4f4a95b91315d50a`; exact head `e44a53a9c24ea457dc848efc7bd6aed6b0239c6b`; 1 ahead / 0 behind, 16 files, empty reviews / threads; exact-head CI [46580048968](https://github.com/dghhjii/Project-Eden/actions/runs/46580048968) and main CI [46580226599](https://github.com/dghhjii/Project-Eden/actions/runs/46580226599) all passed (API 661 / 1 warning, Web tests/typecheck/build, Windows). F3-E independent persisted and typed saved-turn runtime metadata integrated. Compatibility WorldState wire projections remain; ephemeral and legacy repository callers retain adapters. No new migration, no live models.
- F3-G candidate `feature/f3-g-save-lifecycle-regression` is tests/CI only: populated v4 fixture with v12 WorldState + historical request identity + runtime counters + source index restores to v5/v13; actual HTTP commit failure/rollback/retry; accepted-state narrative guard, atomic state/history/current turn/request hash/runtime ledger; backup/restore + duplicate/conflict; deterministic different-ID stale race excludes losing candidate runtime and allows explicit fresh retry. Windows actual restart/backup test now sends request_id, validates duplicate and conflict after restore/restart and continues with a new request. Existing test fixtures are disposable, no production code or user data changes.
- F3-G exact-head API/Web/Windows CI pending. F3 exit remains gated by audit of broader F3-F outcome-first narrative contract (current deterministic exact-claim guards are partial), remaining accepted-state invariants and complete integration evidence. No full browser E2E or provider billing exactly-once claim. Next: verify F3-G PR and main CI, then perform explicit F3 exit gap audit; do not jump to F4 merely because this regression matrix passes.

## F3-G lifecycle integration / restore generation fence candidate (2026-12-01)

- PR [#132](https://github.com/dghhjii/Project-Eden/pull/132) merged at `82bca1090c4cc26ed33a37a01d6b0414422b827c`; exact head `0420b80001202b1d21b5f03b796c2a1497a69dea`; PR CI [46580580824](https://github.com/dghhjii/Project-Eden/actions/runs/46580580824) and main CI [46580767808](https://github.com/dghhjii/Project-Eden/actions/runs/46580767808) all passed (API 663 / 1 warning, Web, Windows including restore/restart deduplication). F3-G lifecycle regression integrated.
- Found restore ABA gap: DATABASE_LOCK serializes connection/restore operations but is released during model work; turn_count alone cannot distinguish two timelines at the same revision. Candidate `feature/f3-g-restore-generation-fence`: process-local monotonic restore generation, captured inside the snapshot lock and advanced only after successful os.replace under that lock. Saved-turn preflight and final SQLite write transaction check the generation before request ledger inspection; mismatch returns existing stale/reload HTTP 409, with no state, history, request or runtime writes. Backup and failed restore do not advance the generation. New requests load the new generation. Legacy direct synchronous repository callers retain optional argument compatibility; the actual saved-turn endpoint always supplies it, with or without request_id. No DB schema, wire, model routing or prompt changes.
- Regression tests deterministically restore identical bytes between computation and final commit (with/without request ID), reject preflight after restore before inspecting the new ledger, preserve cumulative budget and ledger, test failed replacement/validation and read-only backup, and continue with a newly calculated request. Exact-head CI pending. This fence is scoped to the supported single-process local API and does not protect external/multi-worker file replacement; provider billing for work already performed is not reversible. No actual user save touched. Next: verify exact-head and post-merge CI, then F3-F historical event acceptance identity audit. Do not claim F3 exit yet.

## F3-G restore fence integration / F3-F current transition narrative evidence candidate (2026-12-01)

- PR [#133](https://github.com/dghhjii/Project-Eden/pull/133) merged at `8ef960b64688c5f174c078befdce7abcf63b4cd7`; exact head `60dac16df9074284308004888e78632b81334ad5`; PR CI [46582421721](https://github.com/dghhjii/Project-Eden/actions/runs/46582421721) and main CI [46582639303](https://github.com/dghhjii/Project-Eden/actions/runs/46582639303) all passed (API 667 / 1 warning, Web, Windows). Restore fence integrated, single-process local API only.
- Candidate `feature/f3-f-current-transition-narrative-evidence` repairs all three story-event / NPC-interaction / faction-action guards: explicit eligible IDs, advancing turn and exact current-turn record, absent from input snapshot; both saved and ephemeral endpoints capture primary transition IDs before background simulation, intersect with final retained IDs. Historical same-name, preexisting future and later background matches cannot authorize the current proposal; existing typed content checks remain. History and causal evidence retained; no schema/prompt/provider changes.
- Scoped line edits verified by rereading actual files. Initial branch head `d4d33e1f08bd71dd3b820502078d41270b3cc692` passed focused 15 tests and full API 682 / 1 warning in [46583460220](https://github.com/dghhjii/Project-Eden/actions/runs/46583460220); added real accepted-state positive cases across all three event kinds plus handoff docs, final exact-head CI required. Existing direct guard fixtures now supply explicit evidence, no permissive default for the guards. Actual duplicate/rejected proposals exercised through both APIs, persisted narrative checked. Scope remains deterministic exact-content reconciliation; indistinguishable same-turn proposals and semantic paraphrase verification are not solved, and full outcome-first generation is not certified. Next: verify PR and main CI, then F3 exit gap audit. No real providers/user saves.

## F3-F current transition narrative evidence integrated (2026-12-01)

- PR [#134](https://github.com/dghhjii/Project-Eden/pull/134) merged at `0cb53f20a3f13a62d4fb56769d390bf55b9be9c5`, exact head `9edce5e4a6e2d16a08745fc72c810e5d2cee5187`; compare 6 ahead / 0 behind, nine files, reviews and threads empty. PR CI [46583647042](https://github.com/dghhjii/Project-Eden/actions/runs/46583647042) and main CI [46583838827](https://github.com/dghhjii/Project-Eden/actions/runs/46583838827) all passed. Focused pytest 16 passed, full pytest 683 passed / 1 warning, Web tests/typecheck/build and Windows launcher/save/restore/restart passed on both runs. Verified via GitHub, no local provider calls or real user save modifications.
- Implementation in `narrative_consistency.py` and both paths in `main.py`: require explicit eligible current-transition event IDs for story, NPC interaction and faction action guards; capture before background simulation and intersect final retained evidence. Tests include historical same-name rejection on both real state-transition API paths, preexisting future IDs, background-only matches and positive real state-transition acceptance for each event kind. Existing historical facts remain unchanged. No schema or wire changes.
- This completes the specific historical/future/background evidence isolation slice, not the entire F3 outcome-first invariant. Remaining audit: exact per-proposal identity where same-turn content is indistinguishable, deterministic accepted outcome/prose contract and full F3 exit gates. Next single task: F3 exit gap audit against current main, then implement the smallest remaining required outcome-first slice before moving to F4. Do not certify general semantic paraphrase verification or real model acceptance.

## F3 exit gap audit baseline (2026-12-01)

- 详细逐门审计见 [F3_EXIT_GAP_AUDIT_2026-12-01.md](F3_EXIT_GAP_AUDIT_2026-12-01.md)。F3 尚未退出，不能进入 F4。
- PR #137 已补齐同回合相同内容提案的精确发生序号绑定；PR #138 已补齐未确认提案的确定性安全叙事。两项均有独立 exact-head 和 main CI 证据。
- 仍需处理：invalid transition turn_index 与持久化 turn_count 分歧；local-rule narrative 的 event-ID-only lookup；JEV candidate-write ownership；legacy direct-effects provenance；runtime stale-projection edge；完成剩余 exit gate recheck。真实模型接受仍属于 F10。

## F3-F proposal occurrence receipts integrated (2026-12-01)

- PR [#137](https://github.com/dghhjii/Project-Eden/pull/137) merged at `25f95c6a7c41d55d2c0391adf0c7030423f00aa7`; exact head `5843a81677d14e35e7ddaa2139a92c942a6c9c9b`. PR CI [46585216198](https://github.com/dghhjii/Project-Eden/actions/runs/46585216198) and post-merge main CI [46585410296](https://github.com/dghhjii/Project-Eden/actions/runs/46585410296) passed API, Web and Windows.
- Added invocation-local proposal acceptance receipts binding proposal kind, list ordinal and actual accepted event ID. Both ephemeral and saved turn paths pass typed receipts to narrative reconciliation; repeated identical content, duplicate / distinct IDs and API integration are tested. No schema, provider-routing or user-save changes.

## F3-F deterministic rejected-outcome narrative integrated (2026-12-01)

- PR [#138](https://github.com/dghhjii/Project-Eden/pull/138) merged at `9de79377f60397e938fa315ac0bcfed53e82fdb7`; exact head `48429a5d3e365785afd134bbb817e12acaae4305`. PR CI [46586035461](https://github.com/dghhjii/Project-Eden/actions/runs/46586035461) and post-merge main CI [46586245783](https://github.com/dghhjii/Project-Eden/actions/runs/46586245783) passed API, Web and Windows.
- In receipt-mode API reconciliation, rejected / filtered / no-longer-retained story, NPC-interaction or faction-action proposals, and rejected movement, now produce deterministic safe narrative instead of allowing unsupported draft success prose to remain. No extra provider call, schema/API wire change or transition-policy change. Accepted world facts remain unchanged.
- Next F3 audit item: reproduce and fix invalid transition `turn_index` versus persisted `turn_count` divergence; separately audit local-rule narrative event-ID-only lookup. F3 remains open.

## F11 visual workstream index (2026-12-01; deferred)

- User-confirmed production direction: modular, layered character portraits assembled deterministically from reusable body / pose, face, facial-feature, hair, outfit, accessory and expression assets.
- Registered as **F11-VIS-01 — 模块化角色立绘生产与组合** in both `PROJECT_MASTER_PLAN.md` and `ROADMAP.md`; this is the formal F11 task entry, not merely a standalone note.
- Detailed specification: [VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md](VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md), including ChatGPT in-chat artwork generation, template / anchor / occlusion rules, genre packs, seeded appearance JSON, manifest / provenance, asset constraints, save compatibility and visual QA. Its staged tasks are V11-A through V11-H.
- This is design documentation only. Formal implementation and artwork production remain deferred until F11; F0–F10 order is unchanged. No raster art, compositor, API / WorldState / ScenePlan schema or save changes are included.
- Exact art template, part granularity, catalogue size, asset-pack distribution and bespoke overrides for selected major characters remain open for prototype validation. Current AGENTS.md prohibits committing generated PNG / WebP binaries without a separately approved distribution change.
- Code baseline for this handoff: main `9de79377f60397e938fa315ac0bcfed53e82fdb7`; post-merge main CI for PR #138 passed all three jobs.

## F3-F deterministic rejected outcome integration / F3-G revision fence candidate (2026-12-01)

- PR [#138](https://github.com/dghhjii/Project-Eden/pull/138) merged at `9de79377f60397e938fa315ac0bcfed53e82fdb7`, exact head `48429a5d3e365785afd134bbb817e12acaae4305`, compare 5 ahead / 0 behind, nine files, empty reviews/threads. PR CI [46586035461](https://github.com/dghhjii/Project-Eden/actions/runs/46586035461) and main CI [46586245783](https://github.com/dghhjii/Project-Eden/actions/runs/46586245783) all passed (focused 28, full API 695, Web, Windows). Deterministic safe narrative applies to three receipt-backed proposal kinds and rejected movement. It conservatively replaces the whole draft on unconfirmed outcomes; fully matched drafts remain. This is not general semantic verification or a complete outcome-only contract.
- Candidate `feature/f3-g-rejected-turn-revision-fence`: typed primary transition status explicitly rejects non-advancing/incorrect target revision or failed historical validation; both APIs return 409 before background execution for rejected primary transitions and check post-background revision. Saved API rejects mismatched stored revision before provider work; atomic append rejects nonmatching candidate revision after generation and identity checks. Normal per-proposal rejection within a successfully advancing turn remains distinct from whole-transition rejection. Five lifecycle regressions cover duplicate history, persisted revision mismatch, wrong repository candidate revision, and background mismatch, including unchanged ledger and retry. Initial run [46586601405](https://github.com/dghhjii/Project-Eden/actions/runs/46586601405) exposed a mock signature error for ephemeral path; fixed. Run [46586720390](https://github.com/dghhjii/Project-Eden/actions/runs/46586720390) focused 28 + 5 passed, full 699 passed / one failed because extension persistence test fixture incorrectly submitted revision 0 as turn 1; fixed the fixture and asserted restored revision, not production guard. Corrected code head `11e5f591b1fa4f1d34ad171348be974989056c6b`; final exact-head CI required. No actual user saves, schema changes, F4 work, or live provider calls.
- F3 remains open. Next independent F3-F slice: audit local rule narrative's event-ID-only lookup against pre-existing/future events and bind to actual accepted rule occurrence. Remaining required audit/implementation: broader typed accepted outcomes and outcome-only narrative ownership, JEV proposal-only candidate ownership, legacy direct effect provenance/atomic grouping, malformed stale runtime projection compatibility. Do not use green tests to assert untested guarantees. Real provider/cache/billing validation and empirical actual-user-save compatibility remain separate; no F4 until F3 evidence recheck.

- Concurrent main advance to `027abec83c0e81e919175466511cd99334070363` via unrelated #136 F11 documentation preserved in full; merge synchronization only. Corrected code push [46587005218](https://github.com/dghhjii/Project-Eden/actions/runs/46587005218) API focused 28 + 5 and full 700 passed / 1 warning, Web success, Windows cancelled by superseding head; not a complete gate. Fresh exact-head CI required.

## F3 integration handoff — verified #137–#140 (2026-12-01)

All four code integrations have been independently rechecked. This supersedes candidate/pending wording in earlier historical entries, which remains preserved for traceability. F11 design-only #136 remains intact; no visual implementation or F4 work.

| PR / scope | Exact head | Merge SHA | PR CI | Post-merge main CI | Full API |
|---|---|---|---|---|---|
| [#137](https://github.com/dghhjii/Project-Eden/pull/137) Proposal occurrence receipts | `5843a81677d14e35e7ddaa2139a92c942a6c9c9b` | `25f95c6a7c41d55d2c0391adf0c7030423f00aa7` | [46585216198](https://github.com/dghhjii/Project-Eden/actions/runs/46585216198) | [46585410296](https://github.com/dghhjii/Project-Eden/actions/runs/46585410296) | 690 passed |
| [#138](https://github.com/dghhjii/Project-Eden/pull/138) Deterministic rejected-outcome narration | `48429a5d3e365785afd134bbb817e12acaae4305` | `9de79377f60397e938fa315ac0bcfed53e82fdb7` | [46586035461](https://github.com/dghhjii/Project-Eden/actions/runs/46586035461) | [46586245783](https://github.com/dghhjii/Project-Eden/actions/runs/46586245783) | 695 passed |
| [#139](https://github.com/dghhjii/Project-Eden/pull/139) Whole-turn revision fencing | `bd53f99f60739d39fcf2b47a83f11b86a4bc8706` | `c73ee5a86ffbf0cdfc24c521149e5b77709ef2b3` | [46587318858](https://github.com/dghhjii/Project-Eden/actions/runs/46587318858) | [46587546108](https://github.com/dghhjii/Project-Eden/actions/runs/46587546108) | 700 passed |
| [#140](https://github.com/dghhjii/Project-Eden/pull/140) Local rule accepted execution receipts | `497bdee575f871ec153c68828f9e49ff38ed3fa3` | `196b5dd5dc31dc5c512d4a519cb3340d1983feed` | [46588758170](https://github.com/dghhjii/Project-Eden/actions/runs/46588758170) | [46588966256](https://github.com/dghhjii/Project-Eden/actions/runs/46588966256) | 711 passed |

- All listed PR and post-merge main runs completed with API / Web / Windows success; API carries the existing single warning. #139 precise compare 9 ahead / 0 behind, 11 files, empty reviews/threads; concurrent F11 docs preserved. #140 compare 7 ahead / 0 behind, seven code/test/CI files, no review submissions or unresolved threads; initial push 46588671205 and exact PR run 46588758170 passed API focused narrative 39 and revision 5, full 711. Main run 46588966256 repeated 39 + 5 / 711 and Web/Windows success. Source changes confined to `main.py`, `services/state_transition.py`, `services/decision_router.py`, `services/narrative_consistency.py`, `tests/test_state_engine.py`, `tests/test_api.py`, `.github/workflows/ci.yml`.
- Local rule route now consumes `RuleActionAcceptance` generated after actual settlement/event creation: rule definition ID, invocation-local proposal index/content, executor-correlated action/proposal IDs, typed outcome, retained event summary and actor/targets/location. `finalize_local_action_turn` runs after background simulation and requires current invocation eligible event, actual source action, matching occurrence, unique retained record and typed success. No inference from substring or ID alone. Failure or missing/altered evidence uses the shared #138 safe renderer. Rule failure still preserves accepted costs/effects/time; no rollback of already accepted facts merely because evidence is no longer retained. `test_local_rule_acceptance_receipt_real_transition`, `test_local_rule_acceptance_receipt_cannot_be_reused_for_altered_proposal_or_final_event`, `test_local_rule_acceptance_receipt_controls_saved_narrative` cover eleven added cases, actual state transition and saved API, preserved historical causal reference and subsequent genuine rule event reference. No event-ID migration, storage/wire schema change, extra provider call or actual user-save operation.
- Scope boundary: local deterministic rule route only; generic model-proposed rule action narration, broader typed outcomes for all effect categories, source alias collisions, legacy direct effect provenance/atomic grouping, and JEV proposal-only ownership are not certified by these tests. Existing independent runtime metadata malformed stale-projection compatibility needs audit. Real provider and real user-file empirical acceptance remain separate. F3 remains open; do not enter F4.
- Single next task: audit remaining typed accepted outcome coverage, beginning with generic model-proposed rule action narration and its rejection/accepted-failure/altered-evidence path; choose a smallest required independent regression/implementation slice. Do not redesign the coordinator or advance phases.

## F3-F model rule receipts and F3-A JEV proposal ownership — verified #142 / #143 (2026-12-01)

| PR | Exact head | Merge SHA | PR CI | Post-merge main CI | API |
|---|---|---|---|---|---|
| [#142](https://github.com/dghhjii/Project-Eden/pull/142) Model rule outcome/narrative | `568808dc7c61e717de743cca5cff81ed373118ae` | `cea4b58a8894405800cc1fbec5ec67d6508e608d` | [46591169523](https://github.com/dghhjii/Project-Eden/actions/runs/46591169523) | [46591410103](https://github.com/dghhjii/Project-Eden/actions/runs/46591410103) | 719 passed |
| [#143](https://github.com/dghhjii/Project-Eden/pull/143) JEV ownership boundary | `b55d81a1111968a12961dcd9689f2d3b68ff7878` | `3b41f325da2bb953114cdf1d6a4e85988d4a4a03` | [46592744370](https://github.com/dghhjii/Project-Eden/actions/runs/46592744370) | [46592981941](https://github.com/dghhjii/Project-Eden/actions/runs/46592981941) | 723 passed |

- Both exact PR and post-merge main workflows independently verified API / Web / Windows success. #142 covers fake model rule proposals with success, blocked/invalid target, accepted execution failure, historical ID conflict, replaced/removed background evidence and partial acceptance; shared receipts and conservative narrative fallback preserve legally settled costs/time/effects. This is not general successful free-text semantic validation.
- #143 final compare 7 ahead / 0 behind, six files: `.github/workflows/ci.yml`, `apps/api/app/main.py`, `services/jev_simulation.py`, `services/social_transition.py`, `services/state_transition.py`, `tests/test_jev_simulation.py` (service paths under apps/api/app). No reviews or review threads; final PR and main logs show focused narrative 47, revision 5, JEV 4, full API 723 / 1 warning. Main branch metadata showed protected=false and rulesets empty; detailed protection endpoint 403 for app integration, no bypass used.
- JEV now generates typed internal `SocialSimulationProposal` only, not a modified WorldState. Both API entries use the thin F3 social-transition bridge; StateTransitionService owns accepted world effects, evaluation markers and diagnostic decision records. Independent runtime usage remains recorded for an attempted call; diagnostic tendencies are not accepted action facts. Same-turn/day/minute and exact candidate digest fence stale/repeated batches; shared historical duplicate/cycle/time preflight rejects corrupt candidates before world writes, including empty batches. Existing individual proposal filtering and trusted NPC relationship validation remain. No second time advance or full F4 coordinator.
- Tests prove no candidate mutation before acceptance, rejected invalid action cannot become an event/effect, successful faction effect exactly once with causal evidence, duplicate and same-clock stale rejection, corrupt history, budget skip, both actual API bridges with a fake JEV client and persisted reload. A real accepted background event with text identical to an unaccepted player proposal cannot authorize its narration. No real provider, actual user saves, schema or migration changes.
- Next single independent F3 slice: audit legacy direct effect provenance / single-action atomicity, starting with player relationship changes. The raw legacy relationship, inventory and flag loops apply separately; determine a minimal source/acceptance correlation consistent with existing compatibility semantics before implementation. Do not treat unrelated direct deltas as one typed action without evidence. After this, audit malformed stale runtime projections, then complete typed outcome coverage and formal F3 exit review. F3 remains open; no F4. #48 historical draft and #136 F11 docs unchanged.

## F3-C player relationship provenance — verified #145 (2026-12-01)

- Code PR [#145](https://github.com/dghhjii/Project-Eden/pull/145) merged at `ccef5557e415a362de3c3f40925924d868deeaf4`, base `3c5651bc7d53cc9932f0b02c8ce87c291b21bc49` (#144 docs, verified main CI 46593664311), exact head `1a121e0803f2a92939a382812e2d877e324327ce`. Compare 3 ahead / 0 behind; 11 reviewed code/test/CI files, no reviews or review threads. Exact-head PR CI [46595667801](https://github.com/dghhjii/Project-Eden/actions/runs/46595667801) and post-merge main CI [46595924618](https://github.com/dghhjii/Project-Eden/actions/runs/46595924618) both completed with API / Web / Windows success: focused relationship 36, narrative 47, revision 5, JEV 4, full API 757 passed / 1 warning. Branch metadata protected=false and rulesets empty; detailed branch protection endpoint 403 for integration, no bypass.
- Regression-first [46595181398](https://github.com/dghhjii/Project-Eden/actions/runs/46595181398) reproduced ungrounded/wrong-target/historical/duplicate relation writes (26 failed / 4 passed; duplicate cumulative 17 instead of 7). Intermediate implementation [46595450085](https://github.com/dghhjii/Project-Eden/actions/runs/46595450085) passed state-transition tests but six new API tests incorrectly expected 200 for committed-request replay; corrected to existing 409 request_already_committed + reload contract without weakening production idempotency. Final 34 additional API cases relative to #144.
- `RelationshipChange.source_event_id` optional for old proposal shape; explicit source is an unambiguous proposal alias or canonical ID of a newly accepted current-invocation story event or player-involved interaction. Require consecutive primary revision, uniquely identified distinct protagonist/target, both accepted participants and knowers, trusted time, valid target record revision, no historical/future/rejected/colliding source. Missing source may be inferred only when exactly one declared and accepted qualifying source exists with no competing rule proposal; an invalid explicit source cannot fall back. Each canonical source applies at most once per target; distinct sources/targets can settle independently. Locationless story events retain the existing remote/non-spatial acceptance contract; not a new physical-presence guarantee. No implicit direct player relationship effect from rule/faction/NPC-only actions. Fallback no longer invents a relation to the protagonist themself, since it has no resolved distinct target; existing saved relationship values remain intact.
- Additive `RelationshipRecord.evidence_event_ids` (default empty, bounded last 16 and pruned with retained events), typed legacy relationship projection and optional Web type; WorldState v13 / SQLite v5 remain unchanged. `PlayerRelationshipAcceptance` binds proposal ordinal/content, canonical event and actual settled values. Both real API paths validate the receipt and final snapshot after background work; invalid/replaced/removed evidence discards unconfirmed prose without rolling back already accepted scores. This proves structural source/settlement consistency, not complete successful free-text semantic verification or unbounded historical provenance. Updated versioned story prompt and stable-prefix regression. Old-format read, valid legacy clamp, detached state, historical causal link, source alias collision, invalid participants, ambiguous targets, once-only settlement, saved reload and duplicate-request preflight covered with deterministic fake model and disposable SQLite only.
- Changes: `.github/workflows/ci.yml`; `apps/api/app/schemas.py`, `compat/legacy_relationships.py`, `services/state_transition.py`, `services/state_engine.py`, `services/narrative_consistency.py`, `services/prompt_builder.py`; `apps/api/tests/test_player_relationship_evidence.py`, `test_state_engine.py`, `test_prompt_builder.py`; `apps/web/src/types.ts`. No real provider, actual user files, SQL migration, F4 or F11 work.
- Next single independent F3 slice: audit legacy inventory additions/removals for accepted source provenance and atomic grouping (including conflicting/invalid additions, removals, replay and unrelated accepted events); preserve explicitly supported compatible behavior without authorizing ungrounded writes. Follow with flags, remaining malformed stale runtime compatibility, complete typed transition outcomes and formal F3 exit evidence review. Do not assume all direct-effect atomicity is now solved. F3 remains open; no F4.

## F3-C inventory provenance and per-source atomicity — verified #147 (2026-12-01)

- Code PR [#147](https://github.com/dghhjii/Project-Eden/pull/147) merged at `b98398e0028236a5c2f478bcb2772776ecce418c`, base `753564f4daa6da85eb5988184c52189413399b36` (#146 handoff; exact post-merge CI 46596455022 all green), exact head `8152f9a309033dffce00e0a8d73635d01ab00884`. Compare 3 ahead / 0 behind, ten reviewed code/test/CI files, no review submissions or unresolved threads. Exact [PR CI 46598409509](https://github.com/dghhjii/Project-Eden/actions/runs/46598409509) and [post-merge main CI 46598637381](https://github.com/dghhjii/Project-Eden/actions/runs/46598637381) both completed with API/Web/Windows success: inventory 57, player relationship 36, narrative 47, revision 5, JEV 4, full API 807 passed / 1 warning. Branch metadata protected=false, rulesets empty; branch protection detail endpoint 403 (integration permission), no bypass.
- Regression-first [46597786781](https://github.com/dghhjii/Project-Eden/actions/runs/46597786781) reproduced ungrounded additions/removals, partial writes, duplicate quantities, capacity clipping and unconfirmed narrative (37 failed / 10 passed). Initial implementation [46598073140](https://github.com/dghhjii/Project-Eden/actions/runs/46598073140) API 797 passed / 1 warning, inventory 47, Web successful; final hardened head adds ten cases. Final full API count +50 relative to #146.
- Entry audit: StoryDirector StateDelta and compatibility facade converge on StateTransitionService for both APIs. The former independent legacy inventory add/remove loops were the direct writers; rule actions operate on generic attributes, group actions on group resource levels, JEV social proposals and deterministic fallback do not produce player inventory deltas, and legacy resource projection is read-only. No rule/social engine migration.
- Each inventory-bearing story event now declares exact `inventory_effects` (item ID, add/remove, quantity for add; full-stack remove). `InventoryAddition.source_event_id` and typed `InventoryRemoval` reference the current proposal alias, not historical/canonical guessed IDs. Old source-less addition objects and removal strings remain accepted only when uniquely bound to a matching structured current declaration; missing IDs retain the generated-ID convention if exactly declared. Completely unannotated old outputs have insufficient source evidence and are rejected, rather than inferred from prose. Reject duplicate/normalized/cross-kind aliases, ambiguous historical causes, invalid current revision or owner, unaccepted causes, absent/unknown/remote participants, wrong/missing location, conflicting item name, nonexistent removal, duplicate item within one group, overflow, and ambiguous coexistence with a rule action. Different valid groups settle independently; historical causal links may support a new accepted source, not authorize another inventory write directly.
- `services/inventory_transition.py` binds effects and calculates a detached candidate for each source event; source event and complete group commit together only after successful validation. Existing stacks can increase up to 99 and valid removal deletes the full stack; overflow rejects the group instead of clipping, and final capacity <=100 permits exchange at full capacity. Same item can settle across distinct valid events, but not twice in one event. Source event retains actual typed `InventoryEffectRecord` (owner, item, operation, name, before/after quantity); default empty on old saved events, bounded by existing event retention. `InventoryAcceptance` binds exact effect ordinal/content, source occurrence and final item snapshot including absence; both API paths reconcile final evidence after social simulation, discarding unconfirmed draft narration if an effect, source event or final item snapshot fails verification. Old saved inventory values preserved, additive WorldState v13 event field and Web optional type; SQLite v5 unchanged. Shared turn-level clock/movement cannot be attributed to a particular legacy inventory group; broader action-envelope atomicity, other direct effects, free-text semantic correctness and unlimited history are not certified. Versioned story prompt updated and stable prefix tested.
- Deterministic real state-transition and both actual API paths: no/mismatched/historical/rejected sources, stale facade, duplicate requests, invalid source aliases and causal conflicts, missing removal after staged addition, independent partial acceptance, stack and capacity boundaries, full-capacity exchange, sequential same-item effects, persisted acquisition then exchange/removal and reload, final event/inventory mismatches, legacy saved state and legacy resource projection. Temporary SQLite and fake providers only; no real model/provider, user files, schema version migrations, F4 or F11 work.
- Changed files: `.github/workflows/ci.yml`; `apps/api/app/schemas.py`, `services/inventory_transition.py`, `services/state_transition.py`, `services/narrative_consistency.py`, `services/prompt_builder.py`; `apps/api/tests/test_inventory_evidence.py`, `test_state_engine.py`, `test_prompt_builder.py`; `apps/web/src/types.ts`.
- Next single independent F3 slice: audit legacy world flags set/remove source provenance and action-level acceptance/atomicity, distinguish unrelated effects from an explicitly shared action, and preserve supported old formats/saved values without authorizing ungrounded writes. Then audit malformed stale RuntimeMetadata/WorldState projections, complete remaining typed outcome coverage and formal F3 exit evidence review. Do not enter F4 until every mandatory F3 exit criterion is rechecked. #48 historical draft and #136 F11 docs unchanged.

## F3-C world flag provenance and shared inventory/flag atomicity — verified #149 (2026-12-01)

- Code PR [#149](https://github.com/dghhjii/Project-Eden/pull/149) merged at `34ed1615e80925c8a0e5b5faec9ac1cd2e3fcdd8`, base `0bbe31f08ad065262bd9676a8bd99a0e02251920` (#148 documentation; post-merge CI 46599205388 all green), exact head `15f18aaccd712ef7eaa86f5e7ed3d21c50f84818`. Compare 3 ahead / 0 behind, twelve reviewed code/test/CI files, no review submissions or unresolved threads. Exact [PR CI 46600733140](https://github.com/dghhjii/Project-Eden/actions/runs/46600733140) and [post-merge main CI 46600984174](https://github.com/dghhjii/Project-Eden/actions/runs/46600984174) both completed API/Web/Windows success: world flag 53, inventory 57, relationship 36, narrative 47, revision 5, JEV 4, full API 860 passed / 1 warning. Branch metadata protected=false; rulesets empty; protection detail endpoint 403 (integration permission), no bypass.
- Regression-first [46600294693](https://github.com/dghhjii/Project-Eden/actions/runs/46600294693): 44 failed / 3 passed, including ungrounded writes and partial effects. Initial implementation [46600504206](https://github.com/dghhjii/Project-Eden/actions/runs/46600504206): flag 47 passed; full API 851 passed / 3 failed because lifecycle fake StoryDirector still proposed source-free flag writes. The mock now emits a valid event and matching flag declaration; existing transactional failure/retry/concurrency/restore assertions remain. Final hardening adds six cases for cross-effect missing declarations, implicit shared relationship conflict, sequential values and explicit removal from oversized old maps. Full API +53 relative to #148.
- Entry audit: both real APIs and compatibility facade converge on StateTransitionService. StoryDirector proposes legacy flags_set/remove; JEV/social proposals, fallback and current RulePackage engine do not produce independent flag writes. Replaced direct set/remove loops and removed silent end-of-turn eviction. WorldState remains authoritative; no new writer or migration.
- Source contract: a current story event proposal declares complete `flag_effects` with key, operation and exact normalized value (set only). `WorldFlagUpdate.source_event_id` and typed `WorldFlagRemoval` bind a current proposal alias; old set objects and remove strings are accepted only if uniquely matched to a structured current declaration. Require advancing revision, actual protagonist and location, actual presence/knowledge of declared participants, valid unambiguous accepted causal references and unique source identity. Reject unknown/unmatched/missing declarations, duplicate keys, conflicting operations, invalid keys, nonexistent removals, historical/ambiguous aliases and invalid sources. No new closed flag registry: new genre-neutral keys can be proposed if structurally bound to a valid story action; this is not free-text semantic proof.
- `services/flag_transition.py` prepares a detached flag candidate. For one source event with both inventory and flag declarations, the service validates both candidate groups before committing either, persists both actual effect lists on the accepted event, and issues exact typed receipts. Explicitly claimed but undeclared cross-effect writes cannot leave partial acceptance. Independent source events settle independently, including sequential updates to the same key in distinct events. Same-source flag/relationship mixtures are conservatively rejected (also ambiguous source-less relationships involving a declared participant) because the relationship legacy phase is not yet a shared atomic lifecycle; unrelated relationships remain legal. Shared rule action/legacy flag turns are rejected. This is not a general mixed-effect action executor.
- `WorldFlagEffectRecord` stores backend-settled key/operation and before/after values (None means absence, not empty string). `FlagAcceptance` binds exact effect ordinal/content and source occurrence; both API narrative reconciliation paths check retained source event and latest actual flag value/absence after simulation. Rejected/replaced/removed sources or mismatched final values discard unconfirmed draft narration. Old saved flags and old event records retain their values; additive default-empty flag_effects and optional Web projection. Capacity 200 enforced on new keys; existing oversized old maps are preserved and explicit removal can reduce size without eviction. WorldState v13 / SQLite v5 unchanged. No real provider, user files or F4/F11 work.
- Actual transition and both API paths covered with deterministic fake provider and temporary SQLite: valid set/remove, old format, absent/incorrect/duplicate declarations, wrong target/location, rejected and historical sources, same revision and request replay, source collision, shared inventory/flag success or either-side failure, independent accepted groups and dependent rejected cause, sequential empty-string/overwrite/remove, old oversized save preservation, full-capacity exchange, persisted set then remove/exchange and reload, replaced/removed final event and altered final flags. Versioned prompt v16 with stable prefix regression.
- Changed files: `.github/workflows/ci.yml`; `apps/api/app/schemas.py`, `services/flag_transition.py`, `services/inventory_transition.py`, `services/state_transition.py`, `services/narrative_consistency.py`, `services/prompt_builder.py`; `apps/api/tests/test_world_flag_evidence.py`, `test_state_engine.py`, `test_prompt_builder.py`, `test_f3_save_lifecycle.py`; `apps/web/src/types.ts`.
- Next single F3 slice: audit malformed/stale RuntimeMetadata and legacy WorldState compatibility projections against v5 authoritative runtime persistence, identifying actual reproducible read/write/recovery inconsistency. Preserve valid legacy data; no gratuitous SQLite/WorldState version changes, live providers or actual user saves. Then audit remaining typed outcome and mixed-effect acceptance gaps (including shared relationship/flag support versus explicit fail-closed restriction), and complete formal F3 exit review against every mandatory criterion. No F4 before review. #48 historical draft and #136 F11 docs unchanged.

## F3-E runtime authority and legacy projection hardening — verified #151 (2026-12-01)

- Code PR [#151](https://github.com/dghhjii/Project-Eden/pull/151) merged at `fc68ec41f203c2311549b237709c5fa4304fc891`, base `b6953297a03a95c101a665dfc64c8408cb0bb2e3` (#150 documentation; post-merge CI 46601533420 all green), exact head `5e347af773ce51decfc4677b3529a604971ed2c0`. Compare 4 ahead / 0 behind, eight reviewed code/test/CI files, no review submissions or unresolved threads. Exact [PR CI 46603978190](https://github.com/dghhjii/Project-Eden/actions/runs/46603978190) and [post-merge main CI 46604244920](https://github.com/dghhjii/Project-Eden/actions/runs/46604244920) both completed API/Web/Windows success: runtime/migration/lifecycle/restore 77, narrative 47, revision 5, JEV 4, relationship 36, inventory 57, flags 53, full API 896 passed / 1 warning. Branch metadata protected=false; rulesets empty; protection detail endpoint 403 (integration permission), no bypass.
- Regression-first [46603236036](https://github.com/dghhjii/Project-Eden/actions/runs/46603236036): 23 failed / 41 passed, reproducing malformed legacy projection validation before authority, metadata rewrite on projection repair, invalid/future/duplicate/nonfinite authority handling, stale commit and recovery failures. Initial fix [46603457265](https://github.com/dghhjii/Project-Eden/actions/runs/46603457265): storage 64 / full API 883 passed; continuation hardening [46603703843](https://github.com/dghhjii/Project-Eden/actions/runs/46603703843): storage 71 / full API 890 passed; final 77 / 896. Full API +36 relative to #150.
- Contract authority: master plan §0.7 and #130/#131, SQLite v5 `game_sessions.runtime_metadata_json` non-NULL is authoritative for usage/ledger/budget; only SQL NULL permits legacy import, never JSON null or incomplete data. `decode_runtime_snapshot` validates complete versioned non-NULL metadata before replacing exactly nine redundant legacy usage/budget fields; repairs absent, stale, malformed or nonfinite projection values without reserializing authoritative bytes, changing updated_at, or touching valid fictional facts. Reject invalid JSON text, unsupported versions and malformed non-runtime fields rather than invent a world snapshot. `get_session` keeps a SQLite write lock across read/repair and retains CAS; failed repair rolls back. Invalid persisted snapshots return HTTP 409 before routing.
- Authority parsing rejects duplicate JSON keys, invalid/nonfinite or out-of-float-range money, incomplete nested budget/ledger, unsupported versions and non-text SQLite payloads. Legacy import uses the existing typed adapter, preserving historical cumulative counters independently of bounded ledger. No repricing or reconstruction of historical totals. Restore validates the authority/projection boundary in the disposable backup before replacing the live database; preserves legacy NULL import on first load. A valid non-NULL authority can repair stale/malformed projection after restore; malformed authority, unsupported WorldState version, invalid structural non-runtime state, invalid legacy runtime fields or SQLite BLOB JSON payload is rejected without changing the live database/restore epoch. Restore remains a runtime/projection and structural check, not a general semantic validation of every fictional fact; legacy NULL backup rows retain v3/v4 schema-only restore compatibility for non-runtime content.
- Commit: saved API supplies the exact expected typed runtime snapshot captured at load; same-revision authority changes or disappearance into NULL are rejected. Under the final write lock, both typed and legacy candidates must prove bounded append continuity, current-turn added ledger entries, and exact cumulative cost/spend/unpriced counters from prior authority; tracking epoch cannot be rewritten. Valid budget policy refresh remains possible. If a direct legacy caller commits before first read, derive and validate prior runtime from the stored NULL-row projection, not candidate; import and turn commit are one transaction. Existing request idempotency, revision/restore-epoch guards and rollback remain. Historical fixture setup now explicitly imports historical counters rather than representing hundreds of old calls as one new turn; rollback fixture exercises a real incremental call. Added deterministic tests for 500-entry retention, stale/forged counters, same-revision conflicts, direct NULL import/rollback, malformed projection and corrupt restore. All test databases temporary, no actual user files or provider calls. SQLite v5 and WorldState v13 unchanged.
- Changed files: `.github/workflows/ci.yml`; `apps/api/app/compat/legacy_runtime.py`, `database.py`, `domain/runtime.py`, `main.py`, `repositories/sessions.py`; `apps/api/tests/test_f3_save_lifecycle.py`, `test_runtime_metadata_persistence.py`.
- Next single F3 code audit: complete typed transition outcome and mixed-effect acceptance boundaries. Start by tracing remaining legacy effects (including the explicit same-source relationship/flag fail-closed restriction) through the current accepted-source receipts, actual state transition, narrative and both API paths. Select a reproducible mandatory F3 gap and a minimal tested slice, without generalizing the entire executor, introducing F4 TurnCoordinator, or changing persistence versions. Recheck all F3 exit criteria afterward; no F4 before formal review. Historical #48 draft and #136 F11 docs unchanged.

## F3-C shared player relationship/inventory/flag action atomicity — verified #153 (2026-12-01)

- Code PR [#153](https://github.com/dghhjii/Project-Eden/pull/153) merged at `27e87b5030fb3932e9d09ceb1aedbeb2d8b534ff`, base `d62f15ca3afee726d091dfb1051c82a1e5344684` (#152 docs; main CI 46604845610 all green), exact head `acb8fce482b41df942cefa621a9f372077050adc`. Compare 2 ahead / 0 behind, four reviewed files, empty review submissions and unresolved threads; exact [PR CI 46606385546](https://github.com/dghhjii/Project-Eden/actions/runs/46606385546) and [post-merge main CI 46606685787](https://github.com/dghhjii/Project-Eden/actions/runs/46606685787) both API/Web/Windows success. API 937 passed / 2 skipped / 1 warning (+41 passes; skips are inapplicable inventory-only flag failure and flag-only inventory failure combinations). Focused mixed/flag 94 passed / 2 skipped; inventory 57, player relationship 36, narrative 47, revision 5, JEV ownership 4, runtime/persistence 77. Branch protected=false; rulesets empty; detail endpoint 403, no bypass.
- Regression-first [46606277068](https://github.com/dghhjii/Project-Eden/actions/runs/46606277068): 18 failed / 76 passed / 2 skipped on focused suite. Shared inventory/relationship action could partially settle; valid flag/relationship action was conservatively rejected. Fix binds relationship proposal ordinals to structured inventory/flag story source, explicit raw/canonical alias or uniquely declared legacy participant pair, before source acceptance. Stage detached relationship candidates and enforce distinct actual participant/knowledge, prior revision and unique target/evidence/capacity; stage inventory and flag candidates; commit event and all three effect families only if every claimed effect passes. Ambiguous legacy source fails closed. Mixed effects never run again in late relationship phase. Other independent accepted sources retain independent settlement. Mixed sources execute in accepted story-event order; other legacy relationship effects retain their post-event phase and list order. Narrative latest relationship state uses actual receipt emission order, not proposal ordinal order. Standalone new relationship capacity now guarded too. Prompt version v17.
- Test evidence: valid two/three-family, explicit/implicit/canonical source, duplicate/invalid targets, stale/duplicate prior record, capacity, ambiguous/historical source, mismatched declared item/flag, independent valid source after failure, clamping and receipt ordering. Temporary saved API fixture with mocked routing/director/social: successful all-effects, rejected all-effects, duplicate, stale candidate, insert failure rollback and same-request retry, rejected action then new-request retry, persisted state/ledger and API response equality. Actual provider usage incurred in a valid committed turn is retained even if fictional action rejected; failed persistence does not commit ledger. No real provider/save, SQLite v5 / WorldState v13 unchanged.
- Scope: candidate receipts are invocation-local, not a durable commit token. Saved API emits success only after append_turn transaction completes. Shared action grouping here covers player relationships linked to a structured inventory/flag story event, not every acceptance-after-event knowledge/goal/task/plan effect. Those effects may legitimately cite a historical source, so evidence citation alone does not imply same-action atomic group. No full F3 exit certificate.
- Changed files: `apps/api/app/services/state_transition.py`, `narrative_consistency.py`, `prompt_builder.py`, `apps/api/tests/test_world_flag_evidence.py`.
- Next independent F3 slice: audit typed accepted outcome and narrative coverage for remaining legacy post-event effects. Current code validates memory/goal/task source and state rules but does not emit their typed receipts to narrative reconciliation. Begin with a reproducible rejected or ambiguous effect whose narrative is incorrectly retained (e.g. task/goal or memory), bind actual accepted occurrence and final record, preserve legitimate historical evidence, test both APIs and persisted rollback/replay. Then audit NPC plan/action and any remaining required effects, recheck all formal F3 criteria. No F4 coordinator or schema migration, historical #48 and F11 #136 unchanged.

## F3-F NPC memory, goal and task accepted outcomes — verified #155 (2026-12-01)

- Code PR [#155](https://github.com/dghhjii/Project-Eden/pull/155) merged at `5fbabea124ea3300ca6b2c2cb8e192079a1543dd`, base `576ee164a5ff0e7a86f81b2ab293639bdb0fcfc1` (#154 docs; exact [post-merge main CI 46607964683](https://github.com/dghhjii/Project-Eden/actions/runs/46607964683) all green), exact head `1bf37fcb86f35ce3de3c794e7dce6528ef19de71`. Compare 3 ahead / 0 behind, four reviewed files, empty reviews/threads; exact [PR CI 46608856797](https://github.com/dghhjii/Project-Eden/actions/runs/46608856797) and [post-merge main CI 46609139819](https://github.com/dghhjii/Project-Eden/actions/runs/46609139819) completed API/Web/Windows success. API 967 passed / 2 skipped / 1 warning (+30 passes); new post-event suite 30 passed. Narrative 47, revision 5, JEV ownership 4, relationship 36, inventory 57, mixed/flag 94 passed / 2 skipped, runtime/persistence 77. Branch protected=false; rulesets empty; protection detail 403, no bypass.
- Regression-first [46608305528](https://github.com/dghhjii/Project-Eden/actions/runs/46608305528): 19 failed / 939 passed / 2 skipped on full API; reproduced rejected or ambiguous memory/goal/task effects presented as successful narrative and alias collision with rejected occurrence or historical event. First fix [46608444251](https://github.com/dghhjii/Project-Eden/actions/runs/46608444251) API 958 passed, focused 21; final hardening 30 / 967. Source lookup now rejects conflicting raw/canonical aliases, including duplicate and normalized canonical IDs, cross-kind collisions and historical shadowing, before applying these three effect families. Valid historical and current evidence remain eligible, with existing knowledge/time checks preserved. Duplicate prior goal/task record or future record revision fails closed. No gratuitous event or storage version migration.
- `PostEventAcceptance` is an immutable invocation-local receipt emitted at the actual memory insertion, goal mutation or task insertion/update, with kind, exact proposal ordinal and JSON, source ID and JSON, stable record key and resulting record JSON. Retained historical sources are allowed for these receipts, not for new-event/action receipts. Both real API paths already pass the exact receipts and original accepted event set to final narrative reconciliation after background social transition. Final guard checks exact occurrence, eligible retained source and actual unique final record, using last accepted receipt for sequential updates to the same key. Missing, duplicated, rejected, replaced or altered evidence/record causes deterministic safe narrative rather than retaining unsupported model draft; independent valid effects remain settled. This is not a durable commit token or a proof of arbitrary prose semantics.
- Tests use deterministic mock route/director/social and temporary SQLite only: valid historical/current/canonical evidence, rejected/private/future/ambiguous evidence, partial goal/task acceptance, duplicate memory, changed final record/source, sequential updates, stale/duplicate goal/task records, both APIs, rollback after SQL insert failure, same-request retry and rejection followed by new request, request replay, persisted state and runtime metadata equality. Saved narrative/ledger only returned after commit. No real provider, personal save, schema change or F4 work.
- Changed files: `.github/workflows/ci.yml`, `apps/api/app/services/state_transition.py`, `narrative_consistency.py`, `apps/api/tests/test_post_event_outcomes.py`.
- Remaining F3 gap: plan creation/status and NPC plan action proposals still lack equivalent outcome coverage in the final narrative guard. Source lookup for plans/action is separate and plan creation inspects proposed goal status before goal settlement; verify actual accepted behavior, particularly whether rejected goal intent incorrectly blocks valid plan creation or a rejected action/plan yields success narration. Select a narrow regression-first slice using existing plan/action facade and legal historical evidence; avoid phase reordering or general F4 coordinator. Audit NPC-NPC relationship, exploration/time and other required evidence boundaries afterward; formally recheck every F3 acceptance condition before exit. #48 historical draft and #136 F11 docs unchanged.

### CI infrastructure handoff — verified #157 (2026-12-01)

Original #156 exact head `61db5c95c27ca0a55b5678c8a4453c1cc8060d08`, [CI 46609570655](https://github.com/dghhjii/Project-Eden/actions/runs/46609570655) attempts 1/2: API success, Web/Windows failed on npm install with Rollup 4.69.2 tarball HTTP 404. No tracked npm lockfile. Independent [#157](https://github.com/dghhjii/Project-Eden/pull/157) changes only `apps/web/package.json` to pin Vite's indirect Rollup to published 4.69.0 via scoped override; other dependency ranges and CI gates unchanged. Exact head `379d614840b72a0a5d70ac81f8fb79b78121a14d`, compare 1 ahead / 0 behind, reviewed one-file diff, empty reviews/threads. [PR CI 46610154784](https://github.com/dghhjii/Project-Eden/actions/runs/46610154784) and [main CI 46610429198](https://github.com/dghhjii/Project-Eden/actions/runs/46610429198) all API/Web/Windows success. New main baseline `94d11b686a2feb12dda5b14cd597bf2f63a10c42` contains #155 unchanged. #156 includes this baseline as second parent, no force-push, docs-only relative diff. Scoped pin resolves observed download failure, not a complete lockfile/reproducibility policy. Next NPC plan/status/action outcomes; no F4, real provider or user saves.

## 2026-12-01 — #159 NPC plan lifecycle / finite F3 handoff

- [#159](https://github.com/dghhjii/Project-Eden/pull/159) base `f6ea63d358359a0f94b2465debc835f5ce2d8fa7`, branch `feature/f3-plan-lifecycle-outcomes`. Regression-first [46612798745](https://github.com/dghhjii/Project-Eden/actions/runs/46612798745) full API 40 failed / 967 passed / 2 skipped; first fix [46613022533](https://github.com/dghhjii/Project-Eden/actions/runs/46613022533) 1007 API passed; actual accepted goal ordering and API/SQLite [46613513443](https://github.com/dghhjii/Project-Eden/actions/runs/46613513443) all platforms success 1017 API passed; latest code head `27de60a2282d6f683ebc51227226790ce43d565c` [46614279135](https://github.com/dghhjii/Project-Eden/actions/runs/46614279135) all API/Web/Windows success, full 1024 passed / 2 skipped / 1 warning, 87 post-event/plan regressions. Final code+docs head and merge/main CI to be recorded in PR conversation after actual verification, not asserted here in advance.
- Changed `state_transition.py`, `narrative_consistency.py`, `jev_simulation.py`, `test_plan_outcomes.py`, CI and necessary documentation. Plan creation uses actually accepted goal updates, defers action-dependent goal suffix in per-goal order; canonical/historical source checks, unique prior plan and step revision, exact plan creation/status/action receipts, accepted action event and final plan/travel/evidence; blocked attempt uses deterministic failure outcome. StoryDirector and JEV share one plan-action per NPC / one faction action per faction per turn across actual accepted actor events. Direct NPC-NPC relationship and invalid exploration/location declarations cannot authorize narrative; JEV duplicate pair update rejected. Tests cover typed NPC/protagonist compatibility, mixed sequential records, failed source, state/API/rollback/stale/replay/retry, independent valid action after rejection, runtime equality. No real provider/user saves or persistence version change.
- Complete 20-field + actual write/API checklist and test paths: [F3_ACCEPTANCE_MATRIX](F3_ACCEPTANCE_MATRIX.md), now primary finite F3 exit navigation. O1/O2 explicitly open; next group early source alias and protected causal/knowledge claim consistency, not a new architecture. #158 plan v1.0.1, AGENTS and architecture retained; #48 historical draft and #136 F11 unchanged. No F4 work.

## 2026-12-01 — #160 O1/O2 有限退出复核 / 下一阶段交接

- [#160](https://github.com/dghhjii/Project-Eden/pull/160) base `245040bc3f3d8a68f3f80624e90089fc383c146b`，branch `feature/f3-source-claim-integrity`。回归先行 [46616522965](https://github.com/dghhjii/Project-Eden/actions/runs/46616522965) 24 failed / 1035 passed / 2 skipped，证明早期来源冲突和被过滤/最终变化的结构化声明仍授权草稿。第一修复 [46616784053](https://github.com/dghhjii/Project-Eden/actions/runs/46616784053) API 1059 passed；扩大覆盖 [46617377206](https://github.com/dghhjii/Project-Eden/actions/runs/46617377206) 证实正常日程 216 事件导致同轮势力双结算（其余 5 个失败为 fake 未同步 v13 投影）；修复候选 `9cb63dcb6a21c017a51a3c8c657d3bf3b99e7c76` [46617590794](https://github.com/dghhjii/Project-Eden/actions/runs/46617590794) 三平台成功，API 1081 passed / 2 skipped / 1 warning，专项 144 passed。上述为开发证据，不是最终验收；最终含文档 head / 合并 main 的真实结果与 F3 exit 一次记录于 #160 最终 PR 评论。
- [F3_ACCEPTANCE_MATRIX](F3_ACCEPTANCE_MATRIX.md) 将 #159 已验收 C 转 P，O1/O2 逐路径复核并记录五条退出条件，200 事件保留上限保留、本轮行动身份不被正常日程挤掉。事件/直接父证据回执为 invocation-local；不声称验证任意自由文本或真实模型。未修改 DB schema、provider 或真实用户存档。F4-A 范围与验收见 ROADMAP；未启动 F4 代码。

## 2026-12-01 — F4-A candidate TurnCoordinator

- 基线：`6c5028043f71a970afd4e7536884d2a3601ef2e6`，branch `feature/f4-a-turn-coordinator`，[PR #161](https://github.com/dghhjii/Project-Eden/pull/161)。#160 的最终验收记录已独立核对；历史 Draft #48 不是待执行需求，#136 F11 不动。最终 exact-head、合并后 main CI 与 F4-A 判定一次记录于 #161 最终评论；若门槛已满足并有该正式记录，则直接推进下一 F4 切片，不重复本工作。
- 授权下工程选择：应用层单一 `coordinate_turn` 与内部 `CandidateTurn` / `TurnRejected`；兼容 async adapter 参数注入保留当前 fake/mock 钩子，不引入完整 Provider Port。两个 API 复用 primary acceptance、runtime usage/budget、social transition、revision fence、receipt-based reconciliation 和 scene normalization。保存回合仍使用 typed runtime 独立权威、原路由及 repository 最终提交，ephemeral 保留直接 StoryDirector / legacy projection；不改变响应 schema 或 SQLite。
- Changed files: `apps/api/app/main.py`, `apps/api/app/services/turn_coordinator.py`, `apps/api/tests/test_turn_coordinator.py` and this handoff / ROADMAP / FOUNDATION_CONTRACTS. New fake-only two-API parity, budget, route differences, exception/revision and usage continuity tests, local success/failure, and real social bridge with fake JEV disabled/accepted/stale cases; existing F3 tests untouched, full CI required including accepted/rejected proposals, JEV accepted/stale, final evidence and request/restore/rollback regressions. No local test execution in connector; actual PR/main CI results and exact integration references recorded in PR conversation after verification. No real provider or actual user save; no new schema, dispatcher, scheduler or gameplay.
- Next: verify exact candidate diff and CI, fix any concrete regression; only after merge and post-merge main CI, proceed to next F4 deliverable (mockable provider contracts and structured task classification/escalation). No additional user decision required within approved scope.

## 2026-12-01 — F4-B shared JEV batch port (candidate)

- Base `74ed7d3e75e01f5c99e54b85dfac020a58253cbe`, branch `feature/f4-b-jev-decision-port`, [PR #162](https://github.com/dghhjii/Project-Eden/pull/162); #161 final integration independently confirmed. Engineering choice: existing consumer-facing async evaluate signature formalized as JevDecisionPort; JevBatchRequest and JevResult shared normalization/parser; deterministic scripted MockJevClient with detached request recording and explicit mock model marker. Router/social/bridge accept an optional port while preserving default constructor and existing mock hooks; coordinator already accepts these adapters, no change to API/repository or provider configuration. Actual real adapter still owns HTTP/45s timeout/config and legacy public exports.
- Preserve request bounds/shape and required response keys; individual malformed objects remain absent (no decision), extras cannot authorize a consumer choice. Shared safe choice extraction rejects non-string/wrong type/non-finite data rather than throwing or authorizing a malformed choice; legacy absent type and valid probability fallback retained. A failed attempted routing invocation with unknown estimate now yields empty usage, so existing coordinator records exactly one unpriced attempted call rather than silently dropping it. Disabled/budget/no eligible calls remain zero. No inference of real billing.
- Changed services: `jev_port.py`, `mock_jev_client.py`, `jev_client.py`, `decision_router.py`, `jev_simulation.py`, `social_transition.py`; `tests/test_jev_port.py` and necessary handoff/contracts/roadmap. Fake-only adapter parity, deterministic replay, malformed cases, consumer/authority tests and both API fixture tests; existing F3/F4-A regressions retained. Initial candidate API/Web passed (1141 passed / 2 skipped / 1 warning); final exact-head three-platform CI pending, no local test execution in connector. Final exact-head and post-merge main results recorded once in [PR #162](https://github.com/dghhjii/Project-Eden/pull/162) final acceptance comment; if those gates have passed, F4-B is accepted and the next slice may begin. No real providers, user saves, schema, new gameplay, DeepSeek port/escalation or scheduler/dispatcher changes.
- Next after acceptance: isolated DeepSeek completion port and deterministic MockDeepSeekClient around existing StoryDirector consumer; formal classification/escalation and dispatcher/scheduler follow in their own F4 slices.

## 2026-12-01 — F4-C completion port / deterministic mock (candidate)

- Base `b5bb6b1c5a367d777d1640b4d55992359b6a7fd9`, branch `feature/f4-c-completion-port`, [PR #163](https://github.com/dghhjii/Project-Eden/pull/163); #162 final acceptance independently verified. Existing StoryDirector async complete(messages, *, max_tokens=None) is the consumer seam. CompletionRequest keeps exact ordered messages and bounded optional token limit; ModelResult stays compatible. Real OpenAICompatibleClient keeps explicit configured model, gateway path, temperature, 60s timeout and old export; transport-specific details remain in adapter. MockDeepSeekClient explicitly scripted, no network, same response parser, mock identity, detached calls. Prompt builder unchanged; compiler/settings callers retain legacy signature. No claim of real cache hit or fees.
- StoryDirector still parses nested or legacy flat JSON into StoryDirectorOutput/StateDelta and leaves F2/F3 authority to existing coordinator. Internal StoryCompletionMetrics private attempt evidence preserves the existing four-tuple and public CacheMetrics wire fields. Received invalid completion envelopes retain raw reported usage; parse/validation/transport failure returns existing local fallback model with the attempted model and raw usage carried privately. Coordinator records one attempted primary call on accepted candidate (even fallback), raw usage not fabricated split counts from normalized cache metrics. Missing/partial usage uses preflight estimate if available, unpriced otherwise; budget rejection/disabled no call. Warning order unchanged; no separate billing log or persistent record for aborted save. Existing append transaction and identity preflight remain unchanged.
- Fake-only adapter parity, stable prefix, bounded max_tokens, malformed JSON/envelope/fields, timeout/exception, budget and usage/cache cases, actual dual APIs, F2 accepted/rejected rules, SQL insert failure and retry; all F3/F4-A/B regressions retained. Initial candidate API/Web success (1175 passed / 2 skipped / 1 warning); final exact PR/main three-platform CI required, no local execution in connector. Final evidence recorded once in [PR #163](https://github.com/dghhjii/Project-Eden/pull/163) final acceptance comment; if gates are met, F4-C is accepted and F4-D may begin. No live provider/user save, schema, gameplay or classifier/dispatcher/scheduler changes.
- Next after acceptance: F4-D focused deterministic task classification / escalation contract around existing DecisionRouter and completion ports; preserve explicit local rule gates, fallback and F2/F3. Dispatcher, limited scheduler and telemetry follow separately.

## 2026-12-01 — F4-D bounded task classification / escalation (candidate)

- Base `8f55a22b36a025a8e44255ff78addd171667487c`, branch `feature/f4-d-task-routing`, [PR #164](https://github.com/dghhjii/Project-Eden/pull/164); #163 final acceptance independently verified. Typed TaskEligibility/RuleCandidate, route (local/jev/deepseek/fallback), task category and eligibility reason; ActionRoute retains legacy mode/reason/signature and adds classification evidence, CandidateTurn retains internal final route. Existing saved-turn router only; ephemeral /api/game/turn retains direct StoryDirector for compatibility. Existing bounded JEV social decision batch remains independent of player intent routing.
- Explicit policy change: an exact unique configured targetless low-impact label with success_percent 0/100 (e.g. “练习”) used to require JEV and now enters local facade directly, no routing/primary call, F2/F3 still decide blocked/success/failure and narration. A unique full bounded intent prefix + label (e.g. “我想练习”), or exact probabilistic rule, may use one JEV choice between the SAME candidate and DeepSeek, threshold 0.75 inclusive. Negative/ambiguous/unknown, arbitrary longer text, missing actor, invalid package, target-binding or high-impact rules go directly to DeepSeek, no JEV. No mapping to alternate action; no substring eligibility; exact-label/prefixed-other-label collisions are ambiguous. “练习陌生武器”/“先练习然后聊天” formerly could be offered as local; now preserve natural language. Conservative fast-path limits: actor-only additive effects, total absolute effect <=20, <=60 minutes, reject high-impact language markers; not an exhaustive risk oracle, thresholds provisional and not genre-specific permission. Any further model proposal still F2/F3. Explicit low-confidence, malformed, unavailable, budget/timeout/error escalation retains existing usage/warnings and one primary call or existing fallback; no loops. Local path model label now local-rule-engine rather than implying JEV; independently due social batch may still run.
- Existing F4-B/C and JEV router tests keep their assertions; bare exact labels in tests intended to exercise JEV or completion replaced with bounded intent “我想…” to preserve those paths after intentional behavior change. New actual dual API, accepted/blocked/failed rule, rejected model proposal, threshold, no-call and ledger tests. Final exact PR/main three-platform CI required, no local execution via connector. Final evidence recorded once in [PR #164](https://github.com/dghhjii/Project-Eden/pull/164) final acceptance comment; if gates are met, F4-D is accepted and F4-E may begin. No real provider/user save, schema, gameplay, dispatcher, scheduler or broader routing telemetry.
- Next after acceptance: F4-E EventDispatcher, focused internal typed accepted-event dispatch seam around actual coordinator and existing consumers; no scheduler or gameplay expansion. F4-F bounded scheduler, F4-G routing telemetry and formal exit separate.

## 2026-12-01 — F4-E invocation-local EventDispatcher (candidate)

- Base `58a49dcca7832d6dc448980b35f7c596fc8afeae`, branch `feature/f4-e-event-dispatch`, [PR #165](https://github.com/dghhjii/Project-Eden/pull/165); #164 final acceptance independently verified. Actual consumer is existing social simulation (major event threshold >=4 / 3-turn cooldown, or day boundary). StateTransitionService.apply_with_outcome now returns an internal dispatch_event_ids set from the same actual occurrence bindings, unique declared aliases/canonical IDs, retained receipts and exact retained source snapshots; incomplete claims or ambiguous/rejected occurrences cannot dispatch, even when a partial story event remains a fact. System schedule/arrival records retain backend-generated provenance. Existing narrative receipts unchanged. No schema or new game action.
- Coordinator constructs one EventDispatcher after primary acceptance and primary runtime projection (unless primary budget blocks social), passes it explicitly through existing social bridge to propose_jev_social_simulation. Frozen SocialDispatchTask and AcceptedEventSource preserve actual accepted append order, participant/known-by fields and candidate digest. One claim (even stale), <=200 retained records, no duplicate ID, historical/reused or future record cannot trigger. Major trigger requires a known-by member of the current eligible social audience (supporting NPC or the same first two faction members incl. leader selection); otherwise no relevant event-driven invocation. Daily trigger remains independent, existing cooldown, batch rotation/limits, question building, budget, usage, warnings, F2/F3 social acceptance and narrative reconciliation unchanged. Detached evidence view excludes conflicting/future/unqualified current sources without changing world authority; no disclosure of new knowledge. Legacy direct social helper calls without dispatcher retain trusted-snapshot compatibility (not an API entry, no caller-supplied model drafts); historical evidence remains available for ordinary day-boundary decisions but never a new trigger. Same-turn accepted evaluation watermark prevents replay; no dispatch of background-generated events, no recursive work. No queue/persistence, new scheduler policy, live providers or user saves.
- Existing social fake hooks accept optional dispatcher argument, no original behavioral assertions removed; explicit wrapper forwards it for lifecycle tests. New tests exercise F3 occurrence authority, duplicate/collision/capacity/order/knowledge, stale snapshot, single claim, cooldown/day-boundary, actual dual API and transaction rollback/retry. Initial API run 46631167265: 1257 passed, 2 failed (two direct legacy social fixtures supplied different historical knowledge/type under the same ID across snapshots), 2 skipped / 1 warning. Correct those two fixtures to retain identical authoritative history in both snapshots, preserving all original interaction/relationship assertions and keeping production replacement-source rejection; no weakening of the dispatcher. Second candidate exposed legacy cached reference projections after fixture assignment (same 2 failures); normalize both sides of historical comparison on detached copies, preserving actual knowledge and event type. Final exact PR/main three-platform CI required; final evidence recorded once in [PR #165](https://github.com/dghhjii/Project-Eden/pull/165) final acceptance comment; if gates are met, F4-E is accepted and F4-F may begin. No local execution via connector.
- Next after acceptance: F4-F bounded RuntimeScheduler around current daily/major social eligibility, existing dispatch task, finite call/candidate budgets and cooldown; no new mechanics, recurring background service or persistent queue. F4-G routing telemetry and formal F4 exit separate.

## 2026-12-01 — F4-F bounded RuntimeScheduler (candidate)

- Base `b2615227ed8814a1ba68171fa42ffe4d41854ad5`, branch `feature/f4-f-runtime-scheduler`, [PR #166](https://github.com/dghhjii/Project-Eden/pull/166); #165 final acceptance independently verified. SocialRuntimeLimits is the existing policy source: one social batch/attempt per candidate turn, 60 questions, 30 factions, 4 relationship questions, 20 options/question (existing JEV port ceiling), 24000 state characters, 4 NPC actions, 2 faction actions, 2 interactions, 8 relationship changes, major importance >=4 and cooldown >=3 turns. Daily boundary remains independent; no new triggers. Router/primary calls remain independently bounded by existing coordinator.
- RuntimeScheduler claims the actual SocialDispatchTask via EventDispatcher, checks exact snapshot and current candidate-owned runtime ledger for an already attempted social call, consumes one admission slot even if empty/invalid/budget denied, reserves attempt immediately before the existing evaluate await. Existing consumer records real attempted usage (including exception); no retry/reordering/refill; budget, proposal digest, F2/F3 acceptance, final revision and save transaction unchanged. A fresh candidate after failed save can retry; committed request identity/accepted watermark prevent replay. No claim of refundable external fees. No persisted scheduler state or new public schema.
- Deterministic ordered_window preserves faction/NPC/relationship priority and day rotation. Explicit changes: previously colliding normalized question keys overwrote another actor; now all conflicting keys are excluded before selection. Previously faction options could exceed the port's 20-choice limit and fail whole batch; now keep seven existing strategy choices plus first 13 concrete choices in old order, exclude conflicting normalized target keys. Payload entity order follows question selection rather than set iteration; context trimming retains an entity still referenced by another question. Candidate arbitration preserves NPC > faction > interaction priority and initial caps without refill: same actor/participant in two faction candidates, or a participant already in an accepted primary action, cannot be scheduled again. E.g. alpha/guild with shared Mira: first eligible faction candidate may proceed, second stays diagnostic only. This conservatively tightens scheduling, not permissions or acceptance. Directional relationship evidence assessments remain distinct from physical actions. Existing primary facts and all F2/F3 authority unchanged.
- New fake-only tests for actual dispatcher and port, exact capacities, cooldown/day boundary, failure/denial/duplicate attempts, real deterministic batch and candidate arbitration, both API state/usage and actual SQLite failure/retry. Existing F3/F4 acceptance assertions preserved. Initial API targeted run 46633950080 exposed a deliberately changed behavior: the old corruption fixture requested a second model call in the same candidate-owned ledger. Assert the new duplicate-attempt rejection, then use a fresh independent runtime to preserve all original F3 corrupt-history/stale-candidate rejection assertions. Final exact PR/main CI and review required; final evidence recorded once in [PR #166](https://github.com/dghhjii/Project-Eden/pull/166) final acceptance comment. No local execution via connector. No live provider/user save, schema/gameplay, persistent queue, timer, background service or world loop.
- Next after acceptance: F4-G routing telemetry schema and finite F4 acceptance matrix against all six master-plan exit conditions. Do not declare F4 complete by slice count; distinguish deterministic evidence from deferred F10 live cost/cache acceptance and resolve supported-path defects.

## 2026-12-01 — F4-G content-free routing telemetry / finite exit matrix (candidate)

- Base `dbd80f09913d956d8d958b249e7ea0b37842f0fd`, branch `feature/f4-g-routing-telemetry`; #166 final acceptance independently verified. New bounded invocation-local routing_telemetry schema v1 (at most 64 allowlisted stage/code/count events, truncation flag, saved/ephemeral/internal path). Actual API turn endpoints establish separate ContextVar scopes, emit best-effort INFO diagnostic on exit, and mark saved_committed only after append_turn succeeds or ephemeral_returned after response construction. Exceptions propagate; aborted candidate and committed facts remain distinct. No identifiers, model names, user text, private knowledge, prompts, error messages, usage/cost copying, public wire or persistence changes. Existing ledgers remain the authority for usage, not diagnostics. Provider attempt means actual application port invocation, not proof of HTTP billing or successful generation. Trace unavailable/truncated is not a fact/ledger signal.
- Actual router, StoryDirector, dispatcher, scheduler and social proposal bridge emit fixed enums at their real boundaries: route eligibility/selection/final route, provider attempt/result/error, fallback, dispatch source count, task claim/duplicate, schedule admitted/skipped/exhausted, scheduled candidate counts, primary accepted retained events/receipt counts, background evaluation watermark and retained new events, final retained events and candidate-ready/revision mismatch. Batch watermark means evaluated bookkeeping, not success of individual proposals. Counts of retained event records are not counts of every state effect or all accepted proposals. All model facts still F2/F3; no new model calls, triggers or queue.
- Supported-path defect fixed: previously a JEV route with e.g. oversized genre/history (>24000 state characters) could fail local port validation inside evaluate and nevertheless generate an unpriced attempted-call entry. Preflight shared port contract before invocation; invalid request escalates with typed jev_invalid_request, zero JEV attempts/usage. Scheduler likewise validates full port request before reserving call, existing invalid-batch skip. Normal input behavior, budget reserve, fallback, ledger and transaction semantics preserved. No speculative classifier/world semantics expansion.
- Finite six-obligation matrix: [F4_ACCEPTANCE_MATRIX.md](F4_ACCEPTANCE_MATRIX.md). Existing F4-C/D/E/F real two-API regression tests extended with trace assertions (actual mocks, accepted effects, ledger, retries); new schema privacy/capacity, context isolation, sink failure, invalid request, scheduler exhaustion, actual revision/SQL failure/restore tests. No prior acceptance assertions removed. Final CI evidence recorded once in PR conversation after independent main run, not claimed here. No local test execution via connector.
- Exit only when matrix has no supported-path blocker and exact PR/main three-platform gates pass. Then next F5-A: audit current compiler/normalize_world, WorldBible and existing F1 rule-package/profile contracts; choose smallest genre-neutral profile + rule-package enablement schema/validation compatibility slice, no broad compiler rewrite, no F6/F7 or live provider work. F5 chapter-level extraction/merge/provenance/revision/retrieval follow separately.

## 2026-12-01 — F5-A typed derived World Profile / optional mechanics (candidate)

- F4 formal exit verified at `19aa1ac9283333542daf366f2cf51e7e5d99f8fd`, [#167 acceptance](https://github.com/dghhjii/Project-Eden/pull/167#issuecomment-7309874908), all six master-plan conditions and PR/main three-platform gates. F5 active. Branch `feature/f5-a-world-profile`. Audit: compiler normalize_world already canonicalizes legacy genre/era/tone and validates optional RulePackage; F1 typed entity catalog and F2 DSL already exist, but seven production consumers independently parsed mechanics. No independent Profile contract. Engineering choice: define strict derived read-side WorldProfile v1, no second stored profile or genre-to-mechanics injection. Existing WorldBible genre/era/tone + mechanics remain canonical; location/faction resource and entity schemas remain their existing authorities (not duplicate profile copies).
- WorldProfile includes normalized descriptive labels, detached validated RulePackage or None, computed mechanics_mode (disabled/attributes_only/enabled/invalid) and rule_version. Empty legacy config remains valid empty package; attribute-only initialization and time-only actions remain valid; invalid config fails closed; compiler preserves current invalid-clear + unresolved warning behavior. No action inferred from genre or absent config. Shared resolver used by actual compiler normalization, legacy entity catalog, player task classifier, story prompt availability, action preconditions/executor and state transition/initial state. No DSL, API response fields, WorldState/SQLite, prompt prefix or save format change. Rule action authority remains F2/F3; no new mechanics, no provider invocation changes.
- Fake-only tests on real compiler API, five genre vocabularies with identical semantic rule key and actual saved local / ephemeral proposed action settlement; typed detached profile, legacy no-bible, empty/attributes-only/invalid/time-only, disabled and malformed compile fallback, prompt/catalog and state rejection. No original assertions removed. Final exact PR/main CI mandatory; final evidence once in PR conversation. No local execution via connector.
- Next F5-B: inspect current source_indexer and build_world_messages sample/truncation contract; introduce bounded chapter/section extraction unit schema and deterministic source coordinates first, using actual compile pipeline and fake-only tests. Do not conflate chapter extraction with entity merge/provenance/review/retrieval; stage those separately. F5 exit criteria remain all master-plan requirements, not F5-A completion.

## 2026-12-01 — F5-B bounded section extraction input / exact source coordinates

- Base `3d5197988f38527f85f57569988f6bae304cfc75`, [PR #169](https://github.com/dghhjii/Project-Eden/pull/169), branch `feature/f5-b-source-units`. F5-A verified accepted; see its linked record only. Current navigation above governs over dated historical snapshots. Final exact PR/main CI and next task recorded once in #169 final acceptance comment; no local execution via connector.
- Engineering choice: reuse source_indexer heading recognizer for an exact partition of the unmodified request string, including headings/whitespace/CRLF and unheaded prefix. Detected heading is heuristic section boundary, not a canonical chapter. Repeated names have distinct positional section indices; heading-only sections preserved; no invented title. Unit coordinates are zero-based half-open Python Unicode code-point indices, not bytes/UTF-16; literal content equals original slice; title provided only if whole literal heading supplied. Section bounds describe original extent, not sent evidence. Coordinate scope is the original compile-request string; no cross-document identity or claim attachment yet.
- CompilationSourceInput v1: <=24000 source content characters, <=64 units, <=4000 chars/unit; nonoverlapping ordered slices, deterministic beginning-to-end six distributed windows when over character cap, split at section boundaries and unit cap; if unit count exceeds 64 choose evenly spaced units in existing order including endpoints. Actual supplied character count and coverage (empty/whole_source/sampled) derived from retained spans. Tiny sections may cause sampling below character cap. Whitespace-only input remains literal supplied input, not semantic evidence. Metadata/JSON overhead is bounded separately by unit count; character cap is not token or total serialized prompt size. No exhaustive-understanding or extraction coverage claim even for whole_source.
- Real build_world_messages now emits typed source_input once (compiler prompt v9), no duplicate source_excerpt text, preserves single completion call and existing fallback/response/save wire. Legacy display helper retained with exact markers without final blind truncation. Existing source_chunks indexing, overlap, retrieval, SQLite, WorldBible normalization/provenance behavior untouched; existing excerpt presence check is not exact claim-to-unit validation (later provenance phase). No new output extraction model, per-section provider calls, entity merge, claim evidence/review/retrieval. Fake-only real compiler endpoint and boundary tests; no user source/save, real provider, schema changes.
- After formal F5-B acceptance, sole next F5-C: bounded structured chapter/section entity extraction output contract consuming these actual units, mock-only, preserve existing preview fallback and explicit partial coverage. Entity identity merge and provenance/inference/conflict/revision/review/retrieval separate later slices. F5 exit criteria remain outstanding.

## 2026-12-01 — F5-C bounded structured section extraction candidates (candidate)

- Base `cec1f183f3a3c0335aa1f61c879907b01b164749`, branch `feature/f5-c-extraction-candidates`, F5-B accepted [#169](https://github.com/dghhjii/Project-Eden/pull/169#issuecomment-7310400109). Draft #170 explicitly out of scope and unchanged; its user-approval attribution has not been verified in this task. Review separately only after F5-C, no merge/rebase or incorporation now.
- Engineering choice: one compiler completion, v10 prompt requests separate world preview and extraction proposal envelope. Actual compile_world_candidate constructs the F5-B manifest once, uses the identical immutable input in build_world_messages and bind_extraction. Strict proposal schema v1, <=64 reports, <=16 literal mentions per unit, <=128 total, <=160 Unicode characters per mention; kind character/location/faction/event/time/relationship. Unit identity = supplied array index plus exact section_index and unit_start/end; absolute half-open span inside this exact unit; mention equals literal supplied substring. Reject unknown/duplicate unit, identity mismatch, out-of-range, gaps/cross-unit span, wrong text, duplicate same-kind occurrence, unsupported fields/claims and capacity violations. Equal spelling at different coordinates remains distinct; deterministic order by input unit and span. No fabricated chapter/entity IDs or semantic assertion fields. Literal occurrence and provisional kind are not proof of entity identity/relationship/canon.
- BoundExtraction reports input_coverage independently of backend-derived completeness (no_source/not_reported/partial_reports/all_units_reported); explicit empty report is not evidence no entity exists; all_units_reported is report availability only, not exhaustive extraction or model accuracy. Legacy flat world response remains valid preview with no report; malformed new envelope or extraction rejected and falls back without another call. No candidate is inserted into WorldBible; internal CompilationCandidate returns detached draft and report, compatibility compile_world tuple/API wire unchanged; no persisted extraction, no schema migration, no user save, no real provider. Existing preview normalization and its old provenance limitations unchanged; later F5 source adjudication remains necessary. Actual fake-only compiler tests and strict-boundary tests. Final exact PR/main gates and handoff once in PR acceptance record.
- After formal acceptance: F5-D cross-section entity candidate merge contract; no automatic facts, provenance/inference, conflicts, revision/review or retrieval prematurely. F5 exit conditions remain outstanding.

## 2026-12-01 — F5-D deterministic cross-section candidate groups / identity suggestions (candidate)

- Base `3898e476dcdd2b3d85c0e3301ba9069d7b8f9526`, branch `feature/f5-d-identity-groups`; F5-C accepted [#171](https://github.com/dghhjii/Project-Eden/pull/171#issuecomment-7310914717). Actual `compile_world_candidate` now consumes `BoundExtraction` with the same source manifest and normalized preview, yielding separate invocation-local `entity_groups` beside the existing extraction report. No user-facing candidate access, API fields, persistence, provider call, or WorldBible mutation added. #170 unchanged independent draft; its claim of explicit user approval is unverified, not an approved decision.
- Identity audit: CharacterProfile/WorldLocation/WorldFaction and EntityDefinition have no authoritative alias field. EntityRef is stable kind-qualified record identity, not proof two textual mentions denote that entity. Existing _make_unique_ids normalizes/mints preview IDs and is not identity resolution. Engineering choice: group exact (kind, literal mention) as occurrence-search buckets only. Every occurrence retains unit, section, exact unit and mention bounds and text. All groups remain unresolved, including repeated names or a unique preview name. Same spelling across categories separate; homonyms remain independent occurrences; no auto merge, no canonical IDs generated from buckets. All six extraction kinds grouped; only existing legacy character/location/faction records yield exact-name draft EntityRef suggestions, no event/time/relationship reference guessed. Multiple same-name preview records remain ambiguous; refs sorted, max 8 with actual match count; if >2000 legacy records skip name scan entirely rather than fabricate uniqueness.
- Alias suggestions distinguish literal same-unit explicit syntax (X（又名Y）, X（别名Y）, X(aka Y), X(also known as Y)) with both actual occurrence coordinates, versus NFKC/casefold/whitespace spelling similarity without a source assertion. Neither is semantic identity proof; negation, quotation and reliability not adjudicated. No fuzzy match, cross-gap/section/unit marker, invented missing mention or transitive closure. Direct pairs deterministic, literal first, max 128 suggestions and omitted count; every bound occurrence retained (<=128), no refill or new calls. Preserve source input coverage/report status and counts; defensive same-manifest/report/candidate validation. Legacy/fallback have empty groups and existing response unchanged. Fake-only unit and actual compiler tests include same-person repetition, homonyms, explicit and uncertain aliases, cross-boundary, sample gap, incomplete reports, category separation, capacity, stale input, fallback. Final exact PR/main CI and one handoff record required; no local execution via connector.
- After formal F5-D acceptance, sole next F5-E: inspect existing Provenance source_kind/source_excerpt checks and actual supplied manifest; implement smallest explicit source-evidence binding and provenance classification contract for supported preview records, without using name grouping or alias markers as proof. Separate literal evidence from inference/creative additions; do not settle conflict, uncertainty, revision/review or retrieval prematurely. F5 remains active.


## 2026-12-01 — F5-E source evidence candidate (pending CI)

- Base #172, see current snapshot. Real compile previously checked quotes against the entire request, bypassing F5-B sampled input; nested goals and extension entities also lacked this check. This candidate uses the exact supplied manifest for all seven legacy record collections, NPC goals and extension entities. New prompt v11 requests transient provenance.evidence (unit/section and absolute Unicode half-open coordinates). Explicit bad coordinates never fall back to search; absent coordinates use only unique exact occurrence among supplied units, not global uniqueness. Repeated or cross-unit quotes fail closed; unbound quotes are cleared; unsupported source_fact becomes unverified inference candidate. No promotion of inference/creative or proof of semantic support. Record paths are input draft ordinals before normalization, not stable entity IDs. Fallback has no model bindings. Old wire/save schema untouched; literal bindings not exposed or persisted. Engineering choice within §0.9, no new user product decision.
- Files: source_evidence.py, world_compiler.py, prompt_builder.py, test_compiler_source_evidence.py and linked status/contracts/roadmap. Fake-only actual API test matrix, existing tests retained. Exact-head CI not yet observed at time of commit; formal PR/main evidence required. No provider or actual user save. No identity merging, semantic adjudication, conflict resolution, review/revision, retrieval, or schema work. #170 unchanged.


## 2026-12-01 — F5-F conflict / uncertainty candidate (pending CI)

- #174 formal acceptance supersedes historical pending snapshot. Current audit: WorldConflict.sides are narrative stakeholders and unresolved_questions are legacy display strings; App.tsx renders both, worldClient returns only world, main API calls compile_world -> compile_world_candidate. Do not reinterpret those fields as contradictions or verified unknowns. Engineering choice: optional transient world.world_bible.review_candidates v1 report (max 16 opposed pairs, 20 questions, strict shapes/lengths); strip before validating old schema, no wire/schema changes. Each side carries its own proposition, affirm/deny relative to a proposed question, independent F5-E classification and literal occurrence. Opposed semantics, source support, truth and identity never verified; always unresolved, even same quote. Unknown question has declared/qualified reason and independent evidence; explicit_unknown without source-fact literal binding becomes insufficient_evidence, not proof of source absence. Backend actual input gap (empty/sampled/whole) separate from model report status; draft empty categories/counts are draft-only, not extraction/novel completeness. Legacy free-text fields unchanged and not promoted to typed claims. Invalid optional report yields invalid status/empty candidates rather than losing valid preview; absent/fallback not_reported. No user confirmation, persistence, semantic adjudication, review/revision, retrieval, provider or user-save access.
- Files: world_review_candidates.py, source_evidence.py (shared F5-E per-record helper, same behavior), world_compiler.py, prompt_builder.py v12, test_world_review_candidates.py, prior prompt-version assertion, status/roadmap/contracts. Fake-only API tests exercise per-side and question evidence, unsupported text, repeated/ambiguous, legacy/flat, partial/empty, invalid report, fallback and old wire. Exact CI pending at this commit; formal PR/main gates required. #170/#173 untouched. Next after acceptance F5-G, not F5 exit.


## 2026-12-01 — F5-G review / revision candidate (pending CI)

- Actual App preview previously kept a browser WorldDefinition and sent it plus current source inputs to legacy create_session. New additive review API holds bounded pending drafts in process memory; current revision identity/ordered parent chain + source/world/input digests, recompile CAS after await, manual JSON revision rebinds evidence and invalidates previous model reports, explicit strict true + exact revision confirmation creates a new immutable world and initial state/source index transaction. No draft saves, no in-place revision of a played save. Current page shows revision/history, full snapshot/candidates and explicit create button; offline non-demo preview ephemeral only; demo and old direct create API remain legacy/unreviewed, never falsely upgraded. F5-C/D/E/F reports transient, no semantic adjudication. Up to 8 pending drafts, 12 revisions, 30-minute expiry; process restart or database restore invalidates pending tokens. History retains hashes/parent links, not complete old drafts. Engineering decisions within user scope, not attributed as product decisions.
- SQLite v6 migration explicitly authorized for minimum durable receipt: new world_reviews table linked to immutable world row, no data rewrite or WorldState v13 change. Legacy worlds remain without receipt, old API wire unchanged. New reviewed row unique storage ID, legacy cannot overwrite/share it; confirmation atomic and retryable on failure; validate world/source digests on load/restore. Fake/temporary DB only. Exact CI pending; next F5-H after acceptance, then whole F5 exit audit. #170/#173 untouched.

- Hardening: discard is exact-revision scoped (never a saved-world delete), preview/return can abandon a pending version, stale confirm directs user to saved list. Snapshot digest on read/restore uses original stored JSON (not later schema defaults). First CI found stale historical v5 test assertion and corruption fixture uploading original WAL-backed bytes; fix those test issues, preserve all previous gates; add restore-in-confirm race, draft capacity/history and concurrent v6 migration tests. Frontend request-client tests and actual Chromium App interaction test (intercepted fixture API, no live data/provider) supplement the real temporary-DB API tests and Windows page smoke checks; browser test gate pending exact CI. First browser setup failed because ubuntu-latest was 26.04, unsupported by the pinned Playwright; Web runner pinned to 24.04 without dropping any test.


## 2026-12-01 — F5-H retrieval quality candidate (pending CI)

- Base #177 formally accepted; historical F5-G snapshot above/below is superseded, not erased. Fixed synthetic relevance matrix in `tests/test_retrieval_quality.py` created before implementation. Reproduced from code: suffix slicing dropped the current action, chunk-index adjacency suppressed separate relevant chapters, Latin substring and stop-only phrase caused false hits, returned clipped content could disagree with stored offsets. Correct current-action priority and context fallback/tie-break; NFKC/casefold matching only, exact ASCII words, CJK 2/3-grams, stop-only guard, bounded terms and phrase, original-span overlap/duplicate suppression, validate source-coordinate equality before returning. No schema migration, provider or retrieval model; old index reused, max 3 × 1400 exact excerpts and stable prompt order. Real saved API with fake completion and temporary DB; fixed corpus TP/FP/FN not a semantic benchmark. Detailed contract in NOVEL_SOURCE_INDEX. Exact CI pending, F5 exit not yet claimed. Drafts #173/#176/#170 untouched; queued in that dependency order after F5 exit, not approval of their old texts.

- Regression-first push CI [46659556745](https://github.com/dghhjii/Project-Eden/actions/runs/46659556745) on `3cdc4978d6da643fc4502c889db8b0aaa917ead5`: API 10 failed / 1496 passed / 2 skipped / 1 warning, Web/Windows success. Eight reproduced retrieval defects; two test fixture errors (typed summary access and wrong social mock argument) corrected, not presented as product defects. CI now prints per-query relevance judgments in an additional focused gate, existing gates unchanged.


## F6 first candidate — 2026-12-01

- Re-audited #173 at `33195ee3541e1736bcbe84367cb9f4fe53768742` versus F5-final main, not merged old docs. Optional authored typed psychology and deterministic selection of existing accepted plan starts through existing dispatch/scheduler/social proposal/StateTransitionService. No provider invocation, new runtime store, extra time, completion inference, cap increase or migration. Existing unprofiled and enabled-JEV paths remain unchanged. Exact gates pending. See F6 plan for remaining obligations.


## F6-P02 candidate — 2026-12-01

- Reuse accepted event/knowledge/memory records; strict eligible retained events (unique IDs, current turn and clock, actor known); local selection and JEV plan/interaction/relationship/faction/knowledge candidate consumers share eligibility. Director receives bounded owner-local recollections only with retained personally known source and valid memory revision; explicit subjective/unverified label. No new memory or belief authority, no inferred correction from prose, no provider call or schema change. Existing memory ordering fixture now supplies actual source and time; existing chronological event fixture now supplies current clock. Exact gates pending.


## F6-P03 candidate — 2026-12-01

- Bounded derived arrival appraisal from actor-known, retained, unique typed arrival + departure lineage, matching accepted journey and completed dependency. Versioned encouragement 30 points decaying one per 10 elapsed game minutes, at most one (latest), same-plan dependent next-step utility only. No persistent affect, additive replay, new clock, relationship or resource changes; missing evidence is unknown (no bonus). Actual transition and offline API saved/ephemeral fixtures; exact gates pending. Final stage ordering decision recorded in master §25/26, AGENTS, roadmap and visual plan.

- Initial #182 exact PR CI 46668573450 failed four local appraisal consumer tests: midnight arrival coincided with the next scheduled shift, so existing presence resolution correctly resumed the port schedule. Adjusted the synthetic shift start to minute 60; did not change production presence or relax assertions. Superseded CI is not acceptance evidence.


## F6-P04/P05 local-first candidate — 2026-12-01

- Residual enabled JEV batch shares existing admission with local starts; local actor intent suppressed, remaining executable plan slots bounded, combined arbitration against original accepted state. Empty/denied/error preserve local starts; no fabricated usage or extra calls. Synthetic fake port regressions and ephemeral API; exact CI pending. Remaining explicit wait/core relevance review before P06. No real saves/provider/schema changes. Final sequence F9 → F11 → F10 unchanged.


## F6-P04/P05 wait/relevance candidate — 2026-12-01

- Opted-in starts cannot fall back to JEV legacy source substitution; admitted empty local evaluation keeps watermark only. Major-only triggers scoped to exact plan evidence or direct known causal successor; core additionally requires scene presence or participation in plan evidence. Unprofiled legacy path preserved. Fake and ephemeral regression; exact gates pending. Next P06 after formal acceptance. No live provider or real saves; F9 → F11 → F10 unchanged.


## F6-P06 bounded task planning candidate — 2026-12-01

- Existing authored goal + owned open task + exact known source/location; two finite routes (local investigate→prepare, remote travel→investigate). One plan per actor, four per batch, 50 store cap; no new goal or repeat terminal plan. Detached proposal through existing social transaction / authoritative NPCPlan creation, no immediate start or completion. Fake/temporary API tests and reload; exact CI pending. Next P07 after formal acceptance. No real saves/provider; final order F9 → F11 → F10 unchanged.


## F6-P07 lifecycle evidence — accepted 2026-12-01

- Audit: legacy residual completion used any newer known event; authoritative status changes allowed reused old evidence. Opt-in NPC completion/interruption now requires directly linked, newer known evidence and trusted anchor; active unique goal and current in-progress routine step required for completion. Existing physical due arrival remains intact after interruption; no new duration or clock. Regression covers actual transition and fake ephemeral API; exact acceptance #186 above, P08 now active. No real provider/saves; F9 → F11 → F10 unchanged.


## F6-P08 residual JEV semantic completion — accepted — 2026-12-01

- Opted-in supporting NPC residual completion now supplies actor-known start evidence and bounded authored goal condition, explicit wait, qualified existing options and strict confidence; major-only trigger must match new completion evidence. Fake port, existing batch/ledger, authoritative P07 acceptance, saved/ephemeral synthetic reload tests. No independent agent, hidden retry, new state schema or live provider/saves. Exact acceptance #187 above. P09 now active; F6 exit before F7/F8; F9 → F11 → F10 unchanged.


## F6-P09 primary interruption context — accepted

- Engineering choice: present opted-in core/supporting NPC, unique active goal, active/paused plan, eligible owner-known anchor and up to two fresh directly linked retained events; up to four plans, deterministic order, no new call or write authority. Existing primary port, budget/usage ledger and P07 acceptance; synthetic fake completion and both API paths/reload. Prompt prefix unchanged; context is advisory, no claim of live semantic accuracy. Exact acceptance #188 above; P10 now active; no F7/F8 before F6 exit; F9 → F11 → F10 unchanged.


## F6-P10 finite exit — formally accepted

- [Six-gate acceptance matrix](F6_ACCEPTANCE_MATRIX.md). Actual fake primary/JEV four-turn feedback/arrival, private evidence rejection and safe narrative, social budget denial, persisted usage ledger, atomic SQLite rollback/retry, profile contrast/absence, actual API action cap. Existing F2/F3/F4/F6 tests remain evidence. New interruption hints actor-scoped only; broader director context retained. No production logic/schema/clock/cap/provider change. Exact gates and formal F6 exit accepted #189; next F7 design re-audit, not automatic merge of #176; F8 remains locked until F7 exit. F9 → F11 → F10 unchanged.


## F6 formal exit — 2026-12-02

- [#189 formal acceptance](https://github.com/dghhjii/Project-Eden/pull/189#issuecomment-7318187119) records exact head/base/merge and both six-job CI gates. All six finite obligations accepted per [matrix](F6_ACCEPTANCE_MATRIX.md): motivated traceable action; structured knowledge; presence; stale trigger; bounded groups; no per-NPC model call. Actual four-turn saved/ephemeral fake ports, temporary SQLite rollback/reload, contrast and legacy behavior; strengthened test ensures absent/private actors cannot hide behind cap. Broader director context remains; no proof of arbitrary narrative isolation, live model quality or cross-genre long-run play. F7/F9/F10 still own these obligations.
- Handoff branch `docs/f6-formal-exit`, four docs only; PR/main CI pending at branch creation. Next F7 design review against latest accepted main, no automatic merge of #176; F8 blocked, F9→F11→F10 unchanged.


## F7-E01-A retained semantics — accepted — 2026-12-02

- Re-audit #176 (historical head `10968ea0664a62824e38050cac1bc6287a79c458`, 4 ahead/95 behind): reuse confirmed emergent direction, not old branch merge. F6 only finite verified behavior, no generic due queue or global prompt privacy. Actual primary receipts invocation-local; social adapter state/warnings only; graph, lifecycle storage, new handler and model admissions require own review. See F7 plan §13.
- E01-A adds `event_semantics.py`, actual dynamic primary prompt consumer and synthetic `test_event_semantics.py`, existing cap 8 and stable prefix, detached known IDs/typed recorded metadata/direct retained causal links; source earlier turn/append order and clock, known to participant; joint knowledge is intersection, no new facts or success assertion. No new provider calls, state schema/cap, persisted projection or true model/saves. Exact PR/main CI and formal acceptance #191 completed; E01-B now active; F8 locked. F9→F11→F10 unchanged.


## F7-E01-B accepted effect links — accepted — 2026-12-02

- E01-A [formal acceptance #191](https://github.com/dghhjii/Project-Eden/pull/191#issuecomment-7318944958) supersedes candidate navigation. E01-B actual typed invocation-local receipt links for goal/plan/task/memory, reuses F3 receipts, exact final snapshot, source identity and ordinal, current record revision, distinguishes superseded vs final; existing narrative rejection guard consumes projection. No general receipt store, social receipt fabrication, knowledge disclosure, new state writes or live model. Existing event/rule/inventory/flag checks unchanged; no schema/clock/cap change. Synthetic regression and actual fake primary saved/ephemeral reload and ledger. Exact gates accepted #192; E02 now active; F8 locked; F9→F11→F10 unchanged.


## F7-E02-A joint task progress — accepted — 2026-12-02

- E01 [formal acceptance #192](https://github.com/dghhjii/Project-Eden/pull/192#issuecomment-7319155013). Interaction handler only settles occurrence/memory; no numeric joint result. Select real completed targeted `exchange` step by profiled NPC and independently accepted positive progress of existing exact two-owner task for same owner-qualified goal/action receipt. Reuse E01 effect/retained semantic links; no co-location/text/label inference. Detached `CandidateTurn.story_patterns` after final acceptance and content-free count-only trace; not exposed to player or persisted, no schema/cap/clock/provider change. Synthetic boundary regressions and actual two-turn fake saved/ephemeral restore/ledger. Exact gates accepted #193; E02-B now active, then finite E02 exit before E03. F8 locked; F9→F11→F10.


## F7-E02-B goal execution obstruction — accepted — 2026-12-02

- [E02-A formal acceptance #193](https://github.com/dghhjii/Project-Eden/pull/193#issuecomment-7319527543) supersedes candidate snapshot. Resource rules audit: balance/trade conservation is not shared opportunity competition; defer actual rival claims to E05/E06 and E11 test, no unsupported labels. B derives only actual prior F6 started targetless non-travel step, retained own action anchor, fresh current primary actor-participated known occurrence and P07 pause + E01 final same-goal single-owner existing task block with unchanged progress. Unique active goal, stable plan/step/task, exact receipts, canonical ambiguity/replay rejection. Goal stays active, no motive/resource or rival inference. Existing candidate consumer handles A/B, no persisted/API fields or added provider/clock/cap; synthetic/fake saved/ephemeral two-turn restore/ledger. Exact gates and finite E02 accepted #194; E03 now active. F8 locked; F9→F11→F10.


## F7-E03-A bounded derived graph — accepted — 2026-12-02

- [E02 formal acceptance #194](https://github.com/dghhjii/Project-Eden/pull/194#issuecomment-7319735764), competition remains E05/E06 and E11. Audit F7 plan §17: current WorldState/E01 retained record associations can be reconstructed, invocation receipts/E02 patterns and pruned history cannot. No new persistence. Versioned immutable graph view with typed event/goal/plan/task nodes and three distinct edge kinds (direct retained cause, recorded evidence reference, explicit goal ownership); bounded existing eight-event window, four goals/two plans/two tasks per goal, two references/record. Deterministic key/revision, missing evidence unknown. Director-only compact actual primary dynamic prompt consumer, event-only actor projection with other audience stripped; stable prefix, no additional model call/clock/schema/cap changes. Legacy direct v1–12 event-only, existing v13 migration/restore; no fabricated prior receipt or mode replay. Synthetic/fake saved/ephemeral reload, idempotent requests, temporary old SQLite JSON and bounds/visibility tests. Exact gates formally accepted #195. E03-B active: review current invocation pattern/goal-thread/condition consumers and any real durability need. F8 locked; F9→F11→F10.


## F7-E03-B snapshot thread conditions — accepted (narrowed) — 2026-12-02

- [E03-A formal acceptance #195](https://github.com/dghhjii/Project-Eden/pull/195#issuecomment-7320677632). User review #196 initial head 668894bdee875c47d4892f029039128ae29463b7 found both API callers discard goal_threads; initial green CI not proof of real current pattern binding. Confirmed; removed unused candidate field, trace stages and production binding. Narrowed B to actual primary prompt consumer: goal's own retained owner-known evidence/status or evidence_unavailable, explicit bounded plan/task membership IDs, no current/historical E02 patterns. New fake primary makes a fresh proposal based on actual prompt membership, negative different-goal control, saved/ephemeral reload and duplicate 409/no extra calls. See F7 plan §18. Current E02→thread binding **not implemented**; E03-C audits actual branch/closure/ending condition consumer and binds current receipts only where it changes a real eligible decision, otherwise explicitly defer to E04/E08. No schema/provider/clock/cap change; revised exact PR/main CI formally accepted #196. F8 locked; F9→F11→F10.


## F7-E03-C consumer audit — accepted — 2026-12-02

- [E03-B formal acceptance](https://github.com/dghhjii/Project-Eden/pull/196#issuecomment-7321439352) at `fccdcc318e40b08bf48bb3130425a24a2f896369`: exact revised PR/main six jobs successful, API 1776 passed / 2 skipped / 1 warning, F7 126, F6 137. Only snapshot goal conditions/membership primary prompt accepted. See F7 plan §19 for exact-main consumer inventory and handoff. Both APIs discard E02 candidate patterns; no current legitimate branch/closure/milestone decision consumes them. F3 goal/task/plan terminal states not story endings; F4 social claim before final evidence, no re-dispatch. No code, dead field, provider call, save/API changes or migration. E03-C audit only; E03 full exit remains OPEN. Same-invocation binding assigned to E04 actual local meaningful-progress/eligibility gate and E08 actual director candidate selection/admission, with controlled decision-changing tests; if admission unavailable integrate jointly, not diagnostic-only. E05/E06 actual opportunity outcomes/competition; E03 closure/branch/ending and lineage follow-through against real consumers, E10 visible presentation, E11 hard acceptance of outstanding obligations. Next E04-A only after audit PR/main gates; F8 #170 locked, F9→F11→F10.

## F7-E04-A joint director decision contract candidate — 2026-12-02

- [#197 formal audit acceptance](https://github.com/dghhjii/Project-Eden/pull/197#issuecomment-7321853879): merge/main `1e7c017a3b22ad4b5af17d1dcc9db01e615f768b`, exact PR head `7c553eb1c4875dba902fa6dd0c39a975da09e886`, PR CI 46718867896 and main push CI 46720228125 API/Web/Windows success, API 1776 passed / 2 skipped / 1 warning; F7 126 and F6 137 passed. Three documentation files only. E03-C audit accepted, full E03 remains open.
- Current exact-main code re-audit: F4 dispatcher, scheduler and JEV social consumer operate before final E02; social-only one-attempt claim/capacity/knowledge boundaries. No typed player pace/refusal input or legal director activation in existing API/coordinator. Do not invent one from free text or generated choice labels. See F7 plan §20 for joint E04/E08 design and concrete acceptance tests. Implementation requires narrowly scoped actual E05/E06 typed opportunity activation/receipt consumer first; integrate local admission/selection into the real post-social acceptance boundary and existing API atomic append, not a standalone metric or fake gameplay effect.
- This branch changes documentation only, no new tests or provider calls; normal exact PR/main CI pending. No actual E04 runtime implementation claimed. Next single task: audit and implement the smallest real optional scoped opportunity activation dependency jointly with E04-A/E08 local selection (review F2/F3 source/authority, typed lifecycle, persistence/compatibility and receipt before writing code); paired decision-changing API tests, no second clock/social pass. Full E03/E04/E05/E06/E08/E10/E11 obligations preserved. No real saves/providers; F8 locked; F9→F11→F10.

## F7-E04-A/E08 local director + minimal opportunity implementation candidate — 2026-12-02

- [#198 formal design acceptance](https://github.com/dghhjii/Project-Eden/pull/198#issuecomment-7322168397), main `1878d73dd4aeae3f7163b39d43bd3f237f7a7d53`, exact PR head `8b984ac88eca495a220537e4210fb38e1885114e`, PR/main CI 46720954045 / 46721983009 all three successful, API 1776 passed / 2 skipped / 1 warning, F7 126, F6 137. Design only.
- Branch `feature/f7-e04-a-opportunity-decision`: new opportunity_rules.py/director_opportunities.py and typed F2 payload, shared preconditions/handler, F3 authoritative same-revision opening and player claim, common coordinator and dynamic prompt/Choice actual consumer. Versioned extension entity components only, no top-level save/API schema change, no provider call, no second clock/social pass. See F7 plan §21 for strict limits and outstanding features. New test_director_opportunities.py plus F7 CI regression command. Local sandbox cannot clone GitHub (DNS unavailable); CI is actual execution gate, test results pending.
- Next sole task: verify candidate exact PR CI and inspect failures/diff/reviews; fix supported defects and strengthen actual accepted evidence/claim/rollback controls before formal limited acceptance. No full E03/E04/E05/E06/E08/E10/E11 claim; no real provider/user saves, F8 locked, F9→F11→F10.

## F7-E04-B/E08 obstruction-dependent selection candidate — 2026-12-02

- [#199 formal limited runtime acceptance](https://github.com/dghhjii/Project-Eden/pull/199#issuecomment-7322816480), main `6a1954f33ead48b51b95e16dfad9a6f5b7579faa`, exact head 9905fa1132ff0fb2988c91f2d3a7195ec24f03a1; PR/main CI 46725295980 / 46725914327 all three passed, API 1791 / 2 skipped / 1 warning, F7 141, F6 137. Actual first optional slot/claim and fresh progress consumer, not full exit.
- New branch `feature/f7-e04-b-obstruction-selection`: `director_opportunities.py` exact current obstruction re-derivation and bounded graph gate, `turn_coordinator.py` passes trusted primary delta/receipts, `test_director_obstruction.py` actual API pairs with legal candidate selection and reward difference, adversarial evidence, opt-out, 409 and clock/call fences; F7 CI includes new file. No additional persistence/action handler or provider. See F7 §22. Candidate commits dc4a049caee9167b2ce24bbf19b336853fd906f4 / 1368e234bcda5a1d2ba097739d17f57f09060683; actual test results pending exact PR CI.
- After limited acceptance next dependency E05/E06 real lifecycle/competition audit and narrow actual implementation. Full E03/E04/E05/E06/E08/E10/E11 remain open; F8 locked; F9→F11→F10. Synthetic/fake/temp DB only.

## F7-E05/E06 explicit optional opportunity decline candidate — 2026-12-02

- [#200 formal limited acceptance](https://github.com/dghhjii/Project-Eden/pull/200#issuecomment-7323384282), main `a82b25fc220d5c94fe09704ed2a1f4e9e1d570ff`, head 3b2f2735bd724d44306d4c0df008a30dd184dfb2, exact PR/main CI 46727557717 / 46729697237 all three success; API 1806 / 2 skipped / 1 warning, F7 156, F6 137. No full E03/F7 exit.
- Branch `feature/f7-e05-e06-opportunity-decline`: commits 61262436bee81c6d2a5c339e812640ab9204cafe / 5f876ea0f35def030bd1e0e4d88cc1f457f96ea9. Opt-in config v2 requires a strict zero-time zero-effect decline rule; reuse local action route, F2 preconditions/handler and F3 exact player label/atomic receipt; v1 opening/claim unchanged, terminal decline state component v2, same-revision no replacement hard gate and player-only occurrence. Choice and prompt availability actual consumers; no new top-level schema or provider. See F7 §23. New API tests and F7 CI command pending exact CI. Synthetic/fake/temp DB only. Next single task: verify exact CI and fix supported defects; after limited acceptance audit real capacity competition/lifecycle, no abstract registry. Full E03/E04/E05/E06/E08/E10/E11 OPEN; F8 locked; F9→F11→F10.

## F7-E05/E06 capacity-one competition candidate — 2026-12-02

- [#201 formal limited acceptance](https://github.com/dghhjii/Project-Eden/pull/201#issuecomment-7323717928), main `f24b874cf6dd051138ddfa45e380fbd15c0fbb8c`, head 0243f60bad2a0f640b248b134a1d372504a5aea5, exact PR/main CI 46731226294 / 46731609052 all three success; API 1823 / 2 skipped / 1 warning, F7 173, F6 137. No full F7 exit.
- Branch `feature/f7-e05-e06-competitive-slot`: commits 96691c8b496a264c123c9918b336ddeffab39cd2 / 571558aad7fe22a8d0bd1f372d3aa03ab7ceec09 / 92638f6eefa1ba2e07bd67a71bac1b8454a6ed46. New opt-in competition config v3, typed NPC claim, local daily F6 selector, existing social proposal consumer, shared F2 preconditions/handler/F3 acceptance, exact opening and NPC terminal event, one shared capacity and distinct actor reward. Saved/ephemeral actual tests, exact PR CI pending. See F7 §24. No general multi-actor/multi-slot, provider, schema migration or new dispatch. F8 locked; F9→F11→F10.

## F7-E10/E02 shared allocation presentation candidate — 2026-12-02

- [#202 formal limited acceptance](https://github.com/dghhjii/Project-Eden/pull/202#issuecomment-7324426559), main `629d6bc7652d67622e1bc26c6961ae7205f1bc5e`, head 8551da9fb5a861a326ba872126138b6254a55c11, exact PR/main CI 46735362380 / 46735725017 all three success; API 1841 / 2 skipped / 1 warning, F7 191, F6 137. No full F7 exit.
- Branch `feature/f7-e10-shared-opportunity-presentation`: 9eb8ac2d2e492b1af84b01828f05ce81a7787a33 / 798853ef096abdb8deee3d900cc441889e4983a6 / 0dd8d8b5c561fc59377afa9b37feb66dbf702255. Existing final narrative reconciliation receives actual prior/post-primary/final snapshots and displays only verified newly accepted NPC allocation, not inferred rivalry; existing player receipt remains. Verified retained shared result is consumed by next primary prompt in same 8-event window; invalid reserved events not promoted into prompt/graph/memory/plan evidence. No new persistent or wire fields; exact CI pending. See F7 §25. F8 locked; F9→F11→F10.

## F7-E05/E06 shared slot personal waiver candidate — 2026-12-02

- [#203 limited acceptance](https://github.com/dghhjii/Project-Eden/pull/203#issuecomment-7325025694), main `0a8164717498cb42f795cb51350715c482564d0e`, exact PR/main CI 46738966421 / 46739622886 all three success, API 1861 / 2 skipped / 1 warning, F7 211, F6 137. [Independent actor mutation audit](https://github.com/dghhjii/Project-Eden/pull/203#issuecomment-7325315226): read_record L338 actually rejects; direct existing test and end-to-end test reproduced by exact main API run attempt 2, job 142979774447; no fix or code change for audit. No full F7 exit.
- Branch `feature/f7-e05-e06-personal-shared-refusal`: 54875e24f1c6ddd70d1a4e60e88671154d7b97ae / 804f607f3342b6ab03cce79ada951fd1ebb4db4f / b86882884f4327f20b5f6f8bd9b40ee48dd2f9a3. New opt-in V4 personal waiver via existing F2/F3 exact player action and private rule receipt; shared active slot remains available to independently eligible NPC; V4 combined waiver/claim state, no new DB or top-level schema. Actual saved/ephemeral tests; exact CI pending. See §26. F8 locked; F9→F11→F10.
