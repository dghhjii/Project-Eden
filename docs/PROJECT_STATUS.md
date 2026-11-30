# Project Eden 当前进度与聊天交接状态

> 本文件是动态状态快照。每次项目工作结束时必须更新。
> 产品和架构目标以 PROJECT_MASTER_PLAN.md 为准。

## 当前快照

- 日期：2026-11-30
- 仓库：dghhjii/Project-Eden
- main 基线：6fc82ed63cc2892ecc966b9bc9cb2622e98dfcb3
- F0 文档分支：docs/restore-project-history-and-foundation-roadmap
- F0 文档 PR：[#42](https://github.com/dghhjii/Project-Eden/pull/42)，Open，尚未合并
- F1 实现分支：feature/f1-generic-domain-kernel
- F1 实现 PR：[#43](https://github.com/dghhjii/Project-Eden/pull/43)，Open；依赖 PR #42
- F1 最近完整验证提交：152226a76bb76dc533f35861be8c12c4c3a765b7
- 当前阶段：**F1 — 通用领域 / 数据内核**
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

- 扩展实体已经可以进入 WorldBible 和存档，但尚未接入通用 Action 协议；当前 RuleEngine mechanics state 仍只把人物 / 势力作为可执行规则实体。
- 既有人物、势力、地点的动态状态仍保留在旧字段；尚未统一迁移为通用组件。
- 通用 Relationship、Resource、Knowledge、Goal、Plan、Task 等领域原语仍需进一步统一；现有系统继续通过兼容模型运行。
- SessionRuntimeMetadata 已建立领域模型并用于 usage / budget 计算，但当前仍通过兼容投影保存在 WorldState；独立表 / UsageLedger 持久化迁移尚未实施。
- WorldState v11 → v12 迁移已覆盖旧字段保留、幂等读取和备份 / 恢复测试；SQLite schema 未升级。
- StateEngine 只完成渐进式通用状态接入，没有进行大规模拆分。

## CI 验证

F1 提交 152226a76bb76dc533f35861be8c12c4c3a765b7 对应 workflow run [46366495984](https://github.com/dghhjii/Project-Eden/actions/runs/46366495984)，三项检查全部通过：

- API tests：174 passed。
- Web typecheck / production build：通过。
- Windows launcher / save persistence：通过。

以上结果不代表真实 JEV / DeepSeek 服务商已验收。

## 下一任务：F1.3

**统一通用实体之间的关系、资源与引用语义，为 F2 行动协议提供稳定领域基础。**

建议顺序：

1. 建立使用 EntityRef 的通用 Relationship 定义，明确有向 / 无向关系、关系类型、强度和来源证据；不把信任、好感、尊重等语义合并。
2. 建立通用 Resource / ResourceBalance 表达，明确实体所有权、可用量、预留量和转移边界。
3. 为现有 NPCRelationshipRecord、FactionRelationRecord、InventoryItem / resource_levels 建立只读兼容投影，暂不双写或删除旧字段。
4. 增加跨题材测试，验证人物、组织、物品、地点之间的引用关系不依赖具体题材。
5. F1 完成后进入 F2，统一玩家、NPC、组织的 ActionRequest / ActionProposal 和原子结算语义。

PR #42 合并后，应将 PR #43 的 base 从文档分支改为 main；未经用户明确批准，不自动合并任一 PR。

## 未验证事项

- 通用 Relationship / Resource 领域原语尚未实现。
- SessionRuntimeMetadata / UsageLedger 独立数据库持久化迁移尚未实施。
- 真实 DeepSeek / JEV API 连通性、模型权限、缓存命中和真实账单未验证。
- 真实多题材长回合游戏尚未完成端到端验收。
- 正式视觉资产尚未完善。

## 下一聊天窗口启动步骤

1. 先读 AGENTS.md。
2. 再读 docs/PROJECT_MASTER_PLAN.md、docs/PROJECT_STATUS.md、docs/ROADMAP.md 和 docs/FOUNDATION_CONTRACTS.md。
3. 检查 main、PR #42、PR #43、最新 commits、CI 和 open issues。
4. 检查 F1 当前代码与测试，不把尚未合并的 PR 当作 main 已有能力。
5. 从 F1.3 的通用 Relationship / Resource 契约继续，不重新设计产品方向。
