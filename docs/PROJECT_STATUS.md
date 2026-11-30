# Project Eden 当前进度与聊天交接状态

> 本文件是动态状态快照。每次项目工作结束时必须更新。  
> 产品和架构目标以 [PROJECT_MASTER_PLAN.md](PROJECT_MASTER_PLAN.md) 为准。

## 当前快照

- 日期：2026-11-30
- 仓库：`dghhjii/Project-Eden`
- main 基线：`6fc82ed63cc2892ecc966b9bc9cb2622e98dfcb3`
- F0 文档分支：`docs/restore-project-history-and-foundation-roadmap`
- F0 文档 PR：[#42](https://github.com/dghhjii/Project-Eden/pull/42)，Open，尚未合并
- F1 实现分支：`feature/f1-generic-domain-kernel`
- F1 实现 PR：[#43](https://github.com/dghhjii/Project-Eden/pull/43)，Open；依赖 PR #42
- 最近完整验证的 F1 代码快照：`5bf3be71a28d3c8a9bda1b5440029ffe81db8714`
- 当前阶段：**F1 — 通用领域 / 数据内核**
- F0 状态：已完成；六项核心架构决策已由用户确认并记录在 [PROJECT_MASTER_PLAN.md §0.5](PROJECT_MASTER_PLAN.md)

## 最近完成的工作

用户已接受六项基础架构决策：模块化单体；事件暂留 WorldState 快照；session_turns 为权威回合记录、history_json 为派生缓存；usage / budget 逐步迁出 WorldState；单行动原子结算与整回合原子持久化；StateEngine 渐进拆分并保留兼容 Facade。

F0 已关闭，正式进入 F1。F1 第一批代码已经提交到 PR #43：

1. 新增 `app/domain/entities.py`：EntityRef、AttributeDefinition、ComponentInstance、EntityDefinition、EntityState、EntityCatalog 和状态物化校验。
2. 新增 `app/compat/legacy_entities.py`：将现有 WorldBible 的 character / faction / location 映射为通用实体目录；将 WorldState v11 的属性、人物位置 / presence 和 faction state 投影为通用 EntityState。
3. `state_engine.py` 的 RuleEngine mechanics-state builder 已通过通用实体投影构造规则执行状态。
4. 新增 `test_domain_entities.py`，包含 11 个测试函数，覆盖类型化身份、属性类型 / 范围 / 枚举、组件 JSON 安全、目录唯一性、实体 / 地点引用校验、旧结构适配、无副作用投影和规则引擎集成。
5. 组件 JSON 数据有深度、节点数、数组长度和字符串长度上限。
6. 第一批实现保持现有 WorldBible / WorldState v11 JSON wire format 不变，没有修改 SQLite schema，也没有迁移或删除旧字段。

## 已有基础（main 审计基线）

- Windows 本地启动 / 停止、浏览器访问和简体中文界面。
- FastAPI、React、TypeScript、PixiJS。
- SQLite schema v3、本地世界和存档、自动保存、继续、备份和恢复。
- WorldBible、来源可信度、TXT / Markdown 小说索引和按需检索。
- WorldState v11。
- NPC 时间、日程、离屏活动、记忆、目标、计划、旅行和互动。
- 关系与有限组织状态 / 行动。
- RulePackage v1；玩家规则行动已接入 StateEngine。
- JEV 客户端、保守玩家行动路由和事件驱动社会模拟。
- 模型 Token / cache usage 账本和单存档预算。
- ScenePlan 和最小 PixiJS 舞台。

## F1 当前边界与未完成项

- 当前 EntityCatalog 是旧 WorldBible 的兼容投影；尚未建立可持久化的任意扩展实体目录。
- 新的 item / device / building 等实体可由领域模型表达，但尚未进入权威 WorldBible 持久化格式。
- EntityState 的通用状态模型已建立；尚未把所有 NPC / faction 专有状态迁移为通用组件。
- 旧 WorldState v11 格式保持不变；未来任何持久化升级必须有显式版本迁移、备份和恢复测试。
- usage / budget 迁出 WorldState 已确认，但本轮只记录所有权决策，尚未实施 SessionRuntimeMetadata 持久化迁移。
- StateEngine 仅将 RuleEngine mechanics-state builder 接入通用投影；没有进行大规模拆分。

## CI 验证

F1 代码快照 `5bf3be71a28d3c8a9bda1b5440029ffe81db8714` 对应 workflow run [46362812762](https://github.com/dghhjii/Project-Eden/actions/runs/46362812762)，三项检查均通过：

- API tests：通过。
- Web typecheck / production build：通过。
- Windows launcher / save persistence：通过。

后续若为保持 PR #43 依赖关系而刷新分支基线，会生成新的提交并重新触发 CI；以 PR #43 页面最新检查为准。以上结果不代表真实 JEV / DeepSeek 服务商已验收。

## 当前 F1 的下一任务

**完成第一批领域内核的审阅与边界收敛，然后实现 F1.2。**

F1.2 的顺序：

1. 评估 generic EntityCatalog 如何承载 character / faction / location 之外的实体，同时避免与现有 WorldBible 字段形成两个事实源。
2. 明确 WorldBible 静态定义与 WorldState 动态 EntityState 的持久化边界；只有确定迁移策略后才增加版本化字段。
3. 设计 SessionRuntimeMetadata / UsageLedger 的数据模型与兼容投影；持久化迁移必须有旧 WorldState v11 读取、备份、恢复和回滚测试。
4. 为新增扩展实体增加跨题材测试，证明核心模型不依赖 fantasy / sci-fi / modern 等题材名称。
5. 继续保持单机模块化单体，不提前引入微服务、真实模型验收或正式视觉资产。

PR #42 合并后，应将 PR #43 的 base 从文档分支改为 main；未经用户明确批准，不自动合并任一 PR。

## 未验证事项

- F1.2 的通用扩展实体持久化方案尚未确定。
- SessionRuntimeMetadata / UsageLedger 的持久化迁移尚未实施。
- 真实 DeepSeek / JEV API 连通性、模型权限、缓存命中和真实账单未验证。
- 真实多题材长回合游戏尚未完成端到端验收。
- 正式视觉资产尚未完善。

## 下一聊天窗口启动步骤

1. 先读 `AGENTS.md`。
2. 再读 `docs/PROJECT_MASTER_PLAN.md`、`docs/PROJECT_STATUS.md`、`docs/ROADMAP.md` 和 `docs/FOUNDATION_CONTRACTS.md`。
3. 检查 main、PR #42、PR #43、最新 commits、CI 和 open issues。
4. 检查 F1 当前代码与测试，不把尚未合并的 PR 当作 main 已有能力。
5. 从 F1.2 的通用扩展实体持久化边界继续，不重新设计产品方向。
