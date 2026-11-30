# Project Eden 当前进度与聊天交接状态

> 本文件是动态状态快照。每次项目工作结束时必须更新。  
> 产品和架构目标以 [PROJECT_MASTER_PLAN.md](PROJECT_MASTER_PLAN.md) 为准。

## 当前快照

- 日期：2026-11-30
- 仓库：`dghhjii/Project-Eden`
- 主分支基线：`6fc82ed63cc2892ecc966b9bc9cb2622e98dfcb3`
- 当前文档整合分支：`docs/restore-project-history-and-foundation-roadmap`
- 当前 PR：[#42](https://github.com/dghhjii/Project-Eden/pull/42)
- PR #42 状态：Open、可合并；当前仍是文档 PR，尚未合并
- 当前阶段：**F1 — 通用领域 / 数据内核**
- F0 状态：已完成；六项核心架构决策已由用户确认并记录在 PROJECT_MASTER_PLAN.md §0.5
- F1 实现分支：待创建；代码变更将与 PR #42 文档变更保持独立，通过依赖 PR 进行审阅

## 最近完成的工作

本轮用户明确接受六项基础架构决策：模块化单体；事件暂留 WorldState 快照；session_turns 为权威回合记录、history_json 为派生缓存；usage / budget 逐步迁出 WorldState；单行动原子结算与整回合原子持久化；StateEngine 渐进拆分并保留兼容 Facade。已同步到 PROJECT_MASTER_PLAN.md §0.5，F0 关闭，正式进入 F1。

本次文档整合分支目前包含项目总方案、动态交接状态、F0–F11 路线、强制连续性协议、JEV 主导路由说明、架构审计和 F0 基础架构契约。分支内容仅为文档修改，未更改应用运行时代码。

1. 检索并恢复早期产品设计、galme、JEV 主导架构设计和 GitHub 工作流中的关键决策。
2. 确认产品是任意题材 AI 2D Galgame，不是全世界宏观模拟器。
3. 恢复 JEV 从“次要 NPC / 组织模型”演进为“常规结构化决策与路由层”的历史。
4. 检查 main 的源代码、文档、测试目录、Git 提交和 PR #2–#41。
5. 确认 PR #2–#41 均已合并；PR #42 是文档整合 PR。
6. 建立第一轮静态架构审计，记录通用实体、规则、行动执行、事件运行时和 JEV 路由缺口。
7. 提出 F0–F11 自底向上的开发顺序。
8. 新增 `docs/FOUNDATION_CONTRACTS.md`（约 691 行）：记录模块依赖图、状态所有权矩阵、玩家 / NPC / 组织 / RulePackage 行动路径、SQLite 事务和并发边界、目标模块契约、ActionEnvelope 草案、重构顺序及测试缺口。
9. 修正架构审计文档中的旧 F0–F8 阶段编号，使其与 F0–F11 总路线一致。

## 已实现能力（以当前 main 审计基线为准）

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

## 当前主要缺口

- 通用 Entity 尚未覆盖任意实体类型。
- RulePackage v1 的原语和行动类型有限。
- 玩家、NPC、组织行动仍存在不同执行路径。
- StateEngine、main.py 和前端主组件职责集中。
- 缺少统一 TurnCoordinator / EventDispatcher / RuntimeScheduler 契约。
- StoryDirector 叙事与后续状态验证之间可能出现结果不一致。
- StoryGraph 尚未完整建立。
- JEV 还未达到后续设计中的主要结构化决策路由目标。
- 真实模型连通、缓存命中、成本校准尚未验收。
- 正式视觉资产尚未完善。

## 当前阶段 F0 的下一任务

**审阅并冻结 `docs/FOUNDATION_CONTRACTS.md` 中的架构建议。**

第一轮审计已覆盖模块职责和 import 依赖、状态所有权、玩家 / NPC / 组织 / RulePackage 行动路径、SQLite 事务边界和最小重构顺序。当前仍需用户审阅以下建议：

1. V1 保持模块化单体，不拆微服务；
2. Event 暂留在 WorldState 快照，不立即新增事件表；
3. `session_turns` 作为持久回合记录，`history_json` 作为派生的有界上下文缓存；
4. 技术 usage / budget 未来迁移到独立 SessionRuntimeMetadata；
5. 单个 ActionEnvelope 原子结算，一个回合整体原子持久化；
6. 以兼容 Facade 渐进拆分 StateEngine，不推倒重写。

冻结这些原则后，进入 F1 通用领域 / 数据内核，首先设计通用 Entity / Attribute / Component / WorldState 契约和 WorldState v11 兼容迁移方案。未确认前不执行破坏性 schema 迁移。

## GitHub Issue 状态解释

- #3：真实 Command Gateway / DeepSeek 与缓存验收，按用户决定延期到 F10。
- #6：SQLite 持久化已有 PR #7、#19；该 Issue 需要核对并标记为历史遗留。
- #15：TXT / Markdown 首期索引已有 PR #16；后续工作是完整性和检索质量，不是从零实现索引。

## 已验证的文档 PR 检查

在 PR #42 的提交 `55db195d4028acfe98661f858228d362aa386f88` 上，GitHub Actions 的 API tests、Web typecheck / production build、Windows launcher / save persistence 三项检查均已通过（workflow run `46354769294`）。本轮新增 F0 契约文档后会触发新一轮检查，以 PR 页面实时状态为准。

## 未验证事项

- F1 代码尚未开始；新领域模型、LegacyWorldAdapter 和旧存档兼容测试尚待实现。
- 真实 DeepSeek / JEV API 连通性、模型权限、缓存命中和真实账单未验证。
- 真实多题材长回合游戏尚未完成端到端验收。
- 当前文档中描述的代码规模和模块边界来自静态审计，不等同于运行时性能测量。

## 下一聊天窗口启动步骤

1. 先读 `AGENTS.md`。
2. 再读 `docs/PROJECT_MASTER_PLAN.md`。
3. 再读本文件和 `docs/ROADMAP.md`。
4. 检查 main 最新 commit、PR #42、其他开放 PR / Issue。
5. 对照最新代码核验本状态。
6. 从 F1 的通用 Entity / Attribute / Component 模型与 LegacyWorldAdapter 开始，不重新设计产品方向。
