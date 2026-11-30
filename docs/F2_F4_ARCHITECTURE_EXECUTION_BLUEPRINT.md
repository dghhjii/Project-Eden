# Project Eden — F2 至 F4 架构与可执行开发蓝图

> **文档状态：** PROPOSED EXECUTION BLUEPRINT（待用户审阅；不是代码完成声明）  
> **编制日期：** 2026-11-30  
> **覆盖范围：** 当前 F2.3 起，直至 F4 验收完成  
> **执行目标：** 让 GPT-6.2 低思考强度能够按任务包逐项实现，不要求执行模型重新设计整个系统。

---

## 0. 本文的权威范围与使用方法

### 0.1 文档层级

本文件是 F2、F3、F4 的详细执行蓝图，必须服从：

1. `AGENTS.md`：工程纪律、产品不变量、GitHub 工作流和 CI 门槛。
2. `docs/PROJECT_MASTER_PLAN.md`：产品范围、已确认架构决策和 F0–F11 顺序。
3. `docs/PROJECT_STATUS.md`：当前真实开发位置。
4. `docs/ROADMAP.md`：阶段执行摘要。
5. `docs/FOUNDATION_CONTRACTS.md`：模块依赖、状态所有权和持久化契约。

代码、测试、Git 历史和 CI 是判断“已经实现”的唯一证据。本文中的目标架构不代表相应代码已经存在。

### 0.2 低思考强度执行规则

本计划刻意拆成小任务包。执行模型必须：

- **一次只执行一个 Task ID**，不得自行连续完成后续任务。
- 先阅读本文件对应任务，再阅读相关源代码和测试；不允许只凭文档重写模块。
- 只修改任务列出的文件；若确实需要扩大文件范围，先说明原因并停止等待用户确认。
- 不得重新设计本文件已给出的接口、状态所有权或依赖方向。
- 不得把 `PROPOSED` 内容自动改写为 `CONFIRMED`；本计划须经用户确认后才成为执行依据。
- 优先复用当前代码和现有测试，不得推倒重写。
- 一个任务一个小分支 / PR；PR 可以 Draft；不得自行合并重要 PR。
- 每个任务结束后更新 `docs/PROJECT_STATUS.md`，写入实际改动、commit、CI 和下一项唯一任务。
- 如果实际代码与本文件的前置假设冲突，先报告差异；不得为了让任务“通过”而扩大架构或更改存档语义。

**任务包必须提供：** 目标、前置依赖、允许修改的文件、明确不做、实现步骤、测试命令、验收清单、停止条件。下文已为每个任务定义这些信息。

### 0.3 任务完成的定义

一个 Task ID 只有同时满足以下条件才算完成：

1. 代码与测试已提交到对应分支。
2. 本任务专属测试通过。
3. API 全量 pytest 通过。
4. Web typecheck / production build 通过。
5. Windows launcher / SQLite persistence CI 通过。
6. PR 描述准确记录范围、依赖和测试证据。
7. `PROJECT_STATUS.md` 已更新。
8. 没有未解释的行为回归或未经批准的架构变化。

CI 尚未结束时只能标记为“等待验证”，不得宣称完成。

---

## 1. 当前代码基线与未完成工作

### 1.1 已核实的 GitHub 状态（2026-11-30）

| 项目 | 当前事实 |
|---|---|
| `main` | `c665d37b2537aef61df8a55de3d82b407d7ff4ab` |
| F2.1 分支 | `feature/f2-1-action-contracts` |
| PR #46 | Draft / Open，base 为 `main`，head `454a100cb279b35b5dbcf58a6102bbf434af692d` |
| F2.2 分支 | `feature/f2-2-legacy-action-adapters` |
| PR #47 | Draft / Open，base 为 F2.1 分支，head `318156f06e476de28cc4a433f5b48c315ad00161` |
| PR #47 CI | run `46383921602`：API 241 passed / 1 warning；Web 和 Windows jobs 通过 |
| F2.3 临时分支 | `feature/f2-3-action-precondition-validator`，head `90317ffad34461c3770afa80e1b3922f73ccbc56` |

PR #46、#47 均未合并。PR #47 依赖 PR #46；合并顺序不得颠倒。

### 1.2 F2.3 临时草案的处理

临时分支 `feature/f2-3-action-precondition-validator` 相对 F2.2 分支只增加：

- `apps/api/app/services/action_preconditions.py`，约 1,091 行。

该文件目前没有对应的 `test_action_preconditions.py`。CI run `46387332450` 虽然显示三个 job 成功，但 API 日志仍是 **241 passed / 1 warning**，且没有运行新的 precondition tests。

因此：

- 该分支和文件属于**未审查草案**，不是 F2.3 已完成成果。
- 不得直接把这 1,091 行文件整体复制进正式实现。
- 后续 F2.3 必须按本文任务包重新拆分、先写测试、再实现。
- 不删除、不覆盖、不合并该临时分支；后续可逐项对照复用其中经过验证的代码片段。

### 1.3 当前真实基础

- F0 已完成；六项基础架构决策已由用户确认。
- F1.1 / F1.2 / F1.3 已进入 main；当前 WorldState JSON schema 为 **v12**，SQLite schema 为 **v3**。
- F1.3 的 Relationship / Resource 是只读兼容投影；旧人物、势力、物品字段仍是唯一事实来源，尚未迁移为新的可写持久化集合。
- F2.1 已建立 `ActionRequest`、`ActionProposal` 和类型化 payload，但 PR #46 未合并。
- F2.2 已建立四类 legacy proposal 适配器，但 PR #47 未合并。
- 现有 `StateEngine`、`StateDelta`、`RulePackage v1`、NPC 计划 / 互动、组织行动、JEV 路径和 SQLite 存档必须保留并渐进迁移。
- 现有 `apply_state_delta()` 是兼容入口；现阶段不能删除。
- `main.py` 同时包含无存档回合和持久化存档回合两条编排路径，尚无统一 TurnCoordinator。
- 当前 `append_turn()` 已在 SQLite 单事务中更新 StoryTurn、history、turn_count、WorldState 快照和 session_turns，并使用 expected turn_count 防止覆盖；尚无 request_id 幂等键。
- 当前事件记录位于 WorldState 快照内，没有独立 Event 表；这是已确认决策，不得擅自新增 Event 表。

### 1.4 当前主要源文件

| 文件 | 当前职责 | 后续处理原则 |
|---|---|---|
| `apps/api/app/domain/actions.py` | ActionRequest / ActionProposal / typed payload | 继续作为统一行动协议；不允许任意 JSON payload |
| `apps/api/app/domain/entities.py` | EntityRef、实体定义、状态和目录 | 作为通用身份与引用基础 |
| `apps/api/app/compat/legacy_entities.py` | 旧人物 / 势力 / 地点和扩展实体投影 | 保留为 anti-corruption adapter |
| `apps/api/app/compat/legacy_actions.py` | 四类旧行动提议适配器 | 保留并逐步接入统一生命周期 |
| `apps/api/app/services/rule_engine.py` | RulePackage v1 纯规则解释器 | 不复制、不立即扩展成任意脚本引擎 |
| `apps/api/app/services/state_engine.py` | 当前状态迁移、验证和应用，约 2,102 行 | 按处理器逐步提取，保留 facade |
| `apps/api/app/services/jev_simulation.py` | JEV 批量 NPC / 组织候选决策及旧 StateDelta 调用 | 改为只产生提议，由统一运行时提交 |
| `apps/api/app/services/decision_router.py` | 当前简单玩家行动路由 | 逐步改为可注入 provider 的结构化路由 |
| `apps/api/app/services/story_director.py` | StoryTurn + StateDelta 提议和本地回退 | 最终叙事必须基于已接受结果 |
| `apps/api/app/repositories/sessions.py` | SQLite 存档、回合读取和提交 | 保持 repository 不解释游戏语义 |
| `apps/api/app/database.py` | SQLite schema / connection / backup / restore | 所有迁移必须可回滚并覆盖备份恢复 |
| `apps/api/app/main.py` | FastAPI endpoints，当前重复编排 | F4 后只负责 DTO、调用 Use Case 和返回结果 |

---

## 2. 不得改变的架构决策（CONFIRMED）

以下六项来自 `PROJECT_MASTER_PLAN.md §0.5`，不是本文件新提出的建议。

1. **单机模块化单体。** 不拆微服务；按职责拆模块，通过接口和数据契约隔离。
2. **事件保留在 WorldState 快照。** 暂不建立独立 Event 数据库表。
3. **回合历史只有一个权威来源。** `session_turns` 是已提交回合记录；`history_json` 是派生的有界上下文缓存。
4. **模型 usage / budget 逐步迁出 WorldState。** 目标是 `SessionRuntimeMetadata / UsageLedger`，迁移必须兼容旧存档。
5. **两层原子性。** 单个行动要么全部接受、要么全部拒绝；一个回合的已接受状态和回合记录在一个 SQLite 写事务中整体提交。
6. **渐进拆分 StateEngine。** 提取独立处理器，保留 `apply_state_delta()` 兼容 Facade；不推倒重写。

其他实现细节在本文件中标记为 **PROPOSED DEFAULT**。用户未确认前，不能将其描述为已经批准的永久架构决策。

---

## 3. F2–F4 目标架构

### 3.1 分层职责

| 层 | 主要模块 | 唯一职责 | 禁止事项 |
|---|---|---|---|
| Domain | `app/domain/*` | EntityRef、Action、Event、Resource、Relationship、typed result 等纯契约 | 不导入 FastAPI、SQLite、Provider SDK |
| Compatibility | `app/compat/*` | 把旧 WorldState / StateDelta / legacy proposals 投影到新契约 | 不成为第二事实来源；不写数据库 |
| Rule / Action | `action_preconditions.py`、`action_executor.py`、`rule_engine.py` | 校验行动并计算候选结算 | 不调用网络；不直接持久化 |
| State Transition | `state_transition.py` | 唯一可信的游戏事实变更入口；产生 Accepted Events | 不调用模型；不负责 SQLite |
| Repository / Unit of Work | `repositories/*`、`database.py` | 读取 / 保存权威快照和回合记录；事务、迁移、恢复 | 不决定规则、剧情或模型路由 |
| Provider Ports / Adapters | `ports/*`、现有 client adapters | 接收结构化请求并返回结构化结果与 usage | 不写 WorldState；不自行接受行动 |
| Application Runtime | `turn_coordinator.py`、`event_dispatcher.py`、`runtime_scheduler.py` | 编排一个回合、分发已接受事件、触发有限任务 | 不复制规则校验；不运行全世界循环 |
| API | `main.py` | 验证 DTO、调用 Application、映射 HTTP 错误 | 不直接串联 JEV / StoryDirector / StateEngine |
| Presentation | React / PixiJS | 展示服务端结果和玩家输入 | 不拥有权威 WorldState |

### 3.2 依赖方向

```mermaid
flowchart TD
  UI[React + PixiJS] --> API[FastAPI endpoints]
  API --> APP[TurnCoordinator / Application]
  APP --> DOMAIN[Domain contracts]
  APP --> PRE[Action precondition validator]
  APP --> EXEC[Action executor]
  EXEC --> RULE[RulePackage v1]
  EXEC --> TRANS[StateTransitionService]
  APP --> DISPATCH[EventDispatcher]
  APP --> SCHED[RuntimeScheduler]
  APP --> ROUTER[DecisionRouter]
  ROUTER --> PORTS[Provider ports]
  PORTS --> MOCK[Mock providers in tests]
  PORTS --> ADAPTERS[JEV / DeepSeek adapters]
  TRANS --> DOMAIN
  TRANS --> REPO[SessionRepository / Unit of Work]
  REPO --> DB[SQLite]
```

约束：

- Domain / Rule 不依赖外部服务。
- Provider Adapter 只返回结果，不持有 repository。
- 只有 StateTransitionService 能把候选效果变成新的 WorldState。
- 只有 Repository / Unit of Work 能持久化 WorldState。
- TurnCoordinator 组织调用顺序，不重新实现验证和结算逻辑。
- EventDispatcher 只能消费 StateTransition 已接受的事件，不能消费原始模型提议。
- F4 保持模块化单体，不拆进程、不拆微服务。

### 3.3 一次持久化回合的目标顺序

1. API 接收玩家输入和 request_id。
2. TurnCoordinator 读取存档快照、WorldBible、turn_count 和 runtime metadata。
3. 对 request_id 做重复请求预检查；校验 expected turn。
4. 根据可信存档状态构造 ActionRequest；不允许客户端或模型自行指定可信 actor / evidence / expected turn。
5. 本地确定性规则先筛选；必要时 DecisionRouter 请求 JEV 或 DeepSeek 的结构化提议。
6. Legacy proposal 先经过 F2.2 adapter；所有提议进入 F2.3 共享校验。
7. F2.4 ActionExecutor 根据 payload 类型调用对应 handler，得到候选结算。
8. F3 StateTransitionService 在内存副本上验证并应用候选效果，生成 Accepted Events、因果链和知识 / 记忆副作用。
9. EventDispatcher 只读取本轮已接受事件；RuntimeScheduler 选择少量故事相关 NPC / 组织候选任务。
10. 新产生的 NPC / 组织提议仍回到 F2.3 / F2.4 / F3，不允许旁路提交。
11. 叙事输出基于已接受的 ActionResolution 和候选 WorldState；被拒绝的行动不能被叙述为成功事实。
12. SessionRepository 在一个 SQLite 写事务中提交 WorldState、StoryTurn、turn_count、session_turns、history cache 和 runtime metadata。
13. API 返回已提交结果；若数据库提交失败，丢弃整个候选快照。

无存档 `/api/game/turn` 使用相同 Application / Transition 业务路径，但不调用持久化 Repository；它只是 ephemeral mode，不得维护第二套规则实现。

---

## 4. F2.3 — 共享行动前置校验

### 4.1 目标

建立一个纯、可测试、只读的共享验证入口：

`validate_action_preconditions(context, request, proposal) -> ActionPreconditionResult`

它验证所有行动共有的前置条件，并把 NPC / 组织 / RulePackage 的专有校验委派给专用 validator。它不执行行动、不计算成本、不产生 Accepted Event、不修改 WorldState。

### 4.2 输入与输出契约（PROPOSED DEFAULT）

**输入：**

- `WorldDefinition`：WorldBible 和 RulePackage 配置。
- `WorldState`：当前权威快照，只读。
- `ActionRequest`：由可信应用层构造。
- `ActionProposal`：非可信候选行动。
- 可选的可信 `ActionValidationPolicy`：仅由后端应用层提供，不能由模型或浏览器提供。

建议拆成两个小函数：

- `build_action_validation_context(world, state) -> ActionValidationContext`
- `validate_action_preconditions(context, request, proposal) -> ActionPreconditionResult`

**输出：**

- `ActionPreconditionResult`：包含 action_id、proposal_id、issues。
- 每个 issue 至少包含稳定 `code`、`field`、可选 `subject_ref` 和简短说明。
- `is_valid / ready` 只由 issues 是否为空派生，不允许模型指定。
- issues 的顺序必须确定，重复 issue 必须去重，方便测试和日志比对。

### 4.3 固定验证顺序

按以下顺序执行；前一层无法建立可信上下文时，停止后续依赖该上下文的校验：

1. **快照和回合：** WorldState 已经迁移到当前 schema；request.expected_turn_index 必须等于 state.turn_index。
2. **请求关联：** `proposal.validate_for_request(request)` 必须通过；action_id 一致；proposal 不得增加未请求的 actor / target / participant / location。
3. **引用存在：** target、participant、location 和所有 evidence_event_ids 必须能在当前 WorldBible / EntityCatalog / WorldState 中解析；普通 actor 也必须解析。唯一例外是第 4 步定义的可信 system synthetic actor。
4. **来源与角色：**
   - `requested_by=player`：actor 必须是当前唯一玩家角色。当前代码以 `WorldDefinition.protagonist_name` 匹配 `WorldBible.characters[].name`；F2.3 必须要求恰好一个匹配。0 个匹配返回 `player_actor_unresolved`，多个匹配返回 `player_actor_ambiguous`，不得静默选取第一条。
   - `requested_by=npc`：actor 必须是非玩家 character。
   - `requested_by=group`：actor 必须是 faction / organization；代表成员另行验证。
   - `requested_by=system`：仅可信内部 Application 可构造保留的 synthetic ref（例如 `EntityRef(kind="system", id="runtime")`）；该 ref 不要求出现在 WorldBible / EntityCatalog 中。模型和浏览器绝不能声明或提升为 system 来源。
5. **权限：** 先验证来源与角色绑定，再运行已有领域授权规则。不得把 `requested_by` 本身当作全部权限证明。
6. **地点与在场：** 按行动语义决定是否要求在场，不得对所有行动无差别强制同地点。
7. **知识与证据：** 证据必须存在、未发生在未来，并且行动主体实际知晓；需要共同知识的互动必须逐个验证相关参与者。
8. **payload 专有校验：** RulePackage 目标约束、NPC 计划依赖、组织成员资格等由对应 validator 检查。
9. **输出：** 返回结构化 issues；本函数不执行成本、效果或状态变更。

### 4.4 身份、权限与引用边界

- 使用 F1 的 `EntityRef(kind, id)`，不依赖裸 ID 猜测实体类型。
- 通过 `build_legacy_entity_catalog()` 组合旧人物、势力、地点和扩展实体目录；不创建第二份实体事实。
- 不允许未知引用静默忽略。
- 不允许把 actor 伪装成 target 或 participant。
- 当前没有独立的 `player_character_id` 持久化字段；F2.3 只能使用上述主角名称绑定规则。不得在本阶段顺带新增玩家身份字段或改变存档结构。
- `FactionStateRecord.member_character_ids` 是兼容状态投影；当前 StateEngine 每轮会根据 WorldBible 中 CharacterProfile.faction_ids 重新构建成员集合。F2.3 应复用该现有权威规则，不把模型提案或旧快照中的成员列表当作可自由修改的成员事实。
- 当前 WorldBible / WorldState 没有通用 RBAC / permission-grant 注册表。**F2.3 不得擅自新增通用角色权限数据库或 permission component。** 当前默认通过可信来源角色绑定、RulePackage 条件和现有领域授权规则完成权限验证。若后续确实需要通用授权模型，另立设计任务并向用户说明。
- system 来源必须由后端内部调用者构造；不能让 JEV / DeepSeek 通过返回字段提升权限。

### 4.5 在场与地点规则

- 玩家角色的位置：读取 WorldState.current_location_id。
- 旧 NPC 的位置：使用现有 `resolve_npc_presence(world, day_index, minute_of_day, npc_travel)`；旅行记录优先级和日程解析继续沿用现有规则。
- 扩展实体的位置：读取其 `WorldState.entity_states[].location_ref`。
- Location 实体本身不是“在某个地点的人物”；不得套用角色在场规则。
- Faction 是抽象组织主体；只有某类行动要求现场代表时，才检查代表成员的在场。
- RulePackage `same_location`、NPC interaction、plan step 和 group operation 分别按自己的业务语义决定在场要求。
- 不得仅凭 NPC 日程推断其知道某事件；在场和知识是两个独立条件。

### 4.6 知识与证据规则

- 旧角色的事件知情范围以 WorldEventRecord.known_by_character_ids 为当前兼容事实来源。
- 扩展实体只有在存在明确、版本化的 knowledge component 时才可以声明已知事件；没有知识数据不能推断为知道。
- 所有 evidence_event_ids 必须存在于当前 WorldState.events，且 event.turn_index 不得晚于当前回合。
- 角色行动的证据必须由该行动角色知晓。
- NPC 互动若要求共同知识，actor / target / additional participants 必须分别满足该证据的知情条件。
- 组织行动必须把证据绑定到实际代表行动的成员；不能因为组织知道就默认所有成员知道。
- 不得把参与事件、同处一地、关系亲密或模型文字自动提升为知情。
- F2.3 只验证现有知识事实；通用事件知情字段的持久化扩展放到 F3 处理。

### 4.7 专有 validator 的边界

共享 validator 不取代现有专有业务规则：

| payload | 共享校验之外必须保留的专有规则 |
|---|---|
| RulePackage | rule_id 存在、RulePackage version、目标数量、distinct_target、same_location；成本 / 条件 / 效果结算由 F2.4 负责 |
| NPC plan step | plan 属于 actor、plan active、step 存在、action_type 匹配、依赖步骤完成、进度不回退、travel 目标和时间合法 |
| NPC interaction | 单一 character target、互动地点、实际共同在场、因果证据和共同知情 |
| Group operation | faction actor、代表成员资格、目标组织和目标成员关系、行动类型限制 |
| Trade / resources | 继续使用现有资源上限、非负余额、双边守恒和交易专有校验；不得在共享 validator 中复制第二套实现 |

### 4.8 F2.3 任务包

| Task ID | 目标 | 主要文件 | 依赖 |
|---|---|---|---|
| F2.3-A | 定义 ActionValidationContext、Issue、Result 和只读上下文构建器 | 新增 `app/services/action_preconditions.py`；新增 `tests/test_action_preconditions.py` | F2.2 |
| F2.3-B | 实现请求关联、EntityCatalog 引用、source / actor / role 校验 | 同上；必要时只读调用 `legacy_entities.py` | F2.3-A |
| F2.3-C | 实现地点、NPC presence、知识和 evidence 校验 | 同上；复用 `resolve_npc_presence` | F2.3-B |
| F2.3-D | 实现 Rule / NPC plan / interaction / group 专有 validator 入口 | 同上；复用现有 StateEngine 规则，不复制资源结算 | F2.3-C |
| F2.3-E | 建立五题材矩阵、负向用例和纯函数 / 无突变回归 | `tests/test_action_preconditions.py` 与必要的 fixture | F2.3-D |

**F2.3 允许文件：**

- 新增 `apps/api/app/services/action_preconditions.py`。
- 新增 `apps/api/tests/test_action_preconditions.py`。
- 仅在确有必要时，对 `apps/api/app/domain/actions.py` 增加只读辅助类型；不得改变已有 ActionRequest / ActionProposal wire format。
- 不修改数据库、WorldState schema、前端、main.py 或 JEV 执行流程。

**F2.3 明确不做：**

- 不执行成本、效果、时间推进或状态提交。
- 不生成事件、记忆、关系变化或资源变化。
- 不接入 main.py、JEV simulation 或 SQLite。
- 不新增通用 RBAC、权限 grant 存储或任意 DSL。
- 不删除旧 validator。
- 不改变旧存档。

**F2.3 退出标准：**

- 四种 payload 均有合法 / 非法测试。
- actor、source、target、participant、location、knowledge、evidence、rule version 的边界均有负向测试。
- 至少五类题材 fixture：奇幻、科幻、现代、校园 / 恋爱、生存。
- 输入 WorldState 在调用前后完全相同。
- 输出稳定、可序列化、issue code 稳定。
- 现有 API、JEV、RulePackage 和 Windows 持久化测试不回归。

---

## 5. F2.4 — 统一行动执行与结算入口

### 5.1 目标

F2.3 只判断“能不能执行”。F2.4 建立一个统一执行入口，但**不要求所有 payload 使用同一套领域规则**。

统一的是外层生命周期：

`ActionRequest → ActionProposal → Precondition Validation → Typed Handler → ActionExecutionResult`

每种 payload 仍由对应 handler 处理：

- RulePackage handler：使用现有受限 RulePackage v1。
- NPC plan handler：复用现有计划步骤规则。
- Interaction handler：复用现有互动、因果和共同知识规则。
- Group handler：复用现有成员、资源、关系和贸易校验。

### 5.2 结果契约（PROPOSED DEFAULT）

新增统一 `ActionExecutionResult`，至少包含：

- action_id、proposal_id；
- precondition_result；
- status：`accepted` / `blocked`；
- 可选 outcome：`success` / `failure`；
- reason_code 和 warnings；
- consumed_minutes；
- `candidate_state: WorldState`：只对输入快照的深拷贝应用结果；不得修改调用方传入的 current_state，也不得持久化。

注意：

- `failure` 与 `blocked` 不同：规则允许尝试但结果失败时，可以按 RulePackage 定义消耗成本 / 时间；blocked 必须不产生效果、不扣成本、不耗时间。
- `accepted` 表示本次行动已应用到私有候选快照，不代表数据库已经提交，也不代表它已成为权威事实。
- 候选快照只能交给 F3 StateTransitionService 做最终不变量验证和接受；只有该服务返回的 TransitionResult 才能交给 Repository 持久化。
- F3 不得把同一行动效果重复应用一次：它验证并接受 F2.4 handler 产生的候选快照，统一补齐 Accepted Event / 因果 / 知情范围和接受后副作用。
- 不允许用叙事文本、模型置信度或模型自报 status 覆盖后端结算结果。

### 5.3 handler 协议

建议使用简单的 Python Protocol / 明确函数，不建立插件市场或动态代码加载：

- `RuleActionHandler`
- `NpcPlanStepHandler`
- `InteractionActionHandler`
- `GroupOperationHandler`

统一 executor 根据 payload discriminator 选择 handler。handler 接收可信上下文和只读当前状态，返回 typed result；不能访问 SQLite，也不能直接调用 Provider。

**F2.4 的渐进实现方式：** 初期 handler 复用 / 提取当前 `state_engine.py` 中已经确定性验证的领域处理函数，在深拷贝 WorldState 上生成 candidate_state；不得递归调用公开的 `apply_state_delta()` facade。逐个 handler 抽取，不允许一次搬迁整个 StateEngine。F3-A 再把候选状态的最终不变量验证、Accepted Event、因果 / 知情范围和接受后副作用统一封装进 `StateTransitionService`。该服务消费一次 handler 结果，不重复应用同一成本 / 效果；它是唯一返回“已接受 WorldState”的边界，Repository 只持久化其返回值。这样 F2.4 可以先建立统一入口，F3 再统一唯一接受边界，不要求低思考强度执行模型一次性完成两个阶段。

### 5.4 F2.4 任务包

| Task ID | 目标 | 主要文件 | 依赖 |
|---|---|---|---|
| F2.4-A | 定义 ActionExecutionResult 和最小 handler protocol | 新增 `apps/api/app/domain/action_results.py`；新增 `apps/api/tests/test_action_executor.py` | F2.3 |
| F2.4-B | 建立 RulePackage handler，复用 `execute_action()` | 新增 `services/action_executor.py`；`rule_engine.py`；测试 | F2.4-A |
| F2.4-C | 建立 NPC / interaction / group handlers，逐个委派现有专有规则 | `action_executor.py`、`compat/legacy_actions.py`、按需拆出的 StateEngine handler；测试 | F2.4-B |
| F2.4-D | 让 `apply_state_delta()` 保留为 facade，并将行动字段逐步委派给统一 executor | `state_engine.py`、`action_executor.py`、legacy tests | F2.4-C |
| F2.4-E | 确定性重放、原子回滚、跨题材行为等价回归 | `test_action_executor.py`、`test_rule_engine.py`、`test_state_engine.py` | F2.4-D |

**F2.4 实施限制：**

- 不删除 `apply_state_delta()`。
- 不一次性重写 2,000 行 StateEngine。
- 不把 NPC 计划、社交互动、组织贸易全部改写成 RulePackage DSL。
- 不在 F2.4 新增未经定义的 DSL 操作。
- 不在 F2.4 持久化 WorldState 或直接操作 SQLite。
- candidate_state 只能是独立深拷贝；原始输入状态在函数调用前后必须完全相同。
- F2.4 的原子性只验证内存候选快照；SQLite 整回合事务仍由 F3 / Repository 负责。
- 迁移时必须逐项对照旧行为和现有测试。

**F2.4 退出标准：**

- 玩家、NPC、组织行动共享相同外层 request / proposal / precondition / result 契约。
- 不同 payload 仍调用正确的专有 handler。
- blocked 不扣成本、不耗时间、不产生事件。
- failure 与 blocked 有明确区别。
- 规则随机结果可通过可信 seed 复现。
- 单个行动的候选状态要么完整应用、要么完全回到输入快照。
- 所有旧 StateDelta 调用仍可通过 facade 工作。

---

## 6. F3 — 权威状态转移、事件与持久化运行时

### 6.1 目标

F3 将“候选行动执行结果”变成唯一可信的游戏事实，并保证内存状态、Accepted Events 和 SQLite 回合记录一致。

F3 不新增玩法，不拆微服务，不建立独立 Event 表。

### 6.2 StateTransitionService

**目标接口（PROPOSED DEFAULT）：**

`StateTransitionService.apply(world, current_state, transition_command) -> TransitionResult`

职责：

1. 验证输入快照版本和 transition preconditions。
2. 在深拷贝 / 候选快照上应用所有效果。
3. 验证所有受影响实体、属性、资源、关系、位置和计划状态。
4. 创建服务端生成的 Accepted Event。
5. 计算实际参与者、知情范围和因果引用。
6. 根据已接受事件更新记忆、关系、目标、计划和任务等副作用。
7. 返回新 WorldState、accepted_events、warnings 和 transition status。

规则：

- 只接受 F2.4 ActionExecutor 产生的 ActionExecutionResult / TransitionCommand；不接受未经校验的原始模型 JSON。
- F2.4 handler 产生的 candidate_state 是不可持久化的临时候选副本。StateTransitionService 对该副本执行最终状态不变量验证，统一生成 Accepted Events、因果 / 知情范围和接受后副作用，然后返回唯一可供 Repository 保存的 TransitionResult.new_state。
- StateTransitionService 不得再次执行同一行动的成本和效果；它负责最终验证与接受，不做双重结算。
- 任何一个行动的成本、效果、事件和副作用必须一起接受或一起拒绝。
- 一个回合可包含多个独立行动；每个行动分别满足原子性，但最终回合快照必须整体持久化。
- StateTransitionService 不导入 SQLite、FastAPI、JEV 或 DeepSeek。
- `apply_state_delta()` 保留为旧调用兼容 facade，内部委派给新 service；旧调用全部迁移并通过测试前不删除。

### 6.3 Accepted Event 通用引用扩展（PROPOSED DEFAULT）

当前 `WorldEventRecord` 主要使用 character ID 列表，不能完整表示设备、地点、物品等通用实体参与事件。

建议在 F3 增加通用引用字段：

- `actor_ref`
- `target_refs`
- `participant_refs`
- `known_by_refs`
- `location_ref`
- `source_action_id`
- `caused_by_event_ids`

兼容要求：

- 保留旧 `participant_character_ids`、`known_by_character_ids` 和 `location_id` 字段。
- 对旧事件读取时，兼容适配器可从旧字段投影通用 EntityRef。
- 新事件以通用 EntityRef 为规范字段；旧 character ID 字段只作为兼容投影。
- 不新增 Event SQLite 表；Accepted Events 仍位于 WorldState.events。
- 如需修改 WorldState wire format，建立明确 v12 → v13 迁移；旧 v11 及更早版本仍需经过既有迁移链。
- 知情范围由后端根据实际参与、目击、传播规则计算；模型不能直接指定 known_by_refs。

### 6.4 Event ID、因果和副作用

- Event ID 由可信 StateTransition 生成，不接受模型提供的任意 ID 作为最终 ID。
- 持久化回合的事件 ID 使用稳定输入组合生成（例如 UUIDv5）：`session_id + request_id + action_id + event_ordinal`；同一请求重试必须得到相同 ID。ephemeral 回合使用本次执行的 execution_id 作为作用域，不承诺跨独立请求去重。
- 同一存档、同一回合、同一 action_id 和事件序号必须得到确定性唯一 ID。
- caused_by_event_ids 必须引用当前或更早已存在的事件；拒绝未知事件、未来事件和循环引用。
- 记忆必须引用 Accepted Event；记忆所属实体必须在该事件的知情范围内。
- 关系变化必须有合法来源事件，并保留 directed / undirected 语义。
- 资源变化必须通过 ResourceBalance / 旧资源专有 handler 的余额、预留量和上限校验；不能凭空增加。
- 同一 action_id / event ID 不得重复应用。
- 事件列表仍保存在 WorldState 快照，按当前既有上限和清理规则管理；若需要改变保留上限，另设任务并给出数据丢失分析。

### 6.5 SQLite 回合提交与幂等

当前基础必须保留：

- `session_turns` 是权威回合记录。
- `history_json` 是派生的有界提示词缓存。
- `current_turn_json` 是最新 StoryTurn 视图。
- `game_sessions.world_state_json` 是单存档权威动态状态快照。
- `append_turn()` 使用 BEGIN IMMEDIATE 和 expected_turn_count 乐观并发条件。

**F3 幂等默认方案（PROPOSED DEFAULT）：**

1. SessionTurnRequest 增加 `request_id`；前端每次新玩家提交生成一个 ID，只有开始一条新玩家行动时才生成新 ID；网络重试必须复用原 ID。
2. `session_turns` 增加可空的 `request_id`、`request_hash` 列；旧回合保持 NULL，不回填伪造 ID；建立 `UNIQUE(session_id, request_id)`，SQLite 对 NULL 的多行行为可保留旧记录。
3. 服务端对规范化后的 `player_action + 相关请求选项` 计算 request_hash；不把 request_id 本身纳入 hash。
4. 模型调用前先做只读重复请求预检查，减少重复计费；此时不得持有 SQLite connection 或 `DATABASE_LOCK`。
5. 最终写入时在短事务 `BEGIN IMMEDIATE` 内再次检查 request_id：相同 ID + 相同 hash 返回 duplicate / already-committed 并要求客户端重载当前存档；相同 ID + 不同 hash 返回 409 idempotency conflict；只有不存在的 ID 才继续 expected_turn_count 检查、UPDATE 和 INSERT。
6. 两个并发相同 request_id 的请求即使同时通过预检查，最终也由事务内二次检查和唯一索引保证最多只有一个事实提交成功。
7. expected_turn_count 乐观并发检查继续保留；request_id 不替代 turn_count。不同 request_id 的过期回合仍返回 409。
8. 旧客户端不提供 request_id 时，服务端可生成临时 ID 维持 wire compatibility，但无法为旧客户端的跨请求重试提供完整去重保证；新前端必须发送稳定 request_id。

**保证边界：** F3 保证同一 request_id 不会重复提交世界事实；外部模型网络调用在崩溃或并发竞态下不承诺 exactly-once 计费。持久化回合先读取快照并关闭只读连接，再进行模型调用 / 状态计算；不得持有 SQLite connection 或 `DATABASE_LOCK` 等待网络。只有所有结果准备完成后才打开短写事务提交。

该方案需要 SQLite schema v3 → v4 迁移；不得删除旧回合数据。

### 6.6 SessionRuntimeMetadata 持久化

F1.2 已建立 `SessionRuntimeMetadata`、`SessionBudgetMetadata` 和 `UsageLedgerEntry` 领域模型，但当前仍通过兼容投影保存在 WorldState v12 旧字段。

**建议默认方案：**

- 在 `game_sessions` 增加独立 `runtime_metadata_json` 列，保存 SessionRuntimeMetadata。
- 将旧 WorldState 中的 usage / budget 字段一次性、幂等地迁移到 runtime metadata。
- 迁移期间继续读取旧字段；不能重复累计 usage 或重复计算费用。
- 新代码写入 runtime metadata；旧字段仅作为过渡兼容投影，直到 API / UI 读取方全部迁移。
- 不把 usage、provider latency、route trace、budget counter 当作游戏世界事实。
- 迁移必须覆盖旧存档加载、连续保存、备份、恢复和回滚测试。

此项可在 request_id 迁移完成后使用 SQLite schema v5 单独实施，避免一个任务同时修改两类持久化语义。

### 6.7 叙事与已接受事实一致

**采用 outcome-first 规则（PROPOSED DEFAULT）：**

- ActionProposal 和 StateDelta 都是提议，不是事实。
- StateTransition 先确定已接受的行动结果。
- 最终 StoryTurn 必须基于已接受的 ActionResolution 和候选 / 已提交 WorldState 生成。
- 被 blocked / rejected 的行动不得被旁白描述为成功；若行动失败，叙事必须表达失败或受阻。
- StoryDirector 的叙事接口不再拥有状态写入权；新接口只返回 StoryTurn / NarrativeDraft，不返回可直接提交的 StateDelta。
- 旧 `StoryDirectorOutput.state_delta` 在迁移期间由兼容 adapter 处理；所有调用迁移完成前不删除。
- 若模型输出与 accepted outcome 冲突，优先重写一次；重写失败则使用确定性安全叙事，不得保留矛盾文本。

### 6.8 F3 任务包

| Task ID | 目标 | 主要文件 | 依赖 |
|---|---|---|---|
| F3-A | 从 StateEngine 提取 StateTransitionService，保留 facade | 新增 `services/state_transition.py`；`state_engine.py`；state tests | F2.4 |
| F3-B | 扩展 WorldEventRecord 通用引用字段和 v12 → v13 迁移 | `apps/api/app/schemas.py`、`state_engine.py`、migration tests | F3-A |
| F3-C | 统一 Event ID、因果、knowledge scope 和接受后副作用 | `state_transition.py`；event tests；memory / relationship tests | F3-B |
| F3-D1 | SQLite schema v3 → v4：增加 nullable request_id / request_hash 列和唯一索引，旧记录保持 NULL | `database.py`、`test_database_migrations.py`、backup / restore migration tests | F3-C |
| F3-D2 | Repository / API 幂等：事务内二次检查、hash 冲突、duplicate 响应和 expected_turn_count 并发保护 | `schemas.py`、`repositories/sessions.py`、`main.py`、API / repository tests | F3-D1 |
| F3-D3 | 前端稳定 request_id：新行动生成一次、同一请求重试复用、成功后清除 pending ID | `apps/web/src/lib/worldClient.ts`、`apps/web/src/App.tsx`；Web typecheck / build | F3-D2 |
| F3-E | SessionRuntimeMetadata 独立持久化和 SQLite v4 → v5 迁移 | `domain/runtime.py`、`compat/legacy_runtime.py`、`database.py`、`repositories/sessions.py`、usage tests | F3-D3 |
| F3-F | 新增 outcome-first narrative contract，保留旧输出 adapter | `story_director.py`、`schemas.py`、narrative tests | F3-A |
| F3-G | 事务、并发、幂等、恢复、备份和旧存档完整回归 | `test_database_migrations.py`、`test_backup_restore.py`、`test_api.py`、Windows CI | F3-D3 / F3-E / F3-F |

### 6.9 F3 退出标准

- WorldState 只有一个权威写入服务：StateTransitionService。
- 所有 accepted events 均有稳定 ID、有效因果链和正确 knowledge scope。
- 被拒绝的提议不会出现在 WorldState 或事件记录中。
- 单个行动原子性成立；失败无部分资源 / 属性 / 关系 / 记忆变化。
- 同一 request_id 不会重复提交事实；不同 payload 复用同一 request_id 会冲突。
- 并发 stale turn 返回 409，不覆盖新状态。
- StoryTurn、WorldState、history cache、turn_count 和 session_turns 同一事务提交。
- SQLite schema v1–v5 和 WorldState v11 / v12 兼容迁移、备份、恢复均有测试。
- usage / budget 已与世界事实隔离，旧存档数据不丢失。
- StoryDirector 不再能直接提交状态变化；叙事与 accepted outcome 一致。

---

## 7. F4 — 运行时协调与决策路由

### 7.1 目标

F4 将 F2 的行动协议、F3 的状态转移和现有 JEV / DeepSeek 客户端组织成一个可测试的运行时。F4 只完成接口、Mock、编排和本地验收，不进行真实服务商验收。

### 7.2 Provider Ports 与 Mock Providers

**原则：**

- Provider 只接收结构化任务请求，返回结构化结果、模型标识和可选 usage。
- Provider 不读写 SQLite，不创建事件，不修改 WorldState。
- 业务层不直接依赖 httpx、OpenAI SDK 或某服务商响应格式。
- 现有 `JevClient` 和 `OpenAICompatibleClient` 保留为 adapter；不是重新开发两套 client。
- Application composition root 负责根据本地设置注入 provider。
- F4 CI 全部使用 Mock；JEV 默认关闭；无 API Key 时也能运行完整测试。

建议最小端口：

- `StructuredDecisionProvider`：JEV 结构化候选判断 / 批量决策。
- `NarrativeProvider`：DeepSeek / 主叙事模型生成自然语言。
- `ProviderCallResult[T]`：typed payload、provider、model、usage、latency、status / normalized error。
- 测试代码中的 fake providers（例如 `FakeStructuredDecisionProvider` / `FakeNarrativeProvider`）：可预设正常、超时、无效响应、低置信度和 provider unavailable；不新增生产 Mock provider 实现。

不要建立通用 Agent Framework、动态插件系统或每 NPC 一个 Provider 实例。

### 7.3 DecisionRouter

固定优先级：

1. **Local deterministic：** 规则可完全确定时不调用模型。
2. **JEV structured：** 任务可表达为有限候选集、低风险、结构化判断、可批量处理。
3. **DeepSeek escalation：** 自由输入歧义、复杂动机、人物关系冲突、陌生行动、高影响后果、JEV 低置信度或无效输出。
4. **Local safe fallback / clarification：** provider 不可用、预算不足或输出无法验证时，采用确定性回退或要求玩家澄清；不能假装模型已完成。

初始策略：

- 沿用当前 `MIN_LOCAL_ROUTE_CONFIDENCE = 0.75` 作为现有简单玩家规则路由的兼容默认值；它不是所有任务通用的置信度阈值。
- 每类任务声明允许的 provider、候选上限、置信度阈值和升级原因。
- JEV 只选择候选，不生成最终旁白。
- 任何 JEV / DeepSeek 输出必须重新进入 F2.3 / F2.4 / F3。
- JEV 批量决策保持现有每周期上限；当前最多 60 个结构化判断问题，不得在 F4 擅自提高。
- 保留现有 supporting / background / core 人物分层，不得为每个 NPC 每回合创建单独模型调用。

### 7.4 EventDispatcher 与 RuntimeScheduler

**EventDispatcher：**

- 输入只能是 F3 StateTransition 已接受的事件。
- 根据 event participants、targets、location、causal links、active plans 和当前故事上下文筛选潜在响应对象。
- 按 simulation_tier 和知识边界过滤。
- 在一次 TurnCoordinator 调用内，以 `event_id + entity_ref + task_kind` 作为稳定去重键；同一事件 / 实体 / 任务不得重复调度。
- F4 V1 不建立持久化事件队列或独立 dispatch ledger：调度任务必须在当前回合中有界处理，并与该回合一起提交。进程在提交前崩溃时，整个回合不成为事实；重试由 F3 request_id 保护。若未来确实需要跨回合延迟任务，再单独提出持久化队列设计和迁移。
- 不执行行动，不写 WorldState；只产生有限的 ScheduledDecisionTask。

**RuntimeScheduler：**

- 只在玩家回合、重要事件、世界日程边界或明确时间推进时运行。
- 不启动持续后台循环，不模拟全世界。
- 只调度当前故事相关的人物 / 组织。
- 批量处理同一类结构化决策。
- 保留现有每周期问题数、NPC 行动数、互动数和组织行动数上限；增加上限必须另设任务和压力测试。
- background NPC 默认使用确定性日程，不单独调用模型。
- 所有 scheduler 输出仍是候选任务，必须走统一 Action 生命周期。

### 7.5 TurnCoordinator

TurnCoordinator 是 F4 的核心应用服务，统一持久化与无存档回合：

**建议方法：**

- `execute_session_turn(session_id, request) -> TurnResult`
- `execute_ephemeral_turn(request) -> TurnResult`

**持久化回合步骤：**

1. 通过 SessionRepository 读取存档快照和 expected turn_count，完成后关闭只读连接。
2. 预检查 request_id / request_hash，拒绝已提交的重复请求。
3. 模型调用、JEV / DeepSeek 请求、规则计算和候选状态构造期间不得持有 SQLite connection、写事务或 `DATABASE_LOCK`；只在最终提交阶段打开短写事务。
4. 从可信存档构造 ActionRequest；模型不能指定 actor、source、evidence ownership 或 expected turn。
5. 构造模型所需的最小上下文；只注入角色已知信息和相关原著证据。
6. DecisionRouter 决定 local / JEV / DeepSeek 路径。
7. 获取 ActionProposal / DecisionResult；严格 schema 校验。
8. 通过 F2.2 adapters 归一化旧 proposal。
9. 通过 F2.3 precondition validator。
10. 通过 F2.4 executor。
11. 通过 F3 StateTransitionService 验证并接受候选状态，统一生成 Accepted Events。
12. EventDispatcher / RuntimeScheduler 只处理本轮新接受且故事相关的事件。
13. 所有 NPC / 组织提议再次走 F2.3 / F2.4 / F3。
14. 基于 accepted outcome 生成最终 StoryTurn / ScenePlan。
15. 记录 SessionRuntimeMetadata / UsageLedger。
16. SessionRepository 使用一个 SQLite 写事务提交完整回合。
17. 提交成功后才向 API 返回最终结果；失败则丢弃候选状态。

**无存档回合：**

- 复用同样的 Action / Transition / Router 业务服务。
- 不调用 SessionRepository，不写 SQLite。
- 不复制一套 `apply_state_delta` 或规则实现。
- 输出仅在当前请求中有效。

### 7.6 API 边界

F4 完成后：

- `POST /api/sessions/{session_id}/turns` 只解析 SessionTurnRequest、调用 TurnCoordinator、映射结果 / HTTP errors。
- `POST /api/game/turn` 只解析 GameTurnRequest、调用 ephemeral coordinator。
- `main.py` 不再直接串联 `route_player_action`、`direct_story_turn`、`apply_state_delta`、`run_jev_social_simulation` 和 `append_turn`。
- Provider Settings / JEV Settings endpoints 保留；真实连接测试接口仍属于 F10，不是 F4 CI 的验收依赖。

### 7.7 F4 任务包

| Task ID | 目标 | 主要文件 | 依赖 |
|---|---|---|---|
| F4-A | Provider Ports 和 typed ProviderCallResult | 新增 `app/ports/__init__.py`、`app/ports/providers.py`、`tests/test_provider_ports.py`；测试替身只放测试代码，不新增生产 Mock 服务 | F3 |
| F4-B | DecisionRouter 注入 provider、分类任务、置信度和升级原因 | `decision_router.py`、router tests | F4-A |
| F4-C | EventDispatcher：只分发 Accepted Events 并在单回合内去重 | 新增 `services/event_dispatcher.py`；dispatcher tests | F3 / F4-A |
| F4-D | RuntimeScheduler：事件驱动、故事相关、有界批处理 | 新增 `services/runtime_scheduler.py`；scheduler tests；复用 JEV caps | F4-C |
| F4-E1 | TurnCoordinator 持久化 session turn 编排 | 新增 `services/turn_coordinator.py`；session coordinator tests | F4-B / F4-D |
| F4-E2 | TurnCoordinator ephemeral turn 编排，复用同一业务服务 | `turn_coordinator.py`；ephemeral coordinator tests | F4-E1 |
| F4-F | 两个 API turn endpoints 改为薄 facade，移除重复编排 | `main.py`、`repositories/sessions.py`、API tests | F4-E2 |
| F4-G | 五题材、Mock provider、失败回退、预算、重复请求和持久化端到端测试 | API / integration tests、必要的 test fixtures | F4-F |

### 7.8 F4 退出标准

- 两个回合 API endpoint 共用同一 TurnCoordinator。
- 无真实 API Key 时可以运行所有 F4 测试。
- Mock 可以模拟 JEV / DeepSeek 正常、超时、错误 JSON、低置信度、不可用和 usage 缺失。
- local → JEV → DeepSeek 升级逻辑有确定性测试。
- 所有模型输出必须通过 F2 / F3；Provider 无法直接写事实。
- EventDispatcher 只消费 Accepted Events；重复事件不会重复触发。
- RuntimeScheduler 有明确触发条件、人物筛选、批次上限和冷却。
- 不创建每 NPC 每回合独立模型调用。
- 持久化和 ephemeral 回合共享业务逻辑。
- narrative 不能与 accepted state 冲突。
- 三项 CI 全部通过。

---

## 8. 跨题材测试标准

F2–F4 的通用核心必须至少使用以下五种 fixture；不允许用一个奇幻 / 中世纪 fixture 代替跨题材验证。

| Fixture | 必须覆盖 | 不得强制启用 |
|---|---|---|
| 奇幻 / 魔法 | 人物属性、资源消耗、调查、关系、事件证据 | 王国、封建领地 |
| 科幻 / 太空 | 设备实体、能源、位置、权限、组织协作 | 魔法属性 |
| 现代都市 | 金钱、物品、地点、信息、人物关系 | 势力领土、军队 |
| 校园 / 恋爱 | 日程、同地点互动、共同知识、关系变化 | 战斗、宏观组织模拟 |
| 生存 / 冒险 | 食物 / 能源、移动、风险、物品、时间 | 经济生产链 |

每个 fixture 至少有：

- 一个有效行动；
- 一个 actor / target / participant 非法引用；
- 一个地点 / 在场失败；
- 一个知识 / evidence 失败；
- 一个资源不足或领域规则失败；
- 一个 blocked 不产生状态变化的用例；
- 一个 accepted event 因果链用例；
- 一个重复 request / event 幂等用例；
- 一个序列化、加载和旧存档兼容用例。

F4 阶段先验证每种题材 3–5 个连续 mock turns；F9 再进行每种题材 10–20+ 回合的完整长回合验收。不得把 F4 的短回合测试描述为 F9 已完成。

---

## 9. 统一质量门槛与执行命令

### 9.1 后端

在仓库根目录：

```powershell
cd apps/api
python -m pip install -r requirements.txt
pytest -q
```

任务开发期间先运行目标测试，例如：

```powershell
pytest -q tests/test_action_preconditions.py
pytest -q tests/test_action_executor.py
pytest -q tests/test_state_engine.py
```

### 9.2 Web

```powershell
cd apps/web
npm install
npm run typecheck
npm run build
```

### 9.3 Windows

必须由 GitHub Windows CI 验证：

- PowerShell 5.1 launcher check；
- API / Web 本机启动；
- SQLite autosave；
- backup / restore；
- stop / restart recovery；
- 端口关闭和进程身份安全。

不得仅凭 Linux pytest 声称 Windows 集成通过。

### 9.4 测试纪律

- 不得删掉旧测试来让新测试通过。
- 不得放宽 Pydantic strict validation 来适配模型输出。
- 不得把警告数、测试数或 mock 结果伪装成真实模型验收。
- 失败测试必须定位原因并修复；如果属于旧行为变更，先说明影响并等待用户确认。
- 对 WorldState / SQLite schema 的修改必须新增迁移、旧存档读取、备份和恢复测试。
- 对 Provider / prompt 的修改必须验证 prompt stable prefix、知识隔离和 usage parsing。

---

## 10. 明确不属于 F2–F4 的工作

下列工作不能为了“让架构看起来完整”而提前混入 F2–F4：

- F5：World Compiler 完整化、来源完整性、Genre Profile 正式编辑流程。
- F6：完整人物连续性、记忆检索 / 压缩和有限组织系统增强。
- F7：StoryGraph、冲突图、章节分支和结局系统。
- F8：完整玩家流程与上层游戏体验集成。
- F9：五种以上题材的 10–20+ 长回合验收。
- F10：真实 JEV / DeepSeek 服务商接入、权限、缓存命中、Token、延迟和真实账单验收。
- F11：正式背景、角色立绘、表情差分、CG、高级镜头和视觉资产流水线。
- 不开发全世界人口、国家治理、宏观经济、产业链、文明演化或每 NPC 一个 LLM Agent。
- 不拆微服务，不引入云游戏服务器，不把用户 API Key 放入前端。
- 不执行模型生成的 Python / JavaScript / 任意脚本。

---

## 11. 推荐执行顺序与依赖图

严格按以下顺序推进：

```text
F2.3-A → F2.3-B → F2.3-C → F2.3-D → F2.3-E
  ↓
F2.4-A → F2.4-B → F2.4-C → F2.4-D → F2.4-E
  ↓
F3-A → F3-B → F3-C → F3-D1 → F3-D2 → F3-D3 → F3-E → F3-F → F3-G
  ↓
F4-A → F4-B
          ├→ F4-C → F4-D ─┐
          └─────────────── F4-E1 → F4-E2 → F4-F → F4-G
```

其中 F3-F 可在 F3-D1 / F3-D2 / F3-D3 / F3-E 之前独立实现，但必须在 F3-G 总验收前完成。为了便于低思考强度执行，默认仍按表格顺序执行，不并行开发共享 schema / StateEngine 文件。F3-D1 → D2 → D3 必须顺序执行；F4-E1 → E2 也必须顺序执行。

### 推荐 PR 粒度

- 每个任务包一个 PR；如果一个任务只增加契约和测试，也可以保持 Draft。
- 不把 F2.3、F2.4、F3、F4 合并成一个大型 PR。
- F2.1 → F2.2 → 后续 F2 任务按依赖堆叠；前序 PR 未合并时，不得把后续 PR 误标为可独立合并。
- 文档 PR 不代表代码实现完成。
- 所有重要 PR 仍由用户审阅和决定是否合并。

---

## 12. GPT-6.2 低思考强度执行提示

用户准备开始某个任务时，可以直接把以下提示交给执行模型，并填入唯一 Task ID：

```text
继续 Project Eden。请严格遵循仓库 AGENTS.md、PROJECT_MASTER_PLAN.md、
PROJECT_STATUS.md、ROADMAP.md、FOUNDATION_CONTRACTS.md 和
docs/F2_F4_ARCHITECTURE_EXECUTION_BLUEPRINT.md。

本次只执行 Task ID：<填写一个任务编号>。

要求：
1. 先检查 main、前置 PR、当前分支、源代码、测试和 CI。
2. 阅读该 Task ID 的目标、依赖、允许文件、禁止事项和验收清单。
3. 只实现本任务，不提前做下一个 Task，不擅自改变架构。
4. 先补针对性测试，再做最小代码修改。
5. 保留旧 API、StateDelta、StateEngine facade 和旧存档兼容，除非任务明确允许变更。
6. 不调用真实 JEV / DeepSeek，不做 F10 / F11 工作。
7. 运行目标测试、API 全量测试、Web typecheck/build，并等待 Windows CI。
8. 更新 docs/PROJECT_STATUS.md，记录真实 commit、测试结果、PR 依赖和下一项任务。
9. 创建小分支和 Draft PR；未经用户同意不得合并。
10. 如果发现文档与代码冲突、必须扩大文件范围或必须改变已确认决策，立即停止并说明，不得自行决定。

完成后只报告：实际改动、commit、PR、精确测试结果、未完成事项和下一 Task ID。
```

---

## 13. 本蓝图的验收与变更控制

本文件完成后，F2.3 代码开发仍处于暂停状态，直到用户审阅并确认本蓝图。

用户确认后：

1. 将本文件作为 F2–F4 执行细则。
2. 先执行 F2.3-A，不直接执行整段 F2.3。
3. 每完成一个 Task ID，先审阅其 PR 和 CI，再决定是否推进下一个任务。
4. 若实现中发现架构冲突，先更新本蓝图并取得用户确认。
5. 只有 F2.3-E、F2.4-E、F3-G、F4-G 分别达到退出标准，才允许将对应阶段标记为完成。

**F4 完成不代表 Project Eden 完整游戏已经完成。** 它只表示 F0–F4 底层框架具备可复用、可验证、可持久化和可协调的基础；后续仍按 F5 → F6 → F7 → F8 → F9 推进，最后才进行 F10 真实模型验收和 F11 正式视觉系统完善。
