# Project Eden 基础架构契约与模块依赖审计（F0）

> Current F3 status (2026-12-01): #160 exact source/structured claim integrity and finite five-gate exit review in [F3_ACCEPTANCE_MATRIX](F3_ACCEPTANCE_MATRIX.md); authoritative current integration and next task in [PROJECT_STATUS](PROJECT_STATUS.md). F3 closes only after #160's verified final PR/main CI and exit record. Historical entries below are dated evidence.

> **状态：** F0 第一轮审计已完成；六项核心决策已由用户确认（2026-11-30）；其余建议仍按 PROPOSED / OPEN 管理  
> **审计基线：** \`main\` @ \`6fc82ed63cc2892ecc966b9bc9cb2622e98dfcb3\`  
> **审计日期：** 2026-11-30  
> **适用项目：** [Project Master Plan](PROJECT_MASTER_PLAN.md)  
> **当前进度：** [Project Status](PROJECT_STATUS.md)  
> **开发顺序：** [Roadmap](ROADMAP.md)

本文是对当前仓库源代码的静态审计和目标架构契约草案。它区分“当前实现事实”与“目标约束 / 建议”，不把建议描述成已经实现的能力。除非用户明确批准，本文中的待决建议不得直接转化为破坏性数据迁移或大规模重构。

---

## 1. 审计结论

Project Eden 已经具备可保留的本地游戏基础：WorldBible、WorldState、SQLite 存档、小说索引、规则执行、NPC 计划和记忆、有限组织模拟、JEV 结构化决策、成本预算和最小场景舞台。

当前最重要的架构债务集中在四个地方：

1. **状态转移逻辑过度集中。** \`state_engine.py\` 有 2,060 行，\`apply_state_delta()\` 从第 321 行延伸到第 1,965 行，承载多种不同领域的校验、事件创建、状态副作用和清理逻辑。
2. **应用协调层缺失。** FastAPI 路由文件 \`main.py\` 直接编排玩家回合、模型、JEV、预算、状态转移和持久化；无独立 TurnCoordinator。两个回合入口存在不同执行顺序。
3. **依赖方向存在倒置。** Repository 调用 Service；部分 Service 又直接调用 StateEngine；持久化、应用编排、领域规则尚未形成清楚边界。
4. **行动协议尚未统一。** 玩家规则行动、NPC 计划行动、NPC 社交互动、组织行动有各自的提议结构和专门校验逻辑，尚未形成共享的 ActionEnvelope / Transition 生命周期。

因此，下一步不应继续扩展玩法，也不应一次性拆分所有文件。应先冻结状态所有权、模块依赖、行动边界和事务契约，再以兼容适配器逐步重构。

### 1.1 当前必须保留的设计优势

- \`rule_engine.py\` 基本独立于数据库、FastAPI 和模型服务，规则执行是确定性的。
- \`apply_state_delta()\` 先深拷贝输入 WorldState，再在副本上结算；不会直接改写调用方持有的原始快照。
- 模型输出是结构化 StateDelta 提议，后端仍会验证实体、地点、知情范围、成员资格、资源范围和重复事件。
- 单个 RulePackage 行动在规则执行层具有原子回滚语义。
- SQLite 回合保存采用 \`BEGIN IMMEDIATE\` 和 \`turn_count\` 条件更新，避免两个并发回合覆盖同一份存档。
- 玩家回合的模型调用和模拟计算发生在数据库写事务之外，避免把网络等待放进 SQLite 事务。
- 现有测试已覆盖大量状态不变量、NPC 知识边界、组织成员资格、规则回滚和存档恢复。

### 1.2 当前不能误判的事实

- “RulePackage v1 已存在”不等于“任意实体和任意行动已通用”。
- “NPC / 组织行动均调用 StateEngine”不等于“它们已共享同一个 Action 协议”。
- “JEV 已接入”不等于“JEV 主导所有常规结构化决策的目标已完成”。
- “append_turn 有并发保护”不等于“重复请求有幂等键或并发行为已被专门测试”。
- “WorldState 是 JSON 快照”不等于“所有游戏和技术数据都已经有合理的所有权分离”。

---

## 2. 当前模块清单与职责

以下行数来自审计基线的 GitHub 文件内容，不代表运行时性能或模块复杂度的唯一指标。

| 当前模块 | 规模 | 当前职责 | 当前主要问题 |
|---|---:|---|---|
| \`app/main.py\` | 590 行 | FastAPI 路由、设置接口、世界构筑、游戏回合编排、存档端点 | API 与应用协调职责混合 |
| \`app/schemas.py\` | 749 行 | WorldBible、WorldState、StateDelta、NPC / 组织提议、API 请求响应 | 领域模型和传输 DTO 混在一个文件 |
| \`app/database.py\` | 247 行 | SQLite 路径、schema 迁移、连接、备份、恢复 | 同时承担数据库生命周期和迁移 |
| \`repositories/sessions.py\` | 208 行 | 世界 / 存档读写、创建、推进、删除 | 反向依赖 StateEngine 和 SourceRepository |
| \`repositories/sources.py\` | 176 行 | 小说原文、chunk 持久化与检索 | Repository 同时执行文本切块和检索评分 |
| \`services/state_engine.py\` | 2,060 行 | 初始状态、在场解析、StateDelta 校验和状态转移 | 多个领域子系统集中在一个函数中 |
| \`services/rule_engine.py\` | 245 行 | 规则包校验、条件、成本、效果和确定性结算 | 已接入玩家规则行动，但实体映射范围有限 |
| \`services/decision_router.py\` | 231 行 | JEV 玩家行动路由、低风险规则动作快路径 | 当前只覆盖狭窄的明确动作集合 |
| \`services/jev_simulation.py\` | 1,270 行 | JEV 批量 NPC / 组织决策、候选行动构造和提议 | 决策构造、模型调用、提议生成和状态执行混合 |
| \`services/story_director.py\` | 155 行 | 主叙事模型调用、结构化回合解析和本地回退 | 直接依赖 StateEngine 的 fallback helper |
| \`services/world_compiler.py\` | 257 行 | 世界构筑模型调用、WorldBible 归一化 | 模型适配与世界构筑用例混合 |
| \`services/prompt_builder.py\` | 345 行 | 世界构筑与剧情提示词 | 需继续保持稳定前缀和最小上下文 |
| \`services/jev_client.py\` | 153 行 | JEV HTTP 请求与响应解析 | 应保持为 Provider Adapter |
| \`services/llm_client.py\` | 145 行 | 主模型 HTTP 请求、JSON 和 usage 解析 | 应保持为 Provider Adapter |
| \`services/budget_manager.py\` | 250 行 | 价格、Token 估算、预算检查 | 当前技术预算状态与 WorldState 混合 |
| \`services/usage_tracking.py\` | 65 行 | 模型调用 usage 记录 | 当前写入 WorldState |
| \`services/source_indexer.py\` | 176 行 | 纯文本分章、切块和偏移计算 | 算法纯净，但被 Repository 直接调用 |
| \`services/scene_director.py\` | 111 行 | ScenePlan 规范化 | 边界相对清晰 |
| \`apps/web/src/App.tsx\` | 1,634 行 | 首页、建世界、设置、存档、游戏视图和 UI 状态 | 前端应用组件过度集中 |
| \`apps/web/src/lib/worldClient.ts\` | 380 行 | API 请求、错误处理、本地回退和本地状态初始化 | API Adapter 与本地 Runtime 混合 |
| \`apps/web/src/types.ts\` | 498 行 | 前端领域和 API 类型 | 与 Pydantic schemas 手工双份维护 |
| \`apps/web/src/components/SceneStage.tsx\` | 95 行 | PixiJS 场景舞台组合 | 边界较清晰 |

当前 API 包内没有独立的 \`domain/\` 或 \`application/\` 目录。当前结构以 \`main.py + repositories + services + schemas.py\` 为主。

### 2.1 前端职责现状

- \`App.tsx\` 调用 \`worldClient.ts\`，并持有世界创建、存档、设置和游戏视图的主要 UI 状态。
- \`worldClient.ts\` 通过本地 API 请求后端；关闭本地 API 时又调用 \`localRuntime.ts\` 提供确定性回退。
- \`SceneStage.tsx\` 负责把 ScenePlan、WorldState 位置和素材清单组合为 PixiJS 舞台。
- 前端只应消费 API 返回的权威 WorldState；不应自行决定 NPC 行动、规则结算或事实事件。

---

## 3. 当前直接依赖图

以下是源代码 import 关系的简化视图，不是未来架构图。

\`\`\`mermaid
flowchart TD
    UI["React App.tsx"] --> CLIENT["worldClient.ts"]
    CLIENT --> LOCAL["localRuntime.ts"]
    CLIENT --> API["FastAPI main.py"]
    UI --> STAGE["SceneStage / PixiJS"]

    API --> SCHEMAS["schemas.py"]
    API --> DB["database.py"]
    API --> SESSION_REPO["repositories.sessions"]
    API --> SOURCE_REPO["repositories.sources"]
    API --> STORY["story_director"]
    API --> ROUTER["decision_router"]
    API --> SIM["jev_simulation"]
    API --> COMPILER["world_compiler"]
    API --> STATE["state_engine"]
    API --> PROVIDERS["llm_client / jev_client"]

    SESSION_REPO --> DB
    SESSION_REPO --> SCHEMAS
    SESSION_REPO --> STATE
    SESSION_REPO --> SOURCE_REPO
    SOURCE_REPO --> DB
    SOURCE_REPO --> SCHEMAS
    SOURCE_REPO --> INDEXER["source_indexer"]

    STORY --> PROMPT["prompt_builder"]
    STORY --> BUDGET["budget_manager"]
    STORY --> STATE
    STORY --> LLM["llm_client"]
    STORY --> SCENE["scene_director"]

    ROUTER --> JEV["jev_client"]
    ROUTER --> RULE["rule_engine"]
    ROUTER --> BUDGET

    SIM --> JEV
    SIM --> STATE
    SIM --> USAGE["usage_tracking"]
    SIM --> BUDGET

    COMPILER --> LLM
    COMPILER --> PROMPT
    COMPILER --> RULE

    STATE --> RULE
    STATE --> SCHEMAS
    PROMPT --> SCHEMAS
    PROMPT --> RULE
    BUDGET --> LLM
    USAGE --> LLM
    USAGE --> BUDGET
\`\`\`

### 3.1 直接依赖审计

| 依赖关系 | 现状 | 判断 |
|---|---|---|
| API → Repositories / Services | main.py 直接调用大量模块 | API 组合职责过重，需引入 Application Use Cases |
| SessionRepository → StateEngine | Repository 创建存档时调用 create_initial_world_state | 依赖方向倒置；状态工厂应由应用层调用后传入 Repository |
| SessionRepository → SourceRepository | 创建存档时直接调用 source 文档写入 | 同一数据库事务有价值，但应用用例应负责组合两个 Repository |
| SourceRepository → SourceIndexer | Repository 内部切块并评分 | 纯索引算法应由 SourceIndexing Use Case 调用，Repository 只负责读写 |
| StoryDirector → StateEngine | 直接调用 fallback state delta builder | 叙事生成与状态转换服务耦合 |
| JEV Simulation → StateEngine | 生成提议后直接调用 apply_state_delta | 决策层越过统一应用协调层执行状态转移 |
| DecisionRouter → JEV / Rule / Budget | 负责低风险路由 | 方向合理，但职责范围尚窄 |
| StateEngine → RuleEngine | 状态执行调用确定性规则解释器 | 方向合理，应保留 |
| RuleEngine → Pydantic | 无 DB / Provider / FastAPI 依赖 | 良好的纯规则内核边界，应保留 |

### 3.2 需要遵守的依赖方向

目标依赖方向：

\`\`\`text
Presentation
    ↓
API / Transport
    ↓
Application Use Cases / Coordinators
    ↓
Domain Contracts + Domain Services
    ↑
Infrastructure Adapters (Repositories / Providers / SQLite / HTTP)
\`\`\`

具体规则：

1. Domain 不得依赖 FastAPI、React、PixiJS、SQLite、HTTPX 或模型 SDK。
2. Rule Engine 不得调用模型、数据库或网络。
3. Application 可以依赖 Domain、Repository 接口和 Provider 接口。
4. Repository 只负责持久化和查询，不负责世界规则、NPC 决策或叙事。
5. Provider Adapter 只负责请求、响应解析、超时、错误和 usage 归一化，不得写 WorldState。
6. StoryDirector / DecisionRouter / JEV Simulation 只产生叙事或结构化提议；不能直接提交权威状态。
7. 只有统一 StateTransition / StateEngine 可以接受游戏事实变化。
8. API 路由只做 HTTP 输入输出、鉴权 / 本地安全校验和 Use Case 调用，不直接编排一个完整回合。

---

## 4. 权威数据与状态所有权矩阵

### 4.1 当前存储位置

SQLite schema 当前为 v3，核心表如下：

| 表 | 当前内容 | 关系 |
|---|---|---|
| \`worlds\` | \`world_json\`、标题和时间戳 | 静态 WorldDefinition / WorldBible |
| \`game_sessions\` | 当前 StoryTurn、history、turn_count、完整 \`world_state_json\` | 单个游戏存档 |
| \`session_turns\` | 每回合玩家输入和对应 StoryTurn | \`UNIQUE(session_id, turn_index)\` |
| \`source_documents\` | 小说原文、来源名、索引统计 | 每个 session 最多一个源文档 |
| \`source_chunks\` | 章节、字符偏移和 chunk 内容 | 外键关联 source_documents |

当前没有独立的关系数据库 Event 表。WorldEventRecord、NPCMemoryRecord、NPCGoalRecord、NPCPlanRecord、FactionStateRecord 等都保存在 \`game_sessions.world_state_json\` 的 WorldState 快照中。

### 4.2 当前与目标状态所有权

| 数据对象 | 当前权威位置 | 当前写入路径 | 目标唯一写入者 |
|---|---|---|---|
| WorldDefinition / WorldBible | \`worlds.world_json\` | WorldCompiler + SessionRepository | WorldCompiler / WorldEditor Use Case → WorldRepository |
| WorldState 游戏事实 | `game_sessions.world_state_json` | StateEngine、JEV Simulation 修改；SessionRepository 保存；扩展实体动态状态位于 `entity_states` | StateTransitionService |
| StateDelta | 模型 / 本地构造的临时对象 | StoryDirector、JEV Simulation、DecisionRouter | 只作为未接受提议，不作为权威状态 |
| WorldEventRecord | \`WorldState.events\` | StateEngine 生成并校验 | StateTransitionService |
| NPC Memory / Goal / Plan / Task | WorldState 对应数组 | StateEngine 和 JEV Simulation 提议 | StateTransitionService 根据已接受事件更新 |
| RulePackage | \`WorldBible.mechanics\` | WorldCompiler 归一化、RuleEngine 校验 | WorldDefinition / RulePackage 版本化配置 |
| 小说原文与 chunks | source_documents / source_chunks | SourceRepository | SourceIngestion Use Case → SourceRepository |
| 当前 StoryTurn | \`game_sessions.current_turn_json\`，同时存在 session_turns | append_turn 同一事务更新 | TurnCoordinator 产生，SessionRepository 原子保存 |
| 玩家历史 | \`game_sessions.history_json\`，同时 session_turns 记录每轮输入 | append_turn 同一事务更新 | session_turns 作为持久记录；history_json 仅作为派生的有界上下文缓存 |
| 模型 usage / 预算 | 当前仍兼容保存在 WorldState v12 旧字段 | usage_tracking / budget_manager 通过 SessionRuntimeMetadata 领域模型计算，再投影回旧字段 | 后续迁移到独立 SessionRuntimeMetadata / UsageLedger 持久化，不属于世界内事实 |
| Provider Settings | 本机 \`.env\` | Settings API | Settings Use Case / 本地配置 Adapter |
| 前端视图状态 | React 内存 | App.tsx | Presentation；不得成为世界事实来源 |

### 4.3 核心所有权规则

- 一个存档只有一个权威动态 WorldState。
- WorldBible 是相对稳定的世界定义；WorldState 是当前游戏存档中的动态事实。
- StateDelta 是模型或规则产生的提议，不是事实。
- Event 只有通过 StateTransition 接受后才成为事实。
- Memory 必须引用真实事件，并满足角色知情范围。
- 叙事文本、UI 状态、模型上下文和缓存都只是派生内容，不能覆盖 WorldState。
- Repository 可以保存新的快照，但不能在持久化层内自行改变游戏语义。
- Provider 不拥有任何游戏事实的写入权。

### 4.4 技术数据与世界事实分离（已确认）

当前 WorldState v12 仍保留以下兼容字段：

- model_usage、model_usage_total_calls；
- total_estimated_cost_usd、unpriced_model_calls；
- budget_enabled、budget_limit_usd、budget_spent_usd；
- budget_tracking_started_turn、budget_unpriced_calls。

这些字段不属于角色能观察到的世界事实。用户已确认将它们逐步迁移到独立的 SessionRuntimeMetadata / UsageLedger。F1.2 已建立领域模型和旧字段双向兼容投影，并让 usage_tracking / budget_manager 使用该模型；当前仍通过投影写回 WorldState，尚未创建独立数据库表。独立持久化迁移应在明确事务边界、备份、恢复和回滚测试后实施。

### 4.5 扩展实体持久化边界（F1.2）

- worlds.world_json 中的 WorldBible.entities 保存 character / faction / location 之外的静态扩展实体定义。
- game_sessions.world_state_json 中的 WorldState.entity_states 只保存上述扩展实体的动态属性、组件和位置引用。
- 既有 character / faction / location 继续由原 WorldBible 字段和原 WorldState 专用字段作为唯一事实来源；不把旧数据复制到扩展集合。
- EntityCatalog 将 legacy 记录与扩展实体组合成运行时目录；旧结构通过兼容适配器投影，不改变原存档的语义。
- WorldState 当前版本为 v12。读取 v11 及更早 JSON 快照时执行幂等迁移，并在现有 SQLite 写事务中更新快照；SQLite schema 仍为 v3，无需新增表。
- EntityState.location_ref 必须指向当前世界中存在的 location 实体；未知实体、重复引用、legacy 类型写入扩展状态集合均拒绝。
- 扩展实体和动态状态已经覆盖 session round-trip 与数据库备份 / 恢复测试；独立 SessionRuntimeMetadata 表和通用 Action 协议仍未实现。

---

## 5. 当前行动路径

### 5.1 玩家持久化回合

入口：\`POST /api/sessions/{session_id}/turns\`

当前顺序：

1. SessionRepository 读取存档快照。
2. SourceRepository 检索当前行动相关的小说片段。
3. Budget Manager 准备当前存档预算状态。
4. DecisionRouter 判断是否可由 JEV 映射为明确、低风险的本地规则动作。
5. 若 JEV 确认且置信度达到当前阈值，则构造本地动作回合；否则调用 StoryDirector / 主叙事模型。
6. StateEngine 执行 \`apply_state_delta()\`，校验并应用状态提议。
7. 若为本地规则动作，DecisionRouter 完成行动事件和最终结果处理。
8. Usage Tracking 记录主模型调用信息。
9. JEV Simulation 根据时间边界或重大事件，执行相关 NPC / 组织批量决策。
10. SceneDirector 规范化场景计划。
11. SessionRepository 调用 \`append_turn()\`，持久化完整 WorldState、当前 StoryTurn、history 和 session_turns 记录。

注意：第 1–10 步均发生在最终存档写事务之前。最终提交使用存档读取时的 \`turn_count\` 作为乐观并发条件。

### 5.2 非持久化回合

入口：\`POST /api/game/turn\`

当前顺序：

1. 准备或初始化 WorldState。
2. 准备预算。
3. 直接调用 StoryDirector。
4. StateEngine 应用 StateDelta。
5. Usage Tracking 记录主模型 usage。
6. JEV Simulation 处理相关后台决策。
7. SceneDirector 规范化场景。
8. 直接返回 WorldState，不写入 session。

**差异：** 此路径不经过玩家 JEV ActionRouter，且没有 SessionRepository 持久化。它与持久化回合存在重复的业务编排。后续应由同一个 TurnCoordinator 支持不同的 Persistence Policy，而不是维护两套业务流程。

### 5.3 NPC / 组织自主行动

当前触发条件：

- 世界日期跨日且当日尚未评估；或
- 当前回合出现重要程度至少为 4 的新事件，且满足 JEV 冷却间隔。

当前执行：

1. JEV Simulation 组装当前故事相关的候选问题和证据。
2. 对 NPC / 组织进行批量结构化判断。
3. 解析候选选项、置信度和来源事件。
4. 构造 NPCActionProposal、NPCInteractionProposal、FactionActionProposal、NPCRelationshipChangeProposal。
5. 通过 StateEngine 的 \`apply_state_delta()\` 校验成员资格、地点、在场、知情事件、资源范围、重复 ID、计划步骤和行动上限。
6. 返回新的内存 WorldState；最终由玩家回合的 append_turn 一并保存。

当前测试明确限制社会决策批次不把 core / background NPC 纳入普通批量自主决策；模拟保持有限范围。

### 5.4 RulePackage 玩家规则行动

当前实现：

- \`StateDelta.rule_actions\` 最多允许一个动作。
- 只允许玩家控制的 protagonist 发起该类集成行动。
- \`_build_mechanics_state()\` 当前只把 WorldBible 中的 character 和 faction 映射为 MechanicsState 实体。
- RuleEngine 校验规则包、actor / target、位置、条件、成本、效果和成功概率。
- 规则执行在副本上完成；blocked 时返回原始 MechanicsState 的副本，不应用成本和时间。
- 结果由 StateEngine 写回 WorldState.entity_attributes，并创建 rule_action 事件。

**关键差距：** NPC / faction 行动没有统一转换为相同的 ActionRequest / ActionResult；通用规则引擎尚未成为所有行动类型的共同执行内核。

---

## 6. StateEngine 当前处理范围

\`apply_state_delta()\` 当前负责的职责包括：

1. 深拷贝输入 WorldState，初始化或校验 RulePackage 属性。
2. 归一化 faction state、成员和资源。
3. 校验 NPC-NPC 互动、在场和共同知情前因，创建事件与私人记忆。
4. 校验 faction 行动者成员资格、目标、证据、资源守恒和关系变化。
5. 执行 protagonist 的 RulePackage 行动。
6. 根据时间推进生成 NPC 日程事件和目击者记忆。
7. 处理 NPC 旅行抵达。
8. 更新玩家地点、探索地点和世界时钟。
9. 校验普通事件提议。
10. 校验 NPC 计划状态、计划创建和步骤依赖。
11. 校验 NPC 行动、旅行、在场、目标、计划和因果证据。
12. 校验 NPC 记忆来源和角色知情范围。
13. 更新 NPC 目标与任务状态。
14. 更新玩家关系和 JEV 许可的 NPC-NPC 方向性关系。
15. 处理物品、世界标记和状态集合的上限清理。
16. 修剪过期事件引用、记忆、计划、旅行和模型 usage 明细。

这是一种“多领域提议校验与状态转移”的聚合函数。它对输入状态使用深拷贝，但对一个 StateDelta 内不同提议采用逐项验证：无效提议通常被跳过并加入 warnings，其他有效提议仍可应用。因此：

- **单个行动内部**必须具有原子效果语义；
- **一个回合的已接受状态**必须在持久化时整体原子提交；
- 不能把“整个 StateDelta 所有项目全有或全无”误认为当前实现。

后续拆分应先提取纯校验器和领域处理器，再由一个 StateTransitionService 管理处理顺序、事件和副作用。不能把 1,645 行函数简单切成多个文件，却继续允许各模块各自写 WorldState。

---

## 7. SQLite 事务与一致性边界

### 7.1 当前数据库连接

\`database.py\` 当前：

- SQLite schema version：3；
- 使用 WAL journal mode；
- 启用 foreign_keys；
- 设置 busy_timeout；
- 使用进程内 \`DATABASE_LOCK = threading.RLock()\` 串行化连接生命周期；
- \`get_connection()\` 在退出上下文时 commit，异常时 rollback；
- schema migration 在获取连接时检查和执行。

数据库锁的作用范围包括连接上下文的整个生命周期，但玩家回合的模型网络请求发生在 Repository 连接关闭之后，不会持有数据库连接等待模型响应。

### 7.2 创建存档事务

\`create_session()\` 在同一个 get_connection 上下文中：

1. 插入或复用 World；
2. 创建 game_session；
3. 生成初始 WorldState；
4. 保存 WorldState JSON；
5. 写入小说 source_document 和 source_chunks。

当前创建流程可以把世界、存档和小说索引保持在同一数据库提交边界内。目标是保留这一原子性，但将状态初始化和 SourceIndexing / Retrieval 算法从 Repository 内移到 Application Use Case。Application 应通过 Unit of Work 或显式事务上下文，把同一个 SQLite 连接传给 WorldRepository、SessionRepository 和 SourceRepository；不能为了拆 Repository 而把原本一个事务拆成多个独立提交。

### 7.3 推进回合事务

\`append_turn()\` 当前使用：

\`\`\`sql
BEGIN IMMEDIATE;

UPDATE game_sessions
SET current_turn_json = ?,
    history_json = ?,
    turn_count = ?,
    world_state_json = ?,
    updated_at = ?
WHERE id = ?
  AND turn_count = ?;

INSERT INTO session_turns (...);

COMMIT;
\`\`\`

- \`WHERE turn_count = expected_turn_count\` 是乐观并发条件。
- 如果 UPDATE 影响行数不是 1，则返回冲突；API 返回 HTTP 409，要求重新载入存档。
- 当前 StoryTurn、history、turn_count、WorldState 快照和 session_turns 记录在同一事务提交。
- \`session_turns\` 有 \`UNIQUE(session_id, turn_index)\` 约束。
- 模型调用、JEV 调用、状态计算均在此写事务之前完成。

### 7.4 当前一致性风险与缺口

1. 两个客户端可以同时读取同一个 turn_count，并各自完成模型调用；只有最终写入时一个能成功，另一个返回 409。不会覆盖已提交回合，但可能浪费模型调用。
2. 当前没有独立 request id / idempotency key；重复提交同一玩家请求可能重复触发模型计算，最后依赖 turn_count 冲突阻止重复提交。
3. \`history_json\` 与 \`session_turns\` 都保存玩家行动历史；\`current_turn_json\` 与最后一条 session_turns 也存在有意的冗余。
4. Event、Memory、Goal、Plan 等记录只存在 WorldState JSON 快照中，无法直接通过 SQL 做细粒度查询。
5. 模型 usage / budget 与游戏事实存储在同一个 WorldState JSON 中。
6. 当前测试覆盖存档跨请求持久化、备份恢复和旧 schema 迁移，但没有发现专门验证两个并发 session-turn 请求的测试。

### 7.5 建议保留的 V1 持久化原则

- 继续使用本地 SQLite；不引入云数据库或微服务。
- \`worlds.world_json\` 保存静态世界定义。
- \`game_sessions.world_state_json\` 继续作为单个存档的权威快照。
- \`session_turns\` 保存已提交的回合记录。
- 暂不为所有 WorldEventRecord 增加单独事件表；只有出现查询、审计或性能上的明确需求时才评估。
- \`history_json\` 明确为派生的有界提示词历史，不得与 session_turns 形成两个相互独立的权威记录。
- 在 F3 增加 request id / 幂等保护和并发测试；不要把它混入 F0 的纯文档审计。

---

## 8. 目标模块契约

V1 保持**单机模块化单体**，不拆成微服务。逻辑模块可以先通过接口和兼容 Facade 分离，不要求一次性搬动全部文件。

| 目标模块 | 唯一职责 | 输入 | 输出 / 副作用 | 禁止事项 |
|---|---|---|---|---|
| Domain Contracts | 定义 WorldBible、WorldState、Entity、Action、Event 等类型 | 业务数据 | 严格类型与不变量 | 不调用 DB / HTTP / 模型 |
| Rule Engine | 纯确定性规则校验和结算 | RulePackage + Action + Mechanics Snapshot | RuleOutcome | 不读写数据库、不调用模型 |
| State Transition | 验证提议并应用已接受的游戏事实变化 | 当前 WorldState + 已验证行动 / 提议 | TransitionResult + 新 WorldState | 不调用外部模型、不直接持久化 |
| Repositories | 读取 / 写入 / 迁移持久化数据 | 已构造的数据对象 | 数据对象或提交结果 | 不初始化游戏语义、不做 NPC 决策 |
| Source Indexing / Retrieval | 文本解析、分章、切块、检索评分 | 原文和检索查询 | Chunk / Excerpt | 不直接打开 SQLite |
| Provider Adapters | JEV / DeepSeek 请求与响应归一化 | 结构化请求 | 结构化模型结果与 usage | 不写 WorldState |
| Decision Router | 判断本地 / JEV / DeepSeek 的任务路由 | 当前任务、候选动作和预算 | RouteDecision | 不结算事实 |
| Story Director | 生成叙事文本和结构化行动提议 | 已知世界上下文和玩家输入 | StoryProposal | 不提交 WorldState |
| World Compiler | 从原著和原创设定构建 WorldBible | Source / User Input | WorldBible + Provenance | 不创建游戏回合事实 |
| Turn Coordinator | 编排一个完整回合的调用顺序 | Session + Player Action | TurnResult | 不自行实现规则细节 |
| API / Transport | HTTP 验证、状态码和序列化 | HTTP Request | HTTP Response | 不直接编排领域工作流 |
| Presentation | 交互、选项、场景显示和视图状态 | API DTO | UI | 不成为游戏事实来源 |

### 8.1 目标依赖方向

\`\`\`text
React / PixiJS
      ↓
FastAPI Routers
      ↓
Application Use Cases
      ├── TurnCoordinator
      ├── WorldCompilation
      └── SourceIngestion
      ↓
Domain Services / Contracts
      ├── RuleEngine
      └── StateTransition
      ↑
Infrastructure Adapters
      ├── SQLite Repositories
      ├── JEV Provider
      ├── DeepSeek Provider
      └── Local Source Storage
\`\`\`

Infrastructure 实现 Application 所需的 Repository / Provider Port；Domain 不依赖 Infrastructure。模块化单体不要求引入 DI 框架或复杂容器，普通构造函数注入即可。

---

## 9. 统一行动协议草案

这是 F2 的目标接口草案，不是当前已经实现的代码契约。

### 9.1 通用外层 ActionEnvelope

建议所有行动共享以下外层字段：

- \`action_id\`：稳定、可幂等识别的行动 ID；
- \`action_kind\`：动作类型；
- \`actor_ref\`：行动主体 EntityRef；
- \`target_refs\`：目标实体列表；
- \`participant_refs\`：参与者；
- \`location_ref\`：行动地点（如适用）；
- \`requested_by\`：player / npc / group / system；
- \`evidence_event_ids\`：行动者能够获知的证据；
- \`expected_turn_index\`：行动所依据的存档版本；
- \`payload\`：按 action_kind 区分的严格类型化数据；
- \`decision_metadata\`：模型来源、置信度和路由理由等技术元数据，不进入世界事实。

不能把所有行动简化成一个无约束的 dict。通用外层负责身份、参与者、位置、证据、版本和生命周期；具体行动仍使用 discriminated union 或专门的类型化 payload。

### 9.2 统一生命周期

\`\`\`mermaid
flowchart TD
    A["Action Intent / Model Proposal"] --> B["Parse into Typed ActionEnvelope"]
    B --> C["Check Idempotency + Expected Turn"]
    C --> D["Validate Actor / Permission / Target"]
    D --> E["Validate Presence / Knowledge / Evidence"]
    E --> F["Resolve RulePackage / Preconditions / Cost"]
    F --> G["Calculate Outcome + Effects"]
    G --> H["Apply to Isolated State Copy"]
    H --> I["Create Accepted Event + Causal Links"]
    I --> J["Apply Derived Memory / Goal / Relation Updates"]
    J --> K["Return TransitionResult"]
    K --> L["TurnCoordinator persists whole turn atomically"]
\`\`\`

### 9.3 原子性约定

建议明确两层原子性：

- **单个行动原子性：** 一个 ActionEnvelope 的条件、成本、效果和事件要么全部接受，要么全部不接受。Blocked 不扣成本、不推进时间、不留下部分效果。
- **回合持久化原子性：** 一个回合内已接受的所有状态变化、StoryTurn、history、turn_count 和 session_turns 必须在同一个 SQLite 写事务中提交。

同一个回合可以包含多个独立行动提议；一个提议被拒绝不必然使其他独立提议失败，但每个提议必须有明确结果和 warning。不能让无效行动留下部分资源变化。

### 9.4 模型职责

- JEV / DeepSeek 只能输出 ActionEnvelope 或具体类型化提议。
- 模型置信度用于路由和风险判断，不代表规则验证通过。
- 模型不能自行设置权威 actor identity、knowledge ownership 或已接受 event ID；这些由后端从当前状态校验。
- 所有模型输出都必须通过 Domain Schema 和 StateTransition。
- JEV 的结构化判断不直接写入 WorldState。
- StoryDirector 叙事必须与 TransitionResult 一致；若状态提议被拒绝，不能仍把成功后果写成既成事实。

---


### 9.5 F2.1 已实现的请求 / 提案信任边界

F2.1 在 `app/domain/actions.py` 中实现了统一行动协议的第一层契约。此处是请求与提案的数据边界，不代表统一执行生命周期已经接入。

**ActionRequest（可信请求上下文）**
- `action_id`：一次行动请求的稳定关联 ID；F2.1 只建立关联字段，不声称已实现幂等去重，实际幂等处理属于 F3。
- `intent`：请求意图文本。
- `actor_ref`：由可信应用层从玩家身份 / NPC 调度 / 组织上下文中绑定。
- `target_refs`、`participant_refs`：候选目标和额外参与者；角色互斥、引用存在性和权限仍须由后续校验器检查。
- `location_ref`：可信请求上下文中的地点，若提供必须为 location EntityRef。
- `requested_by`：`player / npc / group / system`。
- `evidence_event_ids`：由后端按行动者知识范围提供，不接受模型自行补充。
- `expected_turn_index`：请求所依据的存档回合版本。
- `rule_version`：可选规则包版本快照。

**ActionProposal（非可信候选提案）**
- `proposal_id` 与 `action_id`：候选 ID 和请求关联 ID。
- `action_kind`、`target_refs`、`participant_refs`、`location_ref`：提案建议，不能直接视为通过校验。
- `payload`：由 discriminator 区分的严格类型化联合；首批类型为 `rule`、`interaction`、`plan_step`、`group_operation`。
- `rationale` 与 `decision_metadata`：诊断信息，不属于 WorldState 事实；metadata 的 source / confidence / route_reason 必须由可信运行时归一化。

**强制信任边界**
- ActionProposal 不包含 actor_ref、requested_by、evidence_event_ids、expected_turn_index 或 rule_version。
- 提案的 action_id 必须与 ActionRequest 对应；提案不能把可信 actor 重新声明为 additional participant。默认情况下，提案也不得把可信 actor 作为 target。
- 唯一的 actor-as-target 例外由后端提供不可序列化的 `ActionValidationPolicy`，且必须同时满足：可信来源为 player、actor 为 character、请求绑定当前 RulePackage version、payload 为 `player.rule`、rule_id 精确匹配、规则存在且 `requires_target=True`、`distinct_target=False`。浏览器和模型不能构造或选择该策略；仅有请求中的 self-target 不构成授权。
- NPC plan step、NPC interaction、group operation 不继承该例外；actor-as-participant 始终禁止。RulePackage 执行器继续独立阻止 transfer-to-self。
- 所有 EntityRef、知识、在场、权限、资源和 rule_version 仍须由后续领域校验器基于权威状态验证。
- Payload 参数是有界的 ActionParameter 列表，只接受标量或 EntityRef；拒绝任意嵌套对象、数组、重复键、非有限浮点和未知字段。
- 现有 `app.services.rule_engine.RuleActionRequest` 是 RulePackage 解释器内部的低层 actor / target 绑定。旧名称 `app.services.rule_engine.ActionRequest` 保留为兼容别名；新的通用请求类型为 `app.domain.actions.ActionRequest`。

**F2.1 刻意不做**
- 不接入 StateEngine / StateDelta，不改变现有玩家、NPC 或组织执行路径。
- 不改变 WorldState v12、SQLite schema v3 或任何存档格式。
- 不扩展 DSL 操作，不计算成本 / 效果，不产生 Accepted Event。
- 不调用真实模型服务商。

因此，F2.1 完成只表示统一请求 / 提案契约已建立；F2.2 负责纯兼容适配，F2.3 / F2.4 再完成共享校验和统一结算集成。


### 9.6 F2.2 已实现的 Legacy Action Adapters

F2.2 在 `app/compat/legacy_actions.py` 中提供四个纯转换函数：

- `adapt_rule_action_proposal(proposal, request, catalog)`
- `adapt_npc_action_proposal(proposal, request, catalog)`
- `adapt_npc_interaction_proposal(proposal, request, catalog)`
- `adapt_faction_action_proposal(proposal, request, catalog)`

这些函数只返回通用 `ActionProposal`，不调用 StateEngine、不修改 WorldState、不产生 Accepted Event。

**映射约定**

| 旧模型 | 通用提案 |
|---|---|
| RuleActionProposal | `player.rule` + RuleActionPayload；旧 action_id 保留为 rule_id，request.action_id 保留为本次请求关联 ID |
| NPCActionProposal | `npc.plan_step` + PlanStepActionPayload；plan_id、step_id、operation_kind、status、progress、travel_minutes 保留 |
| NPCInteractionProposal | `npc.interaction` + InteractionActionPayload；interaction_type、summary、importance 保留 |
| FactionActionProposal | `group.operation` + GroupOperationActionPayload；action_type、summary、influence / cohesion / relation delta 和双方资源变化保留 |

**可信上下文要求**

- 玩家规则行动：`requested_by=player`，actor 必须是 catalog 中的 character；target_entity_id 可用 `kind:id` 明确引用，裸 ID 仅在 catalog 中唯一时接受；RulePackage 当前只支持 version 1，且请求必须显式绑定 `rule_version=1`。
- 当 RuleActionProposal 将 actor 本身作为 target 时，adapter 只能通过 `validate_candidate_for_request()` 检查 action_id、请求 target、participant 和 location 的结构绑定；这不是授权。后续 F2.3 必须根据权威 WorldBible RulePackage 构造精确的 `ActionValidationPolicy`，否则 self-target proposal 仍然无效。
- NPC 计划步骤：`requested_by=npc`，actor 必须与 proposal.character_id 一致；source_event_id 必须已由可信应用层放入 request.evidence_event_ids；target / location 从可信请求上下文复制，因为旧 NPCActionProposal 本身不携带这些引用。
- NPC 互动：actor、target、location 必须与请求精确一致；所有 caused_by_event_ids 必须属于可信请求证据。
- 组织行动：`requested_by=group`，actor_ref 为 faction；actor_character_ids 映射到 participant_refs；target_faction / target_character_ids 映射到 target_refs；source_event_id 必须属于可信请求证据。

**通用提案绑定强化**

`ActionProposal.validate_for_request()` 除 action_id 关联和 actor 防重声明外，还拒绝：
- 请求未授权的 target_refs；
- 请求未授权的 participant_refs；
- 与可信请求不一致的 location_ref。

**资源变化表示**

`ActionResourceDelta(resource_key, amount)` 是 GroupOperationActionPayload 的严格类型化子结构；双方资源变化分别放在 `resource_deltas` / `target_resource_deltas`。资源键允许中文，amount 为严格整数；同一侧重复资源键会被拒绝。它们仍然只是提议数据，不代表资源已经变化。

**证据与因果边界**

旧 proposal 中的 source / caused_by event ID 不会被 adapter 自动提升为可信证据。调用方必须先根据权威 WorldState 解析 legacy event alias，并把实际、可用的证据 ID 放入 ActionRequest；adapter 只检查提议引用是否包含在该可信集合中。Knowledge ownership、presence、权限、计划依赖、成员资格、贸易守恒和资源上限仍由旧业务校验器负责。

**F2.2 刻意不做**

- 不把适配器接入 JEV simulation、main.py、StateEngine 或 StateDelta。
- 不将 NPC completed / blocked、组织 delta 或互动提议直接视为已接受结果。
- 不执行任何成本、效果、资源转移、事件创建或状态提交。
- 不改变 WorldState v12、SQLite schema v3、旧存档或 legacy DTO。
- 不调用真实模型服务商。

因此，F2.2 完成只证明旧提议可安全转换并绑定到通用协议；F2.3 仍需在权威状态上建立共享前置校验。

## 10. 逐步重构顺序（不推倒重写）

### F0 — 完成架构契约冻结

- 本文完成模块依赖、状态所有权、行动路径和事务边界第一轮审计。
- 用户已确认六项核心架构决策，见 [PROJECT_MASTER_PLAN.md §0.5](PROJECT_MASTER_PLAN.md)。
- 其余非阻塞建议（例如 current_turn_json 是否作为物化视图、前端何时拆分 App.tsx）继续标记为 PROPOSED，不阻塞 F1。
- 不新增玩法，不做无必要代码拆分。

### F1 — 通用领域 / 数据内核

建议顺序：

1. 在不改变现有 JSON wire format 的前提下，建立独立的 Domain Model 模块。
2. 把 \`schemas.py\` 中稳定的世界定义、实体、WorldState 和事件模型逐步拆出；保留旧 \`app.schemas\` 作为 re-export 兼容层。
3. 定义通用 EntityRef / EntityDefinition / EntityState；先让 character、faction 通过适配器映射到通用实体。
4. 明确可选组件和题材 Profile，不能要求每个世界启用所有机制。
5. 为 WorldState v11 建立明确的版本化迁移入口；不直接改写旧存档。
6. 已确认 ModelUsage / Budget 逐步迁移到独立 SessionRuntimeMetadata / UsageLedger；F1 先建立领域边界和旧数据兼容投影，实际持久化迁移在有备份、迁移和恢复测试后实施。

F1 验收：新增物品、设备、建筑或其他世界实体不需要在 RuleEngine / StateTransition 中添加题材专用 if/else；旧 WorldState v11 可安全读取和迁移。

### F2 — 统一行动与规则内核

1. 定义 ActionEnvelope 和类型化 payload。
2. 把玩家、NPC、组织行动适配为同一个外层协议。
3. 把共同验证（实体、权限、位置、知情、证据、版本）提取为共享服务。
4. 保留各领域专有校验器，例如贸易资源守恒、NPC 计划依赖、关系方向性。
5. 把 RulePackage v1 扩展为版本化、受限 DSL；每个新操作先有输入输出、权限、失败语义和测试。
6. 保留 \`apply_state_delta()\` 作为兼容 Facade，逐步委派给独立处理器，待调用方迁移完成后再移除。

F2 验收：玩家、NPC 和组织的行动具有一致的身份、证据、权限和原子结算保证；没有模型生成代码执行路径。

### F3 — 权威状态与持久化运行时

1. 建立唯一 StateTransitionService。
2. 把 JEV Simulation 从“生成提议并直接调用 StateEngine”改为“只返回提议，由 TurnCoordinator 提交”。
3. 定义事件 ID、因果链接、知情范围和幂等语义。
4. 为回合请求增加 request id / idempotency protection。
5. 明确 WorldState 快照、turn history 和事件记录的持久化一致性。
6. 增加并发提交、重复请求、回滚、崩溃恢复和旧存档迁移测试。
7. 解决叙事文本与已接受状态不一致的问题。

F3 验收：拒绝的提议不能成为事实；失败回合不留下部分提交；同一 request 重放不会重复结算；重启恢复同一权威状态。

#### F3-C implementation addendum — PR #80 (2026-12-01)

The first F3-C slice is merged at `bc2a3177deeff18a4a37fa66fd6f434047146511`. For generic location-bound story events, the backend now filters declared participants against authoritative post-transition presence and derives `known_by_character_ids` from accepted participants plus co-located witnesses. Model-authored knowledge claims do not grant remote characters access. Locationless events retain declared participants but infer no extra witnesses. NPC memory validation continues to require the owner in the accepted source event's knowledge scope. PR / push CI passed API 553 / 1 warning, Web and Windows; post-merge main CI 46545958262 passed all three jobs. This is a bounded F3-C slice, not completion of global event acceptance, causal graph integrity, relationship / side-effect redesign or F3-D request idempotency.

#### F3-C implementation addendum — PR #82 (2026-12-01)

PR #82 merged at `9ec2773165b25b3b750beee8168b282edc58afe2` (exact head `cd5c8657012a4d49e282af0565c31889962072dc`). The shared causal resolver now rejects source events whose absolute world time is strictly later than the event being accepted, across NPC interaction, faction action, generic story event, NPC travel departure and NPC plan action paths. Equal timestamps remain valid to preserve opening-scene evidence and same-invocation ordered chains. The parameterized regression accepts equality and rejects one-minute-later / next-day evidence. PR / push CI 46547899803 / 46547846583 and post-merge main CI 46548237572 passed API 556 / 1 warning, Web and Windows. The audit found that state transitions return detached candidates and `append_turn` atomically commits snapshot / current turn / history, while whole-StateDelta proposal filtering remains per-proposal. Non-causal side-effect `source_event_id` time eligibility, historical event-graph cycles / duplicate IDs and whole-delta rollback remain separate F3-C work; request idempotency remains F3-D.

#### F3-C implementation addendum — PR #84 (2026-12-01)

PR #84 merged at `e9923567f81680d9026fdbe81c00b1aa6f3f91be` (exact head `9aa8d30353c010d6e05bc9584a062b647c164689`). The NPC-NPC relationship side-effect validator now rejects an otherwise trusted / known / bilateral `npc_interaction` source whose absolute world minute is later than the current post-transition WorldState clock. The guard is intentionally local and does not reuse or modify the PR #82 causal resolver. Eight regression cases cover earlier / equal / one-minute-future / next-day source times with absent / existing relationships; future evidence cannot create or mutate a relationship. PR / same-head push CI 46550252069 / 46550221814 and post-merge main CI 46550529908 passed API 564 / 1 warning, Web and Windows. The other non-causal source-event paths (NPC memory, goal, task and plan status / creation) remain to be audited and gated separately; WorldState v13 / SQLite v3 remain unchanged. F3-C continues; request idempotency remains F3-D.

### F4 — 运行时协调与决策路由

1. 引入 TurnCoordinator，统一持久化和非持久化游戏回合的业务流程。
2. API 只调用 TurnCoordinator，不重复编排 JEV、StoryDirector 和 StateEngine。
3. 定义 Provider Port 与 MockJevClient / MockDeepSeekClient。
4. JEV 处理适合结构化候选判断的常规任务；复杂、含糊、高影响任务升级 DeepSeek。
5. 事件调度只唤醒与当前故事相关的人物和组织。
6. 真实服务商连接仍延期到 F10。

---

## 11. 当前测试基线与需要补充的测试

审计基线中有 13 个 Python 测试文件，源码中约 149 个 \`test_*\` 函数定义（参数化测试会扩展实际用例数）。

| 测试文件 | 测试函数数 | 主要覆盖 |
|---|---:|---|
| test_api.py | 13 | API、无模型回退、存档生命周期、配置安全、usage |
| test_backup_restore.py | 4 | 备份恢复、损坏文件、版本和大小限制 |
| test_budget_manager.py | 9 | Token / 成本估算、预算、回退 |
| test_database_migrations.py | 1 | v1 数据库迁移至当前 schema |
| test_jev_settings.py | 4 | JEV 配置和连接响应 |
| test_jev_simulation.py | 28 | JEV 路由、批量决策、证据、组织和 NPC 行为 |
| test_prompt_builder.py | 18 | 缓存前缀、历史边界、知识隔离和提示词结构 |
| test_rule_engine.py | 9 | 多题材规则、资源、原子回滚和随机复现 |
| test_scene_director.py | 4 | 场景计划归一化 |
| test_source_indexer.py | 4 | 章节、chunk 和原文偏移 |
| test_sources.py | 2 | 索引检索和删除级联 |
| test_state_engine.py | 44 | 时间、事件、记忆、计划、关系、组织、规则和状态不变量 |
| test_world_bible.py | 9 | WorldBible 来源可信度、归一化和规则包 |

### 11.1 已有测试应继续保留

- 原子规则回滚和确定性随机结果；
- NPC 私人记忆、共同知情和在场；
- NPC 计划步骤、旅行和因果证据；
- faction 成员资格、资源上限和贸易守恒；
- 旧 WorldState 的兼容读取；
- Prompt 稳定前缀和知识隔离；
- 存档持久化、备份恢复和删除级联；
- 无真实模型凭证时的本地回退。

### 11.2 当前未发现的关键测试

1. 两个并发请求基于同一个 turn_count 推进同一存档，必须只有一个成功，另一个得到明确 409。
2. 相同 request id 重试不得重复执行模型提议、状态转移和事件创建。
3. \`current_turn_json\`、\`history_json\`、\`turn_count\` 和 \`session_turns\` 在异常中断后仍保持一致。
4. 同一个 ActionEnvelope 通过玩家、NPC、组织三个入口执行时，必须遵守相同基础校验和原子性。
5. StoryDirector 叙事与 StateTransition 拒绝 / 失败结果的一致性测试。
6. 五种以上题材的连续多回合状态不变量测试。
7. StateTransition 各处理器之间的事件幂等、因果链和状态副作用测试。
8. 从 WorldState v11 到后续新版本的迁移、备份和恢复测试。

测试数量不是目标；每个核心契约都必须有可复现的正向、失败和边界测试。

---

## 12. 已确认决策与剩余建议

### 12.1 已确认（CONFIRMED，2026-11-30）

1. V1 保持单机模块化单体，不拆微服务。
2. Event 暂时继续保存在 WorldState 快照中，不立即新增独立事件表。
3. `session_turns` 是持久回合记录；`history_json` 是派生的有界提示词上下文缓存。
4. 模型 usage / budget 逐步迁移到独立 SessionRuntimeMetadata / UsageLedger，并兼容旧 WorldState v11。
5. 单个行动原子结算；整个回合在单个 SQLite 事务中原子持久化。
6. StateEngine 渐进拆分，保留兼容 Facade，不推倒重写。

### 12.2 仍为 PROPOSED / OPEN 的非阻塞建议

以下建议尚未单独获得用户确认，不得提前当成强制约束：

| 问题 | 建议默认方案 | 原因 |
|---|---|---|
| `current_turn_json` | 作为最新回合物化视图，与 session_turns 在同一事务更新 | 兼顾快速恢复和回合记录 |
| 前端重构 | F0–F4 先冻结 API DTO 和领域契约，随后渐进拆分 App.tsx | 避免前后端同时大规模变更 |

其余建议在对应实施阶段再审阅；涉及存档 schema 和 WorldState 持久化格式迁移的具体方案，仍必须在代码实施前明确兼容路径、备份和测试。

---

## 13. F0 完成标准

只有满足以下条件，才将 F0 标记为完成：

- [x] 审计 main 当前模块和直接依赖关系。
- [x] 识别 Repository → Service 依赖倒置。
- [x] 识别 main.py 中重复回合编排。
- [x] 识别 StateEngine 聚合函数和多领域职责集中。
- [x] 梳理 WorldBible、WorldState、StateDelta、Event、Usage 的当前所有权。
- [x] 梳理玩家、NPC、组织和 RulePackage 四条行动路径。
- [x] 梳理 SQLite 创建存档、推进回合、并发检查和恢复边界。
- [x] 形成目标模块职责和依赖规则。
- [x] 形成 F1–F4 最小重构顺序和测试缺口。
- [x] 用户审阅并确认六项核心架构建议。
- [x] 将确认后的决定同步到 PROJECT_MASTER_PLAN.md §0.5。

**当前判断：** F0 已完成。非阻塞建议仍可在对应阶段再审阅；F1 已启动。下一步是建立通用实体、属性、组件模型和旧 WorldBible / WorldState 兼容适配，不立即把 2,060 行 StateEngine 拆成大量文件。

---

## 14. 本文使用的源代码证据

审计基线为 \`main\` @ \`6fc82ed63cc2892ecc966b9bc9cb2622e98dfcb3\`：

- \`apps/api/app/main.py\`：第 1–590 行；回合入口约第 396–588 行。
- \`apps/api/app/database.py\`：第 1–247 行；连接生命周期约第 119–140 行；备份和恢复约第 142–246 行。
- \`apps/api/app/schemas.py\`：第 1–749 行；WorldState 第 529–567 行；StateDelta 第 568–590 行。
- \`apps/api/app/repositories/sessions.py\`：第 1–208 行；创建存档约第 24–90 行；推进回合约第 139–187 行。
- \`apps/api/app/repositories/sources.py\`：第 1–176 行。
- \`apps/api/app/services/state_engine.py\`：第 1–2,060 行；apply_state_delta 第 321–1,965 行。
- \`apps/api/app/services/rule_engine.py\`：第 1–245 行。
- \`apps/api/app/services/decision_router.py\`：第 1–231 行。
- \`apps/api/app/services/jev_simulation.py\`：第 1–1,270 行。
- \`apps/api/app/services/story_director.py\`：第 1–155 行。
- \`apps/api/app/services/world_compiler.py\`：第 1–257 行。
- \`apps/api/app/services/prompt_builder.py\`：第 1–345 行。
- \`apps/web/src/App.tsx\`：第 1–1,634 行。
- \`apps/web/src/lib/worldClient.ts\`：第 1–380 行。
- \`apps/web/src/types.ts\`：第 1–498 行。

源代码、自动化测试和 GitHub CI 是实现状态的证据；本文不代表真实 DeepSeek / JEV Provider 已经通过验收。

### F2.3 — payload-specific action validation

共享校验器在 request / proposal correlation、entity reference、trusted source / actor、presence、knowledge 与 evidence 之后，按 typed payload 分派专有校验器。各校验器只读取 detached WorldDefinition / WorldState，不应用效果、不结算成本、不创建事件。

| Typed payload | Required authoritative checks |
|---|---|
| `rule` | RulePackage schema / version / rule ID、target cardinality、`distinct_target`、supported target kind、rule-specific `same_location` |
| `plan_step` | plan ownership / active status、unique step、operation kind、dependency completion、status / progress monotonicity、exact target / location、travel destination / duration / active journey |
| `interaction` | exactly one distinct character target、supported interaction kind、trusted location、no unsupported extra participants; shared presence / knowledge / evidence checks remain authoritative |
| `group_operation` | canonical faction actor and initialized faction state、representative membership、operation allowlist、target faction / target-member binding |

Membership authority remains `CharacterProfile.faction_ids`; an arbitrary extension organization must fail closed until a separately versioned membership contract exists. A faction is not itself a physically present character: only actual representatives are checked for presence when a location is declared.

`ActionValidationPolicy` is a backend-only validation capability, not part of the serialized request / proposal contract. It scopes RulePackage self-targeting to one exact current rule and version. The RulePackage executor remains responsible for deterministic effect validation and atomic settlement; in particular, its existing self-transfer guard is not bypassed by allowing a rule to target its own actor.


## F3-C third-slice sub-slice — NPC Memory source-event world-time eligibility (PR #86, merged)

### Current implementation evidence

- Scope: `StateTransitionService.apply_legacy_delta`, NPC Memory proposal processing in `apps/api/app/services/state_transition.py`.
- Existing checks remain in place: character identity, canonical source-event resolution, trusted historical / current-invocation turn boundary, source-event existence, owner knowledge scope and duplicate-memory prevention.
- The memory path now compares:
  - source absolute minute: `(source_event.day_index - 1) * 1440 + source_event.minute_of_day`;
  - current absolute minute: `(state.day_index - 1) * 1440 + state.minute_of_day`.
- A strictly later source is rejected before `NPCMemoryRecord` creation. Earlier and equal timestamps remain eligible. This is a local non-causal side-effect guard and does not reuse the causal resolver or the relationship-specific PR #84 guard.

### Regression and acceptance

- `apps/api/tests/test_state_engine.py::test_npc_memories_reject_future_world_time_evidence` covers offsets -1, 0, +1 and +1440 minutes with a valid historical `turn_index` and an owner who knows the source event.
- Future evidence produces no memory and leaves the input WorldState / memory collection unchanged.
- PR #86 exact head `dd2687c1dd0e6deb34e3d45c495ce3e3835f6bc6`; base `130296eea5f21eab6722cef7cef19ccfe3f728bb`; compare 3 ahead / 0 behind; exactly two files changed.
- PR CI 46553666215 and post-merge main CI 46553907477 passed API 568 / 1 warning, Web typecheck / production build and Windows launcher / persistence.
- No Goal, Task or Plan change; no causal resolver / relationship cutoff change; no WorldState v13 / SQLite v3 migration. The next independent audit is NPC Goal; Task and Plan remain separate follow-ups.


## F3-C third-slice sub-slice — NPC Goal update source-event world-time eligibility (PR #89, merged)

### Current implementation evidence

- Scope: `StateTransitionService.apply_legacy_delta`, the `delta.npc_goal_updates` proposal loop in `apps/api/app/services/state_transition.py`.
- Existing validation remains: canonical source-event ID resolution, trusted historical / current-invocation turn boundary, source-event existence, goal-owner knowledge scope, valid goal identity, allowed status transitions and monotonic progress.
- The Goal path compares source absolute minute `(source_event.day_index - 1) * 1440 + source_event.minute_of_day` with current post-transition state absolute minute `(state.day_index - 1) * 1440 + state.minute_of_day`.
- A strictly later source is rejected before mutating `NPCGoalRecord`; earlier and equal timestamps remain eligible.

### Regression and acceptance

- `apps/api/tests/test_state_engine.py::test_npc_goal_updates_reject_future_world_time_evidence` covers offsets -1, 0, +1 and +1440 minutes with a valid historical `turn_index` and a source known by the goal owner.
- Future evidence leaves the complete `npc_goals` collection unchanged; accepted evidence updates progress, current step, last event ID and updated turn. The input WorldState snapshot remains unchanged.
- PR #89 exact head `f130b598b26ffc26cfedd8fbb0a58dc5d03caaa6`; base `7b357d03fbf6faa87c76165d3a7f8d16f0b98f7b`; compare 3 ahead / 0 behind; exactly two files changed.
- PR CI 46555232155 and post-merge main CI 46555467875 passed API 572 / 1 warning, Web typecheck / production build and Windows launcher / persistence.
- No Task / Plan change; no causal resolver / relationship / Memory change; no WorldState v13 / SQLite v3 migration. The next isolated audit is Task `task_updates`.


## F3-C third-slice sub-slice — NPC Task source-event world-time eligibility (PR #91, merged)

### Current implementation evidence

- Scope: `StateTransitionService.apply_legacy_delta`, the `delta.task_updates` proposal loop in `apps/api/app/services/state_transition.py`.
- Existing validation remains: canonical source-event resolution, trusted historical / current-invocation turn boundary, source-event existence, knowledge by every task owner, valid task identity / owner / goal / location bindings, task lifecycle and monotonic progress.
- The Task path compares source absolute minute `(source_event.day_index - 1) * 1440 + source_event.minute_of_day` with current post-transition state absolute minute `(state.day_index - 1) * 1440 + state.minute_of_day`.
- A strictly later source is rejected before the loop either appends a new `WorldTaskRecord` or mutates an existing task's status, progress, related event IDs or update turn.

### Regression and acceptance

- `apps/api/tests/test_state_engine.py::test_task_updates_reject_future_world_time_evidence` covers offsets -1, 0, +1 and +1440 minutes for both a new task and an existing task (8 cases).
- Earlier / equal evidence creates or updates the task and links the source event. Future evidence leaves the entire `tasks` collection unchanged. The input WorldState snapshot remains unchanged.
- PR #91 exact head `11665e71ad667912cc81dcea88da9a8e5b21466f`; base `bdebe528eec5e9e943ed009a14ce31c5259e4230`; compare 3 ahead / 0 behind; exactly two files changed.
- PR CI 46556710116 and post-merge main CI 46556937953 passed API 580 / 1 warning, Web typecheck / production build and Windows launcher / persistence.
- No Plan status / creation change; no causal resolver / relationship / Memory / Goal change; no WorldState v13 / SQLite v3 migration. The next independent audit is NPC Plan status updates.


## F3-C third-slice sub-slice — NPC Plan status update source-event world-time eligibility (PR #93, merged)

### Current implementation evidence

- Scope: `StateTransitionService.apply_legacy_delta`, the `delta.npc_plan_status_updates` proposal loop in `apps/api/app/services/state_transition.py`.
- Existing validation remains: canonical source-event resolution, trusted historical / current-invocation turn boundary, source-event existence, plan-owner knowledge scope, plan identity and allowed status transitions.
- The Plan status path compares source absolute minute `(source_event.day_index - 1) * 1440 + source_event.minute_of_day` with current post-transition state absolute minute `(state.day_index - 1) * 1440 + state.minute_of_day`.
- A strictly later source is rejected before mutating `NPCPlanRecord.status`, `status_reason`, `last_event_id` or `updated_turn`; earlier and equal timestamps remain eligible.

### Regression and acceptance

- `apps/api/tests/test_state_engine.py::test_npc_plan_status_updates_reject_future_world_time_evidence` covers offsets -1, 0, +1 and +1440 minutes with a valid existing plan and a source known by its owner.
- Future evidence leaves the complete `npc_plans` collection unchanged; accepted evidence updates status, reason, last event ID and updated turn. The input WorldState snapshot remains unchanged.
- PR #93 exact head `8e3ec184ad17b867ea9dd9a2b2635bca402fed6d`; base `4e6c8cea9c3aa6cfa5edd2671a2aa93ba148820e`; compare 3 ahead / 0 behind; exactly two files changed.
- PR CI 46557966285 and post-merge main CI 46558187301 passed API 584 / 1 warning, Web typecheck / production build and Windows launcher / persistence.
- No Plan creation change; no Task / Goal / Memory / relationship / causal resolver change; no WorldState v13 / SQLite v3 migration. The next isolated audit is Plan creation.


## F3-C non-causal source-event world-time eligibility — completion matrix (through PR #95)

| Evidence path | Acceptance boundary | Verification |
|---|---|---|
| NPC-NPC relationship changes | Local absolute-world-minute cutoff; both participants know the interaction | PR #84 |
| NPC Memory | Local absolute-world-minute cutoff; owner knows the event | PR #86 |
| NPC Goal updates | Local absolute-world-minute cutoff; goal owner knows the event | PR #89 |
| Task create / update | Local absolute-world-minute cutoff; every owner knows the event | PR #91 |
| NPC Plan status updates | Local absolute-world-minute cutoff; plan owner knows the event | PR #93 |
| NPC Plan creation | Local absolute-world-minute cutoff; plan owner knows the event | PR #95 |
| Faction action causes | `_resolve_causal_event_ids` with current absolute-minute cutoff | PR #82 |
| NPC plan-step action causes | `_resolve_causal_event_ids` with current absolute-minute cutoff before state commit | PR #82 |

### NPC Plan creation source-event time eligibility (PR #95)

- Scope: `StateTransitionService.apply_legacy_delta`, the `delta.npc_plan_creations` proposal loop in `apps/api/app/services/state_transition.py`.
- Existing validation remains: canonical source-event resolution, trusted historical / current-invocation turn boundary, source-event existence, plan-owner knowledge scope, active goal, unique plan identity, bounded steps and dependency validity.
- The source absolute minute `(source_event.day_index - 1) * 1440 + source_event.minute_of_day` must be no greater than the current post-transition state absolute minute `(state.day_index - 1) * 1440 + state.minute_of_day`.
- A strictly later source is rejected before appending `NPCPlanRecord`; earlier and equal timestamps remain eligible.
- `apps/api/tests/test_state_engine.py::test_npc_plan_creations_reject_future_world_time_evidence` covers offsets -1, 0, +1 and +1440 minutes with valid historical turn evidence known by the plan owner. Future evidence leaves `npc_plans` unchanged; accepted evidence creates an active plan and binds event / turn metadata.
- PR #95 exact head `96b06e3b4c8977b97ab084083bb1d11494ba43da`; base `72dd195797a9111cef02c62c927836db2d6be2c5`; compare 2 ahead / 0 behind; exactly two files changed. PR CI 46558805233 and main CI 46559132948 passed API 588 / 1 warning, Web and Windows.
- Duplicate historical event ID ambiguity was addressed by PR #98 at the StateTransition boundary; the next isolated audit is self-loops and multi-node cycles in the historical `caused_by_event_ids` graph.

## F3-C implementation addendum — historical event ID uniqueness preflight (PR #98, merged)

PR #98 merged at `9b8e699245b69ebfc03a145683dbcc282d9489d0` (exact head `f499e5635e160fd2baaf02dbbb4ec55cd76fbf2c`, base `c9c19d07e018d9a77f8e119dd4b7b80e574899b5`). The StateTransition boundary now counts the IDs in the authoritative input `current_state.events` before migration, index construction or any side effect. If any historical `WorldEventRecord.id` is duplicated, it returns an unchanged deep copy and a specific warning. This prevents first-match and last-value dictionary lookups from resolving one evidence reference to different records. The regression constructs conflicting duplicate records and submits a delta that would advance time, change location and add a memory; the returned snapshot and original input remain unchanged. Exact-head PR CI 46560475029 and post-merge main CI 46560640214 passed API 589 / 1 warning, Web and Windows. No schema validator or migration was added; WorldState v13 / SQLite v3 remain unchanged. PR #97's narrower evidence-only variant was closed as superseded by #98.

### Next isolated F3-C event-graph task

- Historical causal-cycle detection was completed by PR #100; the next isolated audit is the absolute-world-time ordering of retained historical causal parent / child edges whose two endpoints both exist.

## F3-C implementation addendum — historical causal-cycle preflight (PR #100, merged)

PR #100 merged at `7723a344fbbade8c3323520effa9dc44cc4a00e1` (exact head `4b8936592f4dbfaf4f7010a16b8a7856ee1621a5`, base `16855f07bae5780c7d4c545a6ac3461f1c0d9393`). At the StateTransition boundary, after duplicate event-ID preflight and before migration or any side effect, a DFS checks the existing historical `caused_by_event_ids` graph. Self-loops and multi-node cycles return an unchanged deep copy and a specific warning. Edges to missing IDs are ignored; no dangling-reference repair or event-history rewrite occurs. Tests cover self-loop, two-node cycle, three-node cycle and an accepted acyclic chain. Exact-head PR CI 46561949975 and post-merge main CI 46562141301 passed API 593 / 1 warning, Web and Windows. No WorldState v13 / SQLite v3 schema change.

### Next isolated F3-C event-graph task

- Historical causal-edge world-time ordering is complete in PR #102. The next proposed stage is F3-D1 request idempotency, which requires explicit approval of SQLite schema v3 → v4.

## F3-C implementation addendum — retained historical causal-edge world-time ordering (PR #102, merged)

PR #102 merged at `90463d83333d5a61b0954c52873fed46f0fa28d3` (exact head `b2d38f38dd3db0bf1d833efb5eb5457620dc6d71`, base `5932197cf8ad0c7c9451e3d538b4a3a37218ace0`). The StateTransition boundary now validates retained historical causal edges after duplicate-ID / cycle preflights and before migration or side effects. For each edge whose parent and child both exist, the parent's absolute world minute must be no later than the child's; earlier / equal-time edges pass, future parents reject with an unchanged deep copy and warning. Missing endpoints are ignored. Tests cover offsets -1, 0, +1 and +1440. PR CI 46563148749 and post-merge main CI 46563370838 passed API 597 / 1 warning, Web and Windows. No schema or resolver changes; WorldState v13 / SQLite v3 remain unchanged.

### StateDelta acceptance contract

StateDelta validation is per proposal: invalid proposals are skipped with warnings while independent valid proposals may still be accepted. The existing mixed valid / invalid regression explicitly asserts this. `apply_state_delta` deep-copies the input WorldState; the API persistence boundary uses `append_turn` with `BEGIN IMMEDIATE` and `expected_turn_count` to commit StoryTurn, history, turn_count, WorldState and `session_turns` atomically. Do not convert this into global all-or-nothing StateDelta rollback without a separate architecture decision.

### Next stage — F3-D1 request idempotency (approval required)

The Draft PR #48 §6.5 proposal adds nullable `request_id` / `request_hash` to `session_turns`, a unique `(session_id, request_id)` index, and SQLite schema v3 → v4 migration with backup / restore tests. It is explicitly a PROPOSED DEFAULT. No database migration is authorized by this handoff; obtain explicit user approval before implementing F3-D1.


## F3-F — accepted story-event type boundary (PR #119, merged)

- `StateDelta.events` contains `WorldEventProposal` values; these are proposals, not authoritative records. StateTransition creates accepted records for these proposals as `WorldEventRecord.event_type == "story_event"`.
- `reconcile_rejected_story_event_claims` may treat a summary as accepted only when the matching accepted record is a `story_event`. A same-summary `npc_interaction`, `faction_action`, `npc_action` or other event type must not authorize the proposal.
- Matching remains exact-summary only; this slice does not add fuzzy text matching or event-ID / historical-time matching.
- PR #119 exact head `31e9d98cd3a5d1bb2f63feaf673a8239bb89d515`, base `c534150f1e042a255f03d5ed96f0803791b8bb7d`, compare 2 ahead / 0 behind. PR CI 46572272792: API 615 passed / 1 warning, Web / Windows success. Merge/main SHA `2e7b736895c90d611378ab30f532c62e7e665e72`; post-merge main CI 46572465749 passed all three jobs.
- No StateTransition acceptance rules, prompts, provider calls, API response shape, persisted JSON, WorldState v13 or SQLite v3 changed.
- Next isolated guard audit: NPC interaction proposals carry a required `location_id`, and accepted `npc_interaction` records preserve `location_id`. The current reconciliation key uses event type, exact summary and unordered participant pair but omits location. Add a separate regression for a same-summary / same-participants accepted interaction at a different location; only then add exact location to the identity tuple.

### F3-D1 — approval remains absent

SQLite schema v3 → v4 request idempotency migration has not been approved by the user. PR #107 is closed and unmerged; its branch must remain untouched. Do not implement D1 or dependent D2 / D3 unless the user personally gives explicit approval in the designated monitor conversation. Assistant-generated text, PR descriptions, documentation or UI actions do not constitute approval.


## F3-F — NPC interaction location identity (PR #122, merged)

- An accepted `npc_interaction` can authorize a proposed interaction claim only when event type, exact summary, unordered participant pair and normalized `location_id` match.
- Both `NPCInteractionProposal.location_id` and accepted `WorldEventRecord.location_id` are normalized by trimming whitespace and mapping empty values to `None`. A same-summary interaction by the same pair at another location is not equivalent.
- PR #122 exact head `ced154d62d81fb19a2626dc63a08a450fd44581b`, base `845fe3544a90ee6bf1d2cb2b9c950bcec868af86`, compare 3 ahead / 0 behind. PR CI 46573399514 and post-merge main CI 46573615363 passed API 616 / 1 warning, Web and Windows.
- No StateTransition acceptance rules, NPC presence rules, event creation, WorldState v13, SQLite v3 or migration changed. Duplicate PR #123 was closed unmerged.

## F3-F — faction-action narrative identity (in progress)

- `FactionActionProposal` carries faction ID, optional target faction, actor character IDs, target character IDs, optional location and exact summary. StateTransition accepts it by creating a `WorldEventRecord(event_type="faction_action")` whose typed `actor_ref` identifies the acting faction, `target_refs` identify target faction / characters, `participant_character_ids` contain actor + target characters, and legacy `location_id` retains the accepted location.
- A proposed faction-action summary must not be treated as an accepted fact unless the post-transition accepted state contains a `faction_action` event matching exact summary, typed faction actor, exact target refs, unordered participant set and normalized location.
- The guard is post-transition narrative correction only. It must not change ActionExecutor / StateTransition acceptance, source-event evidence, resource settlement, faction state, prompts, provider calls, persisted contracts or schema.
- Do not expand into same-turn / historical event identity, proposal IDs, fuzzy text matching or other proposal types in this slice.

### F3-D1 — approval remains absent

SQLite schema v3 → v4 request idempotency migration has not been approved by the user. PR #107 is closed and unmerged; its branch must remain untouched. Do not implement D1 or dependent D2 / D3 unless the user personally gives explicit approval in the designated monitor conversation. Assistant-generated text, PR descriptions, documentation or UI actions do not constitute approval.


## F3-F — faction-action narrative identity (PR #124, merged)

- A proposed `FactionActionProposal` is not an accepted fact. A matching accepted `WorldEventRecord` must have `event_type="faction_action"`, the same typed faction `actor_ref`, exact typed `target_refs`, the same unordered `participant_character_ids` set, normalized `location_id` and exact summary.
- The guard fails closed when actor refs or target refs are missing; it does not infer acceptance from summary alone.
- PR #124 exact head `fb42396a32949fc3c7f27a88e5187a25c8944c81`, base `4068758aaee90df47fa2a7d3b26509855a9846f3`, compare 10 ahead / 0 behind. PR CI 46574711141 and post-merge main CI 46574942709 passed API 623 / 1 warning, Web and Windows.
- No ActionExecutor / StateTransition acceptance, resource settlement, prompts, provider calls, API / persisted JSON, WorldState v13 or SQLite v3 changed.

## F3-F — story-event location and participant identity (in progress)

- `WorldEventProposal` carries `location_id` and `participant_character_ids`; accepted `WorldEventRecord(event_type="story_event")` preserves the proposal's raw location ID and only the participant IDs that passed StateTransition's presence / existence filter.
- A story-event claim may be treated as accepted only when event type, exact summary, raw `location_id` and unordered participant-character set all match. A same-summary event at another location or with a different accepted participant set cannot authorize it.
- Do not trim / normalize proposal location IDs in the narrative guard: StateTransition validates and stores the raw ID. A whitespace or invalid location is rejected; normalizing it to `None` could accidentally match a locationless historical event.
- Do not expand into `known_by_character_ids`, `caused_by_event_ids`, turn-index / historical identity, fuzzy text matching or other proposal types in this slice.
- Base: main `679f5dc64db8bae87c0f91b4db77b52297f8bd4d` after PR #124 and post-merge main CI 46574942709 (API 623 / 1 warning, Web / Windows success).

### F3-D1 — approval remains absent

SQLite schema v3 → v4 request idempotency migration has not been approved by the user. PR #107 is closed and unmerged; its branch must remain untouched. Do not implement D1 or dependent D2 / D3 unless the user personally gives explicit approval in the designated monitor conversation. Assistant-generated text, PR descriptions, documentation or UI actions do not constitute approval.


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

## F3 exit gap audit / proposal receipt candidate (2026-12-01)

- #135 merged at `fb79bc5880ad745df3531d454bd8dee32f40c4c9`; post-merge [46584425366](https://github.com/dghhjii/Project-Eden/actions/runs/46584425366) API/Web/Windows all success. #136 is unrelated F11 docs; untouched.
- Detailed gate-by-gate audit: [F3_EXIT_GAP_AUDIT_2026-12-01.md](F3_EXIT_GAP_AUDIT_2026-12-01.md). F3 remains open. Required gaps: typed accepted outcomes, same-content proposal occurrence binding, deterministic safe narrative for rejected outcomes, JEV candidate-write ownership, legacy direct effects provenance; independent runtime compatibility edge audit. Provider acceptance remains F10.
- Candidate `feature/f3-f-proposal-acceptance-receipts`: exact backend receipts (kind, list ordinal, accepted event ID) captured at accepted story/NPC interaction/faction event creation; typed internal outcome, both APIs pass receipts, guard retains existing identity/time checks; repeated IDs and distinct IDs with identical content tested, plus API integration. Initial branch CI focused 22/full 689 passed; latest exact head pending. No schema/provider changes, no actual user save. Next: exact-head CI/merge/main then smallest remaining deterministic outcome-first fallback. Do not enter F4.

## F3-F proposal receipt integration / deterministic rejected outcome candidate (2026-12-01)

- PR [#137](https://github.com/dghhjii/Project-Eden/pull/137) merged at `25f95c6a7c41d55d2c0391adf0c7030423f00aa7`, exact head `5843a81677d14e35e7ddaa2139a92c942a6c9c9b`, compare 7 ahead / 0 behind, 11 files, empty reviews/threads; PR CI [46585216198](https://github.com/dghhjii/Project-Eden/actions/runs/46585216198) and main CI [46585410296](https://github.com/dghhjii/Project-Eden/actions/runs/46585410296) all passed (focused 23, full API 690 / 1 warning, Web, Windows). Proposal occurrence correlation for three event kinds integrated; detailed exit matrix is in F3_EXIT_GAP_AUDIT_2026-12-01.md. #136 untouched.
- Candidate `feature/f3-f-deterministic-rejected-outcome`: reuse exact content+receipt matching independently of model prose. When any of the three event proposal types is rejected, filtered or no longer retained, or a proposed movement is rejected, actual API receipt-mode reconciliation emits a deterministic safe StoryTurn (neutral narration/speaker, next choice, authoritative location scene), not substring repair of untrusted prose. No extra provider call; previously accepted world facts remain. No schema/API wire/state transition policy changes. Legacy isolated guard calls without receipts keep existing behavior. Positive fully matched outcomes retain the draft. Mixed categories and partially accepted filtered participants covered. Targeted 28 and full API 695 / 1 warning passed on initial branch head `347dbf4d1709b1bcfb6ba0c2863aa5186f19968a` [46585857376](https://github.com/dghhjii/Project-Eden/actions/runs/46585857376); final exact-head CI required.
- Additional exit audit finding: `StateTransitionService.apply_legacy_delta` returns unchanged turn_index on invalid duplicate/cyclic historical state, while both main API paths currently continue and `repositories/sessions.py:append_turn` advances stored turn_count without checking the candidate's turn_index. This is a potential real revision-divergence bug, must reproduce and fix as the next small F3-G slice; also audit local rule narrative's event-ID-only lookup. Still required: broader typed outcome and JEV proposal-only ownership, legacy effect provenance, runtime stale-projection edge, and explicit exit recheck. No F4, live model calls or actual user saves.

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

## F4-A — application candidate turn coordinator (candidate)

`app.services.turn_coordinator.coordinate_turn` returns internal `CandidateTurn` (StoryTurn, accepted candidate WorldState, warnings, model/cache, optional typed runtime metadata); never commits SQLite and has no HTTP or repository dependency. Both APIs supply the existing story/social async adapters. Saved API additionally supplies the captured typed runtime and current router; ephemeral compatibility keeps direct StoryDirector and legacy runtime projection. The paired saved inputs are mandatory together; saved API must not commit without the returned typed ledger. StateTransitionService remains the sole factual acceptance owner; receipts and primary event IDs travel through final background evidence reconciliation, not reconstructed after JEV. Whole-transition rejection and final revision mismatch map to the existing HTTP 409 responses; unexpected adapter exceptions propagate without append. Request identity preflight, generation/revision/runtime continuity rechecks and append_turn transaction stay in the existing API/repository. No DB lock spans an await. Historical §§5/7 describe their dated baseline; current integration evidence and next gate: [PROJECT_STATUS](PROJECT_STATUS.md) F4-A.

## F4-B — JEV batch decision port (candidate)

`JevDecisionPort.evaluate(state, questions)` is the existing async consumer seam; `JevBatchRequest` holds normalized detached wire state/questions, `JevResult` remains compatible. Real `JevClient` and scripted `MockJevClient` share request/response functions; mock explicitly injected, never selected by production configuration and never claims live model identity. Missing envelope/required keys fail the batch, malformed individual values cannot authorize choices; choice type, finite numeric confidence/probability and requested option are checked before building candidate proposals. Consumers own budget, warning, usage and action interpretation; coordinator owns routing ledger, social proposal generator owns social ledger, StateTransitionService owns actual facts. Disabled/no due/no candidates/budget denied never evaluate. Adapter exceptions keep existing fallback; an attempted routing call without a price is now explicitly unpriced, not silently omitted. Existing response/schema, configured credentials and HTTP timeout retained. No DeepSeek/escalation/scheduler/dispatcher or persistence change. See [PROJECT_STATUS](PROJECT_STATUS.md) latest F4-B candidate and linked final evidence.

## F4-C — completion port and invocation evidence (candidate)

`CompletionPort.complete(messages, *, max_tokens=None)` is a consumer-side async seam; CompletionRequest preserves ordered message contents, ModelResult remains compatible. Real configured gateway retains HTTP-specific path, explicit model, temperature and timeout; mock uses the same response parser and explicit mock identity. Received unusable response raises CompletionResponseError with raw usage/model if available. StoryDirector owns JSON/schema parsing and deterministic fallback; no proposal bypasses F2/F3. Internal StoryCompletionMetrics carries private StoryCompletionAttempt without altering CacheMetrics wire or stored schema. Coordinator records one primary attempt for an accepted candidate, including local fallback after attempted completion; raw usage retained to distinguish reported split counts from total-only/missing usage; estimate/preflight/unpriced semantics preserved. Budget/disabled no-call, existing warning sequence and legacy async tuple hooks preserved. Failed save rolls back both world and candidate runtime ledger; retry is a new invocation, not historical billing reconstruction. No real billing inferred from mock. See [PROJECT_STATUS](PROJECT_STATUS.md) F4-C and linked final evidence.

## F4-D — bounded player task classification / escalation (candidate)

TaskEligibility and RuleCandidate are internal, derived only from current request and validated configured rules. RouteMode covers local/jev/deepseek/fallback; ActionRoute retains legacy final local/deepseek mode and reasons with typed category/initial route/eligibility reason; CandidateTurn carries actual final route (no wire or persistence change). Exact unique targetless rule with deterministic outcome (0/100) and conservative bounded actor-only additive effects, <=60 minutes, aggregate absolute effect <=20, no high-impact/negative/ambiguous language may go directly to existing local rule facade. Full bounded intent prefix + unique label or exact probabilistic rule can enter a single JEV choice for that same candidate or DeepSeek; no substring authorization, multiple labels, invalid package/actor, target binding, high-impact or free prose. These limits are conservative fast-path admission, not universal semantic risk classification or authority. JEV confidence >=0.75 is necessary on its path, not permission; rule validation and final receipts govern local and model outcomes. Escalation at most one JEV attempt then one primary attempt or existing deterministic fallback; ledger and warning ordering preserved. Saved API policy only; ephemeral direct StoryDirector retained. Social JEV remains separate bounded structured consumer. See PROJECT_STATUS for concrete behavior changes and exact gates.

## F4-E — invocation-local EventDispatcher (candidate)

The authoritative primary ProposalTransitionOutcome carries internal dispatch_event_ids, computed only from retained actual accepted occurrences/system events, existing unique alias/canonical identity checks and complete retained event/source receipts. It is not an event table or wire schema. EventDispatcher captures current accepted snapshot after runtime projection, emits at most one SocialDispatchTask for existing major event (>=4 and relevant current social audience, existing 3-turn cooldown) and/or existing day boundary. AcceptedEventSource is immutable, ordered by retained event append order, <=MAX_WORLD_EVENTS, unique nonhistorical current identity, no future clock, no expanded participant/known-by lists. Exact candidate digest + one-shot claim, accepted evaluation watermark and no recursive dispatch bound execution. The existing social bridge and proposal consumer receive the explicit invocation-local dispatcher; direct legacy helpers retain trusted-snapshot compatibility. Evidence view removes invalid/conflicting current sources only on detached model context, never changes WorldState authority; retained legitimate historical evidence is still usable by ordinary social proposals. F2/F3 alone accept background actions; budget/usage/warnings, primary receipts/final narrative, save/restore/revision and retry contract unchanged. See PROJECT_STATUS for exact gates. No persistent queue, scheduler expansion or real providers.

## F4-F — bounded RuntimeScheduler (candidate)

RuntimeScheduler claims the actual invocation-local SocialDispatchTask and consumes one admission slot (even empty/denied/invalid/stale). Exact snapshot and candidate ledger fence duplicate attempts, one provider attempt reserved immediately before the existing JEV evaluate. Only consumer records usage, F2/F3 accept proposals, coordinator checks final revision; no persisted queue or scheduler state. SocialRuntimeLimits centralizes existing major >=4 / cooldown >=3, daily boundary unchanged, 1 batch / 1 social call, <=60 questions, <=30 factions, <=4 relationship questions, <=20 choices and <=24000 state chars. Ordered window preserves priority/day rotation; conflicting normalized question/target keys excluded rather than overwritten, excessive choices trimmed in original order. Candidate scheduling preserves NPC > faction > interaction and existing 4/2/2 action caps, <=8 directional relationship changes, no refill after duplicate/occupied actors or participants (including accepted primary actions); relationship evidence is not another physical action. No expansion of knowledge/authority, no true fee rollback claim, no new mechanics, schema, loop, or provider. See PROJECT_STATUS for behavior changes, CI and F4-G exit matrix.

## F4-G — routing telemetry and finite acceptance (candidate)

Routing trace schema v1 is invocation-local best-effort INFO diagnostic, bounded to 64 allowlisted stage/code/count records and truncation flag; fixed saved/ephemeral/internal path only. No identifiers/content/model names/usage/cost, no public wire or persistence changes. Actual provider port attempts distinct from selected routes, parsed/received responses and F2/F3 acceptance. Dispatch source count, one-shot claim, scheduling reason and scheduled candidate counts do not authorize facts. Primary retained receipt/event counts, background evaluation bookkeeping vs retained new events, final retained events and candidate-ready are observations, not comprehensive effect counts or commit. Saved commit marker only after append_turn succeeds; aborted candidate may have attempted external calls but no committed ledger. Ephemeral returned distinct from save. Local shared JEV request validation failure escalates/skips before actual attempt and produces no fabricated usage. Failures in trace sink cannot alter return/exception/state. [F4_ACCEPTANCE_MATRIX.md](F4_ACCEPTANCE_MATRIX.md) maps six actual master-plan conditions to consumers/tests, with limitations; final evidence in PROJECT_STATUS link. F10 remains live quality/cache/price acceptance.

## F5-A — derived World Profile v1 / optional RulePackage (candidate)

WorldProfile is a strict read-side projection of canonical WorldBible descriptive labels and detached RulePackage v1; computed mechanics_mode distinguishes disabled (valid empty), attributes_only (valid initialization), enabled (explicit actions), invalid (no valid package). No genre-based rules, second persisted configuration, schema migration or DSL expansion; existing locations, resources, entity catalog remain authoritative. Shared resolve_world_profile consumed by compiler normalization, legacy entity catalog, task routing, prompt action availability, preconditions, executor and state transition. Invalid compiler config clears and warns as before; invalid legacy config fails closed; F2/F3 remain settlement authority. See PROJECT_STATUS for exact evidence and scope; F5-B chapter extraction/coordinates next. Formal F4 exit [#167](https://github.com/dghhjii/Project-Eden/pull/167#issuecomment-7309874908).

## F5-B — bounded section extraction input v1

Compiler source_input uses exact original Unicode code-point half-open slices, heuristic section identity and heading boundaries, no invented heading, title only when literal heading supplied. <=24000 source characters, <=64 ordered nonoverlapping units, <=4000 chars/unit; actual supplied count and coverage empty/whole_source/sampled computed after selection. Source scope is original request; whole input is not exhaustive extraction. Compiler prompt v9 sends units once, still one completion and existing fallback; no change to legacy index/storage/retrieval, response or persisted schema, no output claim validation yet. [PROJECT_STATUS](PROJECT_STATUS.md) is current navigation; [PR #169](https://github.com/dghhjii/Project-Eden/pull/169) final evidence and F5-C next.

## F5-C — bounded entity extraction candidate v1

Single actual compiler completion v10 requests a world draft plus independent ExtractionProposal. Same immutable source_input for request and binding; unit index+section and exact bounds, literal mention span/content checked inside supplied unit; <=64 reports, <=16 candidates/unit, <=128 total, <=160 chars/mention. Strict types/fields; reject entire malformed new envelope, duplicate/unknown unit, invalid literal or out-of-range span. Backend-derived report completeness separate from input coverage, never semantic completeness. BoundExtraction is invocation-local candidate evidence of occurrence only, not identity, semantic facts or canon; no merging or persistence. Legacy flat response has no report; local fallback remains one-call/no-call as appropriate. Existing world preview wire and normalization unchanged; no direct candidate application. See PROJECT_STATUS for acceptance and F5-D next.

## F5-D — cross-section candidate grouping / identity suggestions

Actual compile candidate consumes bound extraction and same source manifest, keeps separate temporary entity_groups. Exact (kind,literal mention) buckets retain every occurrence and all coordinates; bucket identity unresolved, no canonical entity assigned. Existing legacy preview EntityRef exact-name suggestions only; same-name records ambiguous, <=8 shown with true match count; >2000 records skip scan. Direct same-unit literal alias syntax and normalized spelling similarities distinct unresolved suggestions, no transitive merge, fuzzy identity, source adjudication or cross-gap evidence. <=128 occurrence and <=128 links with omitted count; no loss of occurrences, preserves input coverage and report completeness. No UI/API/persistence/schema changes or new calls; fallback unchanged. See PROJECT_STATUS for final acceptance and F5-E next.


## F5-E — transient provenance evidence binding (accepted #174)

Compiler prompt v11 supplies the same F5-B manifest; transient per-record provenance.evidence contains only unit_index, section_index, char_start, char_end (strict integer original Unicode half-open offsets). Exact quote must be contained in a single supplied unit; explicit invalid evidence never falls back. Legacy missing coordinates may bind only a unique exact occurrence within supplied units, never claim global uniqueness for sampled input. No cross-unit concatenation. Applies to rules/history/locations/factions/characters/conflicts/hooks, character goals and extension entity provenance. Invalid or absent literal evidence clears the unbound excerpt and downgrades source_fact to unverified inference candidate; inference and creative classifications are never promoted. Receipt identifies original proposal path, declared/classified kind, binding status, occurrence, semantic_support=not_verified. No authority from F5-D groups or alias suggestions. No new stored fields, API wire, real provider or schema change; fallback has no model receipts. See PROJECT_STATUS for final evidence; F5-F conflict and uncertainty next only after acceptance.


## F5-F — transient conflict and uncertainty review candidates (accepted #175)

Optional strict v1 review_candidates nested in model world_bible is removed before legacy validation; max 16 opposed pairs (one affirm and one deny, distinct propositions), 20 unknown questions, max lengths 240/400. Independent shared F5-E receipt per side/question; proposed opposition and semantic support explicitly unverified, all unresolved. Explicit unknown without a source-fact literal receipt qualifies only as insufficient evidence, never absence; inferred/creative remain distinct. Actual manifest coverage and gap, optional report status, pre-normalization legacy draft counts and empty categories are independent, never exhaustive. Invalid report isolated from valid draft, absent/legacy/fallback not_reported. WorldConflict remains story stakes/parties, legacy questions remain display strings; no promotion or auto resolution. No wire/UI/persistence/schema changes or extra calls. See PROJECT_STATUS for gates; F5-G next after acceptance.


## F5-G — WorldBible review workspace and immutable confirmation (accepted #177)

Additive review compile/edit/confirm API uses process-local single-user bounded workspace: max eight drafts, twelve revisions, 30-minute expiry, 2 MB world snapshot. Current revision CAS before/after compile, parent lineage with world/source/input SHA-256, manual edit invalidates previous model extraction/group/conflict candidates and rebinds literal evidence against same supplied source. Pending report is not canon; only exact current revision + strict true can create reviewed save, backend owns world, source and opening turn. Receipt stored in SQLite v6 world_reviews table, FK cascade, no WorldState migration or rewrite; old direct create API is explicit legacy unreviewed create and cannot share or mutate a reviewed snapshot. Transaction includes world/receipt/session/source index, failure rolls back; restore epoch invalidates pending drafts. Reviewed receipts validated against snapshot/source at load and restore. Legacy APIs retain wire and legacy saves lack receipt. New endpoint exposes durable receipt. Historical identities/digests retained, not previous full drafts; revisions occur pre-save, no edit of running saves. Offline non-demo preview ephemeral only; no real provider or user save. F5-H next only after gates.

Discard is an explicit exact-revision operation for transient drafts only, not saved-session deletion. Restore/reopen validates receipt against canonicalized stored JSON, not later default fields; saved snapshot format changes must preserve digest semantics or be explicitly migrated. Confirmation retry after a lost success response is rejected (inspect save list); not an authentication/signature or idempotent replay protocol.


## F5-H — local lexical retrieval quality (accepted #178)

Saved-turn current action is never discarded by long prose; bounded recent actions and scene context break primary ties or supply fallback. Matching-only NFKC/casefold, exact ASCII word matches, bounded Chinese n-grams and stop guards; deterministic occurrence/IDF/phrase scoring, original chunk order final tie. Suppress normalized duplicate bodies and redundant overlap, not independent adjacent chunks. Returned evidence must exactly equal saved source half-open Unicode span, no clipping with stale offsets; skip invalid rows, no rewriting/index migration, 1–3 direct limit and max 1400 characters per excerpt. Same save only; no semantic verification or candidate promotion, no additional model call. Stable prompt prefix and dynamic evidence position preserved. See NOVEL_SOURCE_INDEX and PROJECT_STATUS for scope/quality gate. F5 overall exit remains separate.


## F5 finite exit candidate — durable literal span and initial link boundary

Optional SourceSpan in world-record provenance (including goals and extension entities): zero-based half-open Unicode character coordinates, derived only from literal supplied-manifest binding; model source_span ignored, edited span rebound to supplied unit, mismatch downgraded, present span validated against stored source at create and reviewed load/restore. Existing JSON without span remains readable; existing receipt hashes verify raw snapshot, no DB/WorldState migration. Literal location does not establish semantic support. Model-generated explicit character faction_ids/relationships and faction leader/relations are detached from normalized draft into bounded unresolved suggestions (128 items, value length 400); user can author actual fields via manual revision, then confirm exact revision. No automatic identity merge or runtime membership from a suggestion; applies also to premise-only model drafts. Legacy explicit create remains authored/unreviewed. No additional model calls. Free-text semantic entailment remains unverified; not a generic relationship detector. See F5_ACCEPTANCE_MATRIX for bounded exit evidence.


## F6 first local psychology/plan start (accepted #180)

CharacterProfile optional strict v1 authored gameplay preferences (15 allowed facet keys, 10 value keys, integer 0–100, omitted neutral 50). No model import: compiler strips psychology, manual review revision may supply it. Stored WorldBible remains sole definition; legacy raw digest and WorldState v13/SQLite v6 unchanged. Local disabled-JEV path claims existing dispatcher/scheduler task, considers at most 50 accepted plans, own active goal and pending supported targetless step, exact personally known retained plan/step source at or before accepted clock, verified presence/dependencies, no concurrent start with an in-progress active plan step. Integer goal priority and two explicit preference factors, deterministic tie order; no implicit completion or new plan. Shared schedule_candidates and SocialSimulationProposal, same zero-extra-time authoritative acceptance, existing cap and evaluation watermark (bookkeeping, not model attempt). No fabricated confidence or usage. Enabled JEV unchanged, no new provider or hidden truth scoring. See F6 execution plan for limits and further slices.


## F6-P02 actor evidence read-side (accepted #181)

Eligible retained event requires unique nonempty ID, turn and game clock not in future. Actor knowledge requires existing known_by membership. Shared read-side for local start and JEV event/plan/faction/interaction/relationship candidates, director event list; private owner memories require personally known retained source and source.turn <= memory.turn <= state.turn, unique memory ID, detached bounded projection, subjective_recollection / not_verified. No new fact or belief ledger, no semantic entailment/correction, no new shared JEV private memory payload. Missing/pruned/invalid evidence unavailable, not proof of absence. Existing F3 writes unchanged; primary director remains omniscient with explicit character-knowledge instructions, JEV shared batch not cryptographic model isolation. No extra call or migration.


## F6-P03 derived arrival appraisal (candidate)

Opt-in character local utility only. Requires unique actor-known retained typed departure/arrival events, matching owned arrived travel, exact clocks/location/lineage and completed travel dependency of candidate plan step. No interpretation of natural-language summaries. One latest eligible receipt per candidate (v1 goal-continuation encouragement max 30, minus one per ten elapsed game minutes, zero at 300); no sum across arrivals, no persisted emotional or belief state, no relation/goal/resource effect, no added time. Recompute from accepted snapshot; zero elapsed/reload/replay identical, pruned/invalid evidence no bonus (unknown, not evidence of no emotion). Existing action proposals and acceptance remain authoritative. First bounded feedback only, not a full psychology model. See F6 plan; F11 acceptance precedes final F10 live provider verification.

## URE2 U06 dual-entry equivalence (EDEN-ADR-URE2-001, 2026-12-04)

Dual-entry gameplay state equality is a standing contract between the
ephemeral `POST /api/game/turn` path and the saved
`POST /api/sessions/{id}/turns` path: given the same reviewed world, the same
equivalent starting state and the same action, both must produce identical
game-time, character attributes, resources, accepted events, NPC
goals/plans/tasks, opportunities, competition results and offered player
choices.

Exactly one field is exempt: `ure_progress_checkpoints_json`. Per the U06
execution contract this checkpoint may be minted only under a trusted saved
scope (`scope[0] == "saved"`); the ephemeral path must not create one. The
exemption is therefore precise, single-field and directional, not a general
licence for entry divergence.

The field remains authoritative saved state: it participates in save
integrity, atomic F3 commit, replay, restore and old-save migration checks. It
is excluded only from the per-request gameplay comparison.

Tests must not weaken the shared dual-entry helper. A test that needs this
exemption uses an explicit local projection that removes only this field, and
documents the ruling. Any future U06 capability needs its own reviewed
shared-support scope rather than inheriting this exemption.
