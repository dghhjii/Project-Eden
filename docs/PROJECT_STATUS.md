# Project Eden 当前进度与聊天交接状态

> 本文件是动态状态快照。每次项目工作结束时必须更新。  
> 产品和架构目标以 [PROJECT_MASTER_PLAN.md](PROJECT_MASTER_PLAN.md) 为准。

## 当前快照

- 日期：2026-11-30
- 仓库：`dghhjii/Project-Eden`
- 主分支基线：`6fc82ed63cc2892ecc966b9bc9cb2622e98dfcb3`
- 当前文档整合分支：`docs/restore-project-history-and-foundation-roadmap`
- 当前 PR：[#42](https://github.com/dghhjii/Project-Eden/pull/42)
- PR 状态：Open、可合并；15 个变更文件均为文档，没有修改应用运行时代码；等待用户审阅后合并
- 当前阶段：**F0 — 架构审计与契约冻结**
- F0 状态：静态代码与历史 PR 审计已完成第一轮；模块依赖图、所有权矩阵、行动生命周期和事务边界契约尚未完成
- 本次没有修改应用运行时代码

## 最近完成的工作

本次文档整合分支目前包含项目总方案、动态交接状态、F0–F11 路线、强制连续性协议、JEV 主导路由说明和各子系统文档的权威链接修订。分支内容仅为文档修改，未更改应用运行时代码。

1. 检索并恢复早期产品设计、galme、JEV 主导架构设计和 GitHub 工作流中的关键决策。
2. 确认产品是任意题材 AI 2D Galgame，不是全世界宏观模拟器。
3. 恢复 JEV 从“次要 NPC / 组织模型”演进为“常规结构化决策与路由层”的历史。
4. 检查 main 的源代码、文档、测试目录、Git 提交和 PR #2–#41。
5. 确认 PR #2–#41 均已合并；PR #42 是文档整合 PR。
6. 建立第一轮静态架构审计，记录通用实体、规则、行动执行、事件运行时和 JEV 路由缺口。
7. 提出 F0–F11 自底向上的开发顺序。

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

**建立架构契约矩阵和模块依赖图。**

交付：

1. 每个现有模块的职责、输入、输出、状态所有权；
2. 允许的依赖方向和禁止的依赖方向；
3. 玩家、NPC、组织三条现有行动路径对照；
4. WorldState、Event、StateDelta、SQLite transaction 的提交边界；
5. 当前重复校验和运行时编排集中点；
6. 最小重构顺序，不进行全仓库推倒重写。

完成后先审阅契约，再进入 F1 通用领域 / 数据内核。

## GitHub Issue 状态解释

- #3：真实 Command Gateway / DeepSeek 与缓存验收，按用户决定延期到 F10。
- #6：SQLite 持久化已有 PR #7、#19；该 Issue 需要核对并标记为历史遗留。
- #15：TXT / Markdown 首期索引已有 PR #16；后续工作是完整性和检索质量，不是从零实现索引。

## 已验证的文档 PR 检查

在 PR #42 的提交 `5613d57d249fe7342b1a21e409a6cf84b2e515c6` 上，GitHub Actions 的 API tests、Web typecheck / production build、Windows launcher / save persistence 三项检查均已通过（workflow run `46354554956`）。后续新提交会触发新的检查，以 PR 页面实时状态为准。

## 未验证事项

- 真实 DeepSeek / JEV API 连通性、模型权限、缓存命中和真实账单未验证。
- 真实多题材长回合游戏尚未完成端到端验收。
- 当前文档中描述的代码规模和模块边界来自静态审计，不等同于运行时性能测量。

## 下一聊天窗口启动步骤

1. 先读 `AGENTS.md`。
2. 再读 `docs/PROJECT_MASTER_PLAN.md`。
3. 再读本文件和 `docs/ROADMAP.md`。
4. 检查 main 最新 commit、PR #42、其他开放 PR / Issue。
5. 对照最新代码核验本状态。
6. 从 F0 的“架构契约矩阵和模块依赖图”继续，不重新设计产品方向。
