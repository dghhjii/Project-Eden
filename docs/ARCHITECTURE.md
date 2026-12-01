# Project Eden 本地运行与游戏架构

> 更新时间：2026-12-01。  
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

## 2. 系统组件

### 浏览器界面 — apps/web

负责：

- 世界创建、小说导入和档案预览。
- 游戏首页、存档列表、继续和删除。
- 当前剧情、人物对白、行动选项和自由输入。
- 当前地点、时间、事件、人物关系、任务、NPC 计划、组织状态和模型用量摘要。
- 模型设置、JEV 设置、预算设置和存档备份 / 恢复入口。
- ScenePlan 的最小舞台渲染。

前端不负责决定世界事实，不直接持有模型 API Key，也不独立保存权威 WorldState。

### 本机后端 — apps/api

主要职责：

- FastAPI：本机 API 和请求生命周期。
- schemas.py：WorldBible、StoryTurn、WorldState、StateDelta、ScenePlan、存档和设置契约。
- WorldCompiler：把原创设定或原著资料整理为结构化世界草稿。
- StoryDirector：根据世界、当前状态、近期行动和原文证据提出剧情回合与状态变化。
- narrative_consistency.py：在状态提议经过后端接受后，依据 proposed StateDelta 与 accepted WorldState 对受保护的 StoryTurn 声明执行确定性叙事校正；通过 typed AcceptedNarrativeContext 和 reconcile_story_turn 统一编排，不负责接受或持久化世界事实。
- state_transition.py：`StateTransitionService.apply_legacy_delta` 持有当前确定性状态转移实现；`state_engine.apply_state_delta` 保留旧签名并单次委派。
- action_executor.py：RulePackage、组织行动、NPC 计划步骤和 NPC 互动的 typed handler 只返回 detached candidate，不直接持久化或创建 Accepted Event。
- rule_engine.py：受限通用行动规则解释器。
- jev_client.py / jev_simulation.py：可选 JEV 结构化决策和相关 NPC / 组织社会模拟。
- decision_router.py：对符合条件的简单玩家行动进行结构化路由。
- budget_manager.py / usage tracking：模型用量、估算费用和单存档预算。
- repositories：SQLite 存档、回合和原著资料读写。

### 本机数据层

- 默认 SQLite：仓库根目录 .eden/data/eden.db。
- 当前数据库 schema：v5（`database.py:CURRENT_SCHEMA_VERSION`）；v4 引入请求身份，v5 引入独立 `runtime_metadata_json`。
- 当前 WorldState JSON schema：v13。
- SQLite 保存 worlds、game_sessions、session_turns，以及小说原文与索引相关表。`runtime_metadata_json` 非 NULL 时为运行时用量和预算的持久化权威；WorldState 中对应旧字段仅作兼容投影，SQL NULL 才允许首读导入。
- WorldBible 和动态 WorldState 以 JSON 快照保存在现有记录中；不要求把每个 NPC / 事件拆成独立关系表。
- .eden、.venv、node_modules 和 .env 已加入 .gitignore。
- 原著文本和索引保存在本机 SQLite；用户启用外部模型时，构筑抽样和检索片段会随提示词发送给对应模型服务商。

## 3. 游戏回合与状态流程

当前目标流程：

1. 浏览器提交玩家选择或自由输入。
2. 后端读取存档、WorldBible、WorldState 和近期行动。
3. 对符合条件的简单行动，尝试走本地规则 / JEV 快速路径；复杂或不适用行动进入剧情导演路径。
4. StoryDirector 返回结构化 StoryTurn 和 StateDelta 提议。
5. `StateTransitionService.apply_legacy_delta` 在 detached WorldState 上验证并接受兼容 StateDelta；typed ActionExecutor handler 产生的候选状态由 facade 校验后接受，事件、因果、知情和记忆由后端处理。
6. 合格的 JEV 社会模拟根据触发条件评估相关次要 NPC / 组织；其行动提议仍由后端验证。
7. 接受的状态变化更新当前 WorldState。
8. JEV 社会模拟（如启用）完成后，`narrative_consistency.reconcile_story_turn` 根据本次接纳回执、来源与最终 WorldState 核验受保护声明；当前覆盖还包括规则行动、组织行动、玩家关系、库存、标记和记忆/目标/任务等路径（后者见 #155）。具体范围以代码和最新验收表为准，不宣称自由文本语义已完全验证。
9. ScenePlan 规范化；持久化回合将 StoryTurn、行动历史和 WorldState 在 SQLite 同一事务中提交。
10. 前端显示与已接受状态一致的剧情和状态摘要。

实现要求：模型叙事不能把被后端拒绝的状态提议描述为已经发生。主体框架开发优先保证本地规则、状态验证、事务和回退路径；真实服务商调用验收延期。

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

ScenePlan、SceneStage 和 PixiJS 背景骨架已经存在，当前用于承载场景位置、人物槽位、情绪氛围和转场信息。主体框架阶段只保留可读、稳定的基础舞台；正式背景、立绘、表情差分、CG 和高级镜头编排属于最后阶段 F11。

## 11. 安全与非目标

- 前后端默认只绑定 127.0.0.1，不监听 0.0.0.0。
- 模型 API Key 仅由本机后端读取。
- 外部模型只接收请求提示词中实际包含的内容；原著检索片段可能发送给用户配置的模型服务商。
- 单用户本机模式不需要登录、租户隔离、云数据库或云端鉴权。
- 不开发宏观国家模拟、全人口持续模拟或任意 AI 代码执行。
