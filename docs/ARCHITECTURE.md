# Project Eden 本地运行与游戏架构

> 本页按代码职责导航。运行路径核对基线为 [main `30a4e39`](https://github.com/dghhjii/Project-Eden/tree/30a4e39bfc95b517195a6c68b926efed66302d9a)。
> 本文描述当前仓库中的实际技术架构。产品 / 架构原则以 [PROJECT_MASTER_PLAN.md](PROJECT_MASTER_PLAN.md) 为准，F0 模块依赖和状态所有权契约见 [FOUNDATION_CONTRACTS.md](FOUNDATION_CONTRACTS.md)，当前进度以 [PROJECT_STATUS.md](PROJECT_STATUS.md) 为准，开发顺序见 [ROADMAP.md](ROADMAP.md)。

## 1. 架构决策

Project Eden 是单用户、本机优先的 Windows 应用。玩家通过浏览器访问本机前端；业务逻辑、模型凭证、世界状态和存档由本机 API 管理。Eden 不需要云服务器或公开部署。

必须区分：应用在本机运行；如果用户启用外部模型，只有模型请求会通过互联网发送到用户配置的服务商。

- 操作系统：Windows 10 / 11。
- 前端：React + TypeScript + Vite，PixiJS 8 提供 2D 舞台基础。
- 后端：FastAPI + Pydantic。
- 数据：SQLite 与本机文件。
- 数据库默认路径：.eden/data/eden.db。
- 浏览器地址：http://127.0.0.1:5173/。
- API 地址：http://127.0.0.1:8000/。
- 界面语言：简体中文。

## 2. 运行架构与代码地图

Eden 采用单机模块化单体。前端向本机 API 提交请求。构筑服务负责创建世界；游戏开始后，回合协调器组织提议、规则结算和叙事校正；存档仓库负责把最终结果作为一个事务提交。下表按一次修改需要承担的责任列出入口。

| 要修改的行为 | 代码入口与边界 | 对应验证 |
| --- | --- | --- |
| 从小说或设定创建世界并审核 | [WorldCompiler](../apps/api/app/services/world_compiler.py) 构造世界资料；[审核服务](../apps/api/app/services/world_review.py) 管理草稿与确认；[原文索引](../apps/api/app/services/source_indexer.py) 提供可回查的原文片段。 | [审核生命周期](../apps/api/tests/test_world_review_lifecycle.py)、[来源证据](../apps/api/tests/test_compiler_source_evidence.py) |
| 扩展实体、关系、资源或行动的表达 | [领域类型](../apps/api/app/domain)、[API 与快照契约](../apps/api/app/schemas.py)、[旧格式适配](../apps/api/app/compat)共同定义输入和兼容边界。 | [领域资源](../apps/api/tests/test_domain_resources.py)、[旧资源适配](../apps/api/tests/test_legacy_resources.py) |
| 判断行动能否执行、效果能否成为事实 | [ActionExecutor](../apps/api/app/services/action_executor.py)执行类型化处理器并返回候选；[StateTransitionService](../apps/api/app/services/state_transition.py)验证提议并给出接受结果与回执。 | [执行边界](../apps/api/tests/test_action_executor.py)、[状态转移](../apps/api/tests/test_state_engine.py) |
| 改变一个回合如何路由、计费和推进 | [API](../apps/api/app/main.py)组织请求；[TurnCoordinator](../apps/api/app/services/turn_coordinator.py)调用本地规则或剧情导演，并协调社会模拟、叙事校正与场景规范化。[DecisionRouter](../apps/api/app/services/decision_router.py)处理符合条件的存档行动。 | [回合协调](../apps/api/tests/test_turn_coordinator.py)、[运行元数据](../apps/api/tests/test_runtime_metadata_persistence.py) |
| 调整人物行为或导演可用的剧情证据 | [人物证据](../apps/api/app/services/actor_evidence.py)限制角色能使用的信息；[本地 NPC 规划](../apps/api/app/services/local_npc_planner.py)产生候选行动；[StoryGraph](../apps/api/app/services/story_graph.py)、[StoryThreads](../apps/api/app/services/story_threads.py)和[提示词构建](../apps/api/app/services/prompt_builder.py)供导演使用有界证据。导演看到的关系不能自动成为角色知识。已配置的 StoryHook/Conflict 关联通过 StoryGraph 的 configured_anchor_goal 边连接已存在的目标、任务与保留证据；配置不是因果或已发生事件。[StoryResults](../apps/api/app/services/story_results.py) 从 F3 权威快照派生结局，不拥有第二状态。 | [人物证据](../apps/api/tests/test_actor_evidence.py)、[本地规划](../apps/api/tests/test_local_npc_planner.py)、[线程消费](../apps/api/tests/test_story_threads.py) |
| 改变提交、重载或旧存档兼容 | [会话仓库](../apps/api/app/repositories/sessions.py)负责事务提交；[数据库](../apps/api/app/database.py)负责版本迁移和备份恢复。已提交回合取自 `session_turns`，`history_json` 是有界提示词缓存。 | [请求身份](../apps/api/tests/test_session_request_identity.py)、[回合原子性](../apps/api/tests/test_session_turn_atomicity.py)、[迁移](../apps/api/tests/test_database_migrations.py) |
| 改变玩家看到的场景和操作 | [React 应用](../apps/web/src/App.tsx)处理交互；[SceneStage](../apps/web/src/components/SceneStage.tsx)呈现场景；[可见事件投影](../apps/web/src/lib/playerVisibleEvents.ts)按玩家视角取数。世界事实由 API 返回。 | [Web 测试](../apps/web/tests)、[CI 的 Web 与 Windows 检查](../.github/workflows/ci.yml) |

**两种版本号各有职责。** [数据库版本](../apps/api/app/database.py)控制 SQLite 表结构，v6 增加 `world_reviews`；[WorldState](../apps/api/app/schemas.py) 的 `schema_version` 控制单个存档里的 JSON 快照。本批次 #253 将 WorldState JSON 从 v13 升为 v14，SQLite 仍为 v6。旧快照不回填剧情线程历史；持久线程身份和谱系由 F3 校验后保存在 `story_threads`（最多 128 条），Primary Director 单独读取，Actor 知情证据与近期八事件窗口不变。批次验收以当前状态快照和 PR 证据为准。用量与预算的持久化权威在 `runtime_metadata_json`，兼容读取由[会话仓库](../apps/api/app/repositories/sessions.py)处理。

## 3. 游戏回合与状态流程

1. **接收请求。** 临时回合 `POST /api/game/turn` 使用请求中的世界和状态。存档回合 `POST /api/sessions/{session_id}/turns` 读取已提交快照，检查请求身份，并按需检索原文。
2. **产生提议。** 两个入口都调用 `coordinate_turn`。匹配的本地规则或剧情导演产生回合与状态变化提议；存档入口还提供行动路由和独立预算账本。
3. **接受效果。** `StateTransitionService.apply_with_outcome` 校验主提议，返回接受状态和回执。协调器据此继续有界社会模拟及适用的导演干预。后续叙事以实际接受的事件、效果和知情范围为依据。
4. **生成可呈现的回合。** [叙事校正](../apps/api/app/services/narrative_consistency.py)处理受保护的剧情声明，协调器规范化场景、筛选机会选项并返回 `CandidateTurn`。此时仍未提交存档。
5. **区分返回与提交。** 临时入口直接返回结果。存档入口调用 `append_turn`，在同一 SQLite 事务内提交世界状态、当前剧情、回合历史及运行元数据。已提交的重复请求或写入冲突按 API 契约返回 409，由客户端重新读取存档。

## 4. 状态所有权和规则边界

- WorldBible：相对稳定的世界设定、人物定义、题材、规则和来源。
- WorldState：单个存档当前的动态事实。
- StateDelta：模型或决策层提出的候选变化，不是权威事实。
- StateTransitionService：当前确定性状态接受边界；`state_engine.apply_state_delta` 是兼容 facade。ActionExecutor 只负责产生 detached candidate，不是持久化入口。
- SQLite：持久化权威状态和回合记录。
- React：只展示 API 返回的数据，不推断未返回的世界事实。

### 通用规则引擎的当前集成状态

- WorldBible.mechanics 保存规则配置。
- WorldState.entity_attributes 保存实体通用属性。
- StateEngine 验证规则包并将现有世界状态映射到临时 MechanicsState。
- 玩家 rule_actions 已接入现有 WorldState 更新流程。
- 规则结果由状态引擎映射回 WorldState，并随当前游戏回合持久化。
- NPC 自主行动、NPC 互动和组织行动目前仍有专门的提议与验证逻辑，尚未全部统一到通用 RulePackage 执行器。
- 不允许建立第二套持久化 MechanicsState。

URE 的可选数学求解器通过同一 RulePackage → F2 → F3 路径消费；[正式有限验收](https://github.com/dghhjii/Project-Eden/pull/264#issuecomment-7359226118) 覆盖 Check/Progress/Production、虚构竞赛与有界组合。NPL [正式有限退出](https://github.com/dghhjii/Project-Eden/pull/265#issuecomment-7360320165) 沿用 [外部效果](../apps/api/app/services/external_resource_grant.py)、[导演候选](../apps/api/app/services/director_opportunities.py)、[组合结算](../apps/api/app/services/external_pair.py) 与 F2/F3，按 [NPL 专项方案](NARRATIVE_PRIMITIVE_LIBRARY_PLAN.md) 验收。没有第二套状态引擎或新存档结构。

F8-INTENT-01A 候选：[structured_actions.py](../apps/api/app/services/structured_actions.py) 从现有 RulePackage、实际玩家和 snapshot 派生有界选项；main.py 双 API 查询/提交重算，已校验 route 经原 TurnCoordinator → F2/F3 结算，sessions.py 绑定请求语义和既有提交事务。模型 choice 仅为展示，不能代替后端选项。范围、后续 UI/自由文本路由/全流程验收见 [F8 专项方案](F8_PLAYER_INTEGRATION_PLAN.md)。

详见 [GENRE_NEUTRAL_ENGINE.md](GENRE_NEUTRAL_ENGINE.md)。

## 5. F3-C 当前知识边界（PR #80 第一切片）

普通故事事件在提供地点时，只接受后端在该事件时间验证为同地点在场的人物参与者；知情范围由这些参与者和后端解析出的同地点目击者生成。模型提交的知情名单不能授予远处人物知识，NPC 记忆必须引用该事件并属于其知情范围。无地点事件不推断额外目击者。本节是 #80 的历史规则摘要，不能据此判定后续能力缺失。请求幂等、事件图校验与接受后副作用的当前边界以 PROJECT_STATUS、F3 exit audit 和对应代码/测试为准。

## 5A. F3-F 叙事一致性校正（PR #113 / #119）

- StateDelta 是候选提议，不能作为已发生事实；后端接受后的 WorldState 是叙事校验依据。
- `narrative_consistency.py` 统一地点变更、story_event 摘要 / 事件类型和 NPC interaction 摘要 / 参与者匹配保护。
- 该服务只校正 StoryTurn，不改变 StateTransition 规则、事件接受顺序或数据库格式；两种回合入口共享同一函数。
- 本节记录 #113 / #119 起点，后续覆盖已扩展（见上文回合流程及最新状态）。仍属于后置校正策略，不代表完整 outcome-first NarrativeDraft 或任意自然语言语义验证已经实现。

## 6. NPC 与组织模拟边界

人物分为 core、supporting、background 三个模拟层级：

- core：重要剧情人物，处理复杂动机、关系和关键情境。
- supporting：与当前事件和故事相关的次要人物，可由 JEV 低频批量判断。
- background：由日程、在场和本地规则处理，不单独调用聊天模型。

NPC / 组织模拟由玩家回合、世界时间边界或重要事件触发，不运行持续后台世界循环。NPC 必须遵守人物知识、日程、在场和证据约束。

JEV 的代码路径已实现批量结构化判断、玩家简单行动路由、部分证据约束 NPC / 组织行动和关系演变。JEV 默认关闭；真实服务商调用和成本尚未验收，按路线图推迟。

## 7. 本机 API

主要接口：

- GET /api/health：健康检查。
- POST /api/worlds/compile：构筑世界草稿。
- POST /api/game/turn：无存档模式的剧情回合。
- POST /api/sessions：创建本地游戏存档。
- GET /api/sessions：列出最近存档。
- GET /api/sessions/{session_id}：读取存档。
- POST /api/sessions/{session_id}/turns：生成并持久化一个剧情回合。
- DELETE /api/sessions/{session_id}：删除存档。
- GET /api/system/backup 与 POST /api/system/restore：本机数据库备份 / 恢复。
- /api/settings/*：模型、JEV 和预算设置；真实模型测试不属于当前优先阶段。

## 8. Windows 本地启动

在仓库根目录双击：

- start-eden.bat：检查运行环境、安装依赖、启动本机 API 和前端。
- stop-eden.bat：只停止经过身份核验的 Eden 进程。

详细说明见 [LOCAL_WINDOWS.md](LOCAL_WINDOWS.md)。

## 9. 模型和凭证

- 本机后端读取根目录 .env。
- 主模型设置使用 LLM_BASE_URL、LLM_API_KEY、LLM_MODEL 和 LLM_CHAT_COMPLETIONS_PATH。
- JEV 使用独立配置，默认关闭。
- API Key 不得进入 React 构建产物、localStorage、SQLite、Git 或聊天消息。
- 未配置模型时，Eden 使用本地确定性回退，保证游戏流程可测试。
- 模型服务商真实协议、套餐、缓存、Token 用量和账单验收属于 ROADMAP 的 F10，主体框架完成前不作为阻塞。

## 10. 视觉系统边界

ScenePlan、SceneStage 和 PixiJS 背景骨架已经存在，当前用于承载场景位置、人物槽位、情绪氛围和转场信息。主体框架阶段只保留可读、稳定的基础舞台；正式背景、立绘、表情差分、CG 和高级镜头编排属于 F11；其验收在 F10 真实模型验收之前。

## 11. 安全与非目标

- 前后端默认只绑定 127.0.0.1，不监听 0.0.0.0。
- 模型 API Key 仅由本机后端读取。
- 外部模型只接收请求提示词中实际包含的内容；原著检索片段可能发送给用户配置的模型服务商。
- 单用户本机模式不需要登录、租户隔离、云数据库或云端鉴权。
- 不开发宏观国家模拟、全人口持续模拟或任意 AI 代码执行。
