# URE2 U10 — 架构师审阅件

分支：`fix/ure2-f7-schema15-compat` / `feature/ure2-f7-schema15-compat`（两分支同一 SHA）
本批最新 SHA：`31411c8224a6969ad86da4c6ac645dcb409e3fea`
上一基线：`cf8979a8b2038305e964a2bef294ddf87f4f7cc0`

## 1. 本批四个提交（按 ADR-URE2-015 顺序）

| SHA | 主题 | 触及文件 |
|---|---|---|
| `5671880` | 显式时间模型，子区间有界 | `app/services/ure_composition.py`、`tests/test_ure_composition_time.py` |
| `7d8352d` | partial 策略 atomic / completed_groups | `app/services/ure_composition_states.py`、`tests/test_ure_composition_partial.py` |
| `cf8979a` | U05 contest + U06 progress 组合节点 | `app/services/ure_composition.py`、`ure_composition_states.py`、`ure_composition_adapters.py`（新）、`ure_recipe_admission.py`、`tests/test_ure_composition_world_stages.py`（新）、`tests/test_ure_composition_progress_stage.py`（新） |
| `31411c8` | 条件分支，只读已接受结果 | `app/services/ure_composition_branch.py`（新）、`ure_composition_states.py`、`tests/test_ure_composition_branch.py`（新） |
| `bbdf349` | 执行器唯一计时权威；真实 contest 节点；`settle_composition` 传 world/branches | `action_executor.py`、`ure_composition_rule.py`、`ARCHITECT_REVIEW_U10.md`（新） |
| `eead5d5` | 真实 saved-turn 端到端 | `tests/test_ure_composition_saved_turn.py`（新） |
| `ddd183a` | U11 依赖摘要 + 缓存失效 | `ure_recipe_dependencies.py`（新）、`ure_recipe_bridge.py`、`tests/test_ure_recipe_dependencies.py`（新）、`tests/test_ure_recipe_bridge_context.py`（新） |
| `6aba4fa` | U12 生命周期（原子提交/重载/续跑/删除/迁移） | `tests/test_ure2_lifecycle.py`（新） |
| `2b66d1a` | U12 真实 UI 证据记录 | `ARCHITECT_REVIEW_U10.md`、`apps/web/package-lock.json` |
| `6b4a48f` | U12 NPL-1.0 共存 | `tests/test_ure2_npl_compatibility.py`（新） |
| `3e6923b` | progress 节点独立重算 | `ure_composition_adapters.py`、`tests/test_ure_composition_progress_stage.py` |
| `aea535e` | 并行检查点按 identity 合并 | `ure_composition_states.py`、`tests/test_ure_composition_progress_stage.py` |
| `151a0b2` | contest 可从已审阅配置进入 + 加载期校验补齐 | `rule_engine.py`、`action_executor.py`、`tests/test_ure_composition_contest_rule.py`（新） |

CI 同步改动：`.github/workflows/ci.yml` 的组合步骤加入上述全部测试文件；未降低任何门槛。

## 2. 请重点读的四处（按怀疑优先级）

### 2.1 `ure_composition_states.py::compose_states` 的分支求值时机

`31411c8` 前，分支在**组提交之后**求值，导致同组后继已经跑完，条件形同装饰。现在改为**每组执行前**求值，并做传递性跳过闭包。

请核对：
- `pending` 分支在循环结束仍非空时抛 `CompositionContractError`（我用"源节点从未被接受"来兜底，这是否过严？）
- 被跳过节点的 `minutes` 完全不进 `executed_minutes`（用独立累加器，不再用 `graph.total_elapsed_minutes()`）

### 2.2 `_assert_parallel_mergeable` 的检查面

`cf8979a` 新增：并行组内 `ure_progress_checkpoints_json` / `ure_evolution_checkpoints_json` 发生变化即拒绝。

请核对：这两个字段是不可合并的 JSON 文档，我判断"拒绝"优于"取其一"。若架构师认为应支持合并语义（例如按 identity 求并集），这是**未实现**，需要下发规则。

### 2.3 `_require_decidable`（分支可判定性）

我最初写了两版都被自己推翻：
- 第一版：源是后继祖先就拒绝 → 把常规用法（条件控制已有依赖边）误杀
- 第二版：源是唯一祖先才允许 → 与第一版自相矛盾

当前版本**不拒绝任何依赖形态**，只校验节点存在 / 非自身 / 不被两分支共控 / 源本身不被分支控制。

请核对：这是否等于放弃了一条本该有的不变量？

### 2.4 U05/U06 适配器的见证校验

`ure_composition_adapters.py`：
- contest 走 `settle_reviewed_contest` + `verify_reviewed_contest` 全状态比对
- progress 走 `prepare_saved_progress_candidate`，拒绝 `None`（legacy Work-v1）与 `blocked`

请核对：progress 我只取了 `candidate.writes`，**未**独立重算其 commit 见证（contest 做了）。是否必须补齐？

## 3. 证据（可自行复现）

```
# 定向
pytest -q tests/test_ure_composition*.py tests/test_ure_recipe_admission.py \
          tests/test_ure_recipe_bridge.py tests/test_ure_recipe_dependencies.py \
          tests/test_ure_checkpoint_coexistence.py tests/test_ure2_lifecycle.py
# 结果：343 passed（U10 阶段）；加 U11/U12 后见下

# 全量（含 U11 + U12）
pytest -q
# 结果：4047 passed, 3 skipped（U12 NPL 共存补入前）
#       4050 passed, 3 skipped（补入后，见最新一轮）

# Web（真实浏览器，非 mock）
cd apps/web
npm install --no-audit --no-fund          # 83 packages
npx playwright install chromium           # 148.9 MiB + 91 MiB
npm test                    # 21 passed
npm run typecheck           # clean
npm run test:review-page    # 4 passed（真实 Chromium）
PYTHON=<venv python> npm run test:product-flow  # 1 passed（导入→审阅→游玩→保存→恢复）
```

UI 证据说明：`test:product-flow` 本地必须显式把 `PYTHON` 指向项目 venv，
否则它 `spawn(process.env.PYTHON || "python")` 拿到系统 Python 而缺 pytest。
CI 的 Ubuntu 步骤先 `pip install -r requirements.txt`，所以那边不需要这个覆盖。
这是环境差异，不是代码缺陷——但值得记录，以免下次误判为回归。

分支 26 项覆盖：六个算子、fact 白名单、证据未到即拒绝、真假两侧各自单独执行、跳过不计时、下游传递跳过、畸形分支致命。

## 4. 明确未做（不要当成已完成）

- U10 之外的 NPL2 / F9 / F11 / F10 —— 未开始
- NPL 2.0 其余能力类型与它自己的 exit 行 —— 未覆盖；只做了 U12 要求的兼容方向
- **三求解器同一次 saved turn** —— contest 现可从已审阅配置进入组合（`151a0b2`），
  但尚未写端到端 HTTP 测试证明 U05+U08+U09 在一次 `POST /turns` 内全部落账

## 4.14 contest 组合节点改为「拒绝」而非「未审计结算」（`b3aad97`）

查证时得到一个关键澄清：**contest 求解释放器本身不写事件**。独立路径上，
`state_transition` 追加世界事件与 `ContestAuditCapture`，并绑定到同一个 event id。

组合路径不经过那段代码，所以此前的行为是：**改动受审阅计数器、不产生任何已接受
证据、却报告 `completed`**。这对 F3 重放与 F7 线程因果链都不可见。

现改为契约错误：

```
contest composition stage is not auditable yet:
no accepted event or audit capture is produced on this path
```

理由：**拒绝可恢复，未审计的结算不可恢复。** 且契约错误在 `atomic` 与
`completed_groups` 下都中止，不会被当成干净的「部分完成」。

原先断言「会结算」的 3 条测试已**替换**为：必须拒绝、拒绝后权威状态未改动、
在 `completed_groups` 下同样致命。

**这一步把 B 项从「待裁定」变成「已用拒绝兜住」**：即使最终决定不做审计，也不会
再有人在不知情的情况下拿到一笔无证据的结算。

## 4.15 U09 carry 并行合并对称化（`6fbeabb`）与并发证据（`794f9d2`）

**对称化：** 并行合并接受 U06 检查点、拒绝 U09 carry，没有合理依据——U09 文档是
`owner|attribute` 的字典，按 key 合并与 U06 按 identity 合并是同一法则。代价真实：
两个独立演化阶段即使无冲突也永远不能并行。现采用同一规则：独有项入并集、同 key
分歧即拒绝（不按顺序裁决）、空并集返回 `None`。7 项测试。

**并发：** contest 有并发测试、组合没有，而组合风险更高（推进数分钟时钟 + 同时改
多个属性）。实测：

- 不同 request_id 同版本竞争：恰好 1 个成功，时钟只推进 **8 分钟**（非 16），
  turn_index=1，存储状态与成功响应逐字节相同
- 同一 request_id 竞争两次：只结算一次，同样 8 分钟

**「8 vs 16」这条断言才是真正能抓出问题的**：只检查状态码的测试即使两个候选都提交
了也会通过。

查生产代码的真实调用点发现：`RecipeStructureCache`、`DependencyCheckedCache`、
`admit_answer_for_context` **此前只被测试引用**，没有任何生产调用。一个没人调用的
模块不算接口，所以 U11 的依赖摘要与缓存失效在 `ddd183a` 之后仍是死代码。

已补 `ure_recipe_consumer.py`（`355a33e`）：按现有 `JevClient` 契约
（`available` + `async evaluate`）取结构化提议，绑定 live 依赖摘要准入，记录有界
遥测（admitted / refused / no_provider / cache_hits），无 provider 时走显式
no-provider 路径。11 项测试。

**仍未解决的消费者缺口：NPC。**

`action_executor` 里 `requested_by == "npc"` 的分支只接受
`PlanStepActionPayload`，走的是 `local_npc_planner.propose_local_task_plans` 那条
独立路径，**不经过 `RulePackageActionHandler`**。因此：

- NPC 目前**无法**触发任何已审阅规则动作，包括组合动作
- 架构 U11 要求「actual player/NPC consumers」，NPC 这一半尚不成立

把 NPC 接进规则动作执行器意味着改变 NPC 的动作载荷类型与权威来源，属于设计决策，
我不自行改。**请裁定：NPC 是否应能触发已审阅组合动作？若应，走哪条载荷与审阅路径？**

升 v16 是这条分支上风险最高的改动：新增 `ure_evolution_checkpoints_json`，且曾因
「共享 U06 字段」被架构师否决。此前迁移只被「碰巧加载快照」的套件顺带覆盖，
**没有任何测试断言迁移对两份检查点文档做了什么**。

7 项针对真实 `migrate_world_state` 的断言：

- v15 存档升到 16，且 `changed=True`
- v15 的 U06 检查点**逐字节保留**——v15 已知该字段，它属于权威数据而非被忽略的扩展
- 新的 U09 字段迁移后为空，**绝不推断或伪造**
- **v15 快照「自称」携带演化检查点时不会被提升**——v15 时该字段未知，提升它等于
  接受伪造的持久记录
- 迁移幂等：第二次 `changed=False` 且 JSON 完全相同
- 完全无检查点的 v15 状态可干净升级
- 已是 v16 的状态不会被报告为「已变更」

**伪造文档那一条最重要。** 它正是「选项 C+A」与「共享字段」方案的分野所在，现在
被钉住而不是被假设。

## 4.12 CI 步骤的真实性验证

`exact CI` 要求不该只体现为「配置文件里有这一行」。实测：

- CI 组合步骤含 **28 个测试文件**，逐个确认在磁盘上存在
- 直接执行 CI 中那条命令（复刻其参数）：**225 passed**
- 本轮新增的 19 个 URE2 测试文件**全部**出现在 CI 配置中

这不是「CI 会绿」的推断，而是把 CI 的实际命令行下来跑一遍的结果。

写 F6 兼容测试时暴露的。

`_assert_parallel_mergeable` 原先只检查三样：`entity_states`、`events`、两份检查点
文档。**其余所有 WorldState 字段——`npc_plans`、`npc_goals`、`inventory`、
`relationships`、`tasks`、`faction_states`、`story_threads`——完全没被检查。**
而合并只写回 `entity_attributes` 与检查点集合，所以并行组内的节点改动这些字段时，
**改动会静默消失，而该阶段仍被报告为「已完成」**。

这与早期的并行覆盖是同一类缺陷，只是换了个面；对 F6 影响最直接：并行组里的 NPC
计划编辑会无声丢失。

现在改为**白名单**（`entity_attributes` + 两份检查点文档），未来新增的 WorldState
字段默认被拒绝，而不是默认被丢弃。`schema_version` 豁免，因为它是加载期属性、
不是阶段效果。

F5 / F6 兼容证据（`4fdac6b`、`e14787b`）：

- F5：真实审阅流程产出的世界能解析出配方规则、能在其状态上执行；循环配方在
  **应用计划时**就被拒绝，所以审阅过的世界不可能存下不可执行的配方
- F6：组合执行前后 `npc_plans` / `npc_goals` 逐字节不变；输入状态不被修改；
  原子回滚恢复计划面；并行组内的计划改动现在被拒绝而非消失

**仍然未做：** F5 审阅流程本身**不检查** `reviewed_composition`（该字段只出现在规则
模型与执行器中）。审阅是否应评估配方内容、依据什么标准，是架构决策。

production 那个 `UnboundLocalError` 证明了：**分支能解析、有引擎层测试，仍然可能在真实
路径上首次执行就崩**。因此我把「每个可从已审阅配置到达的 operation 都必须有真实
HTTP 断言」当作规程。

| operation | 真实 HTTP 证据 | 状态 |
|---|---|---|
| production | `test_ure2_composition_saved_production.py`（ore −2、iron +10） | ✅ |
| evolution | 同上（skill 10→60） | ✅ |
| allocation | 同上（holder 40→20、claimant 40→60） | ✅ |
| contest | — | ⛔ 被 4.6 的审计问题阻塞 |

**我尝试过用静态检查证明「没有同类 bug」，结论是做不到。** 模块级未定义名扫描通过、
函数级扫描也通过，但当时 production 分支依然是坏的。原因是 Python 把「函数内任意
位置出现 import」当作整个函数内该名字为局部变量，实际错误是 `UnboundLocalError`
（已绑定为局部但该路径未赋值），不是可静态识别的自由变量。唯一可靠的验证是逐分支
真实执行。

**另外记录一条真实行为：** 已审阅属性的 `default` 对**每个**拥有该槽的实体生效，
所以受领者初始也是 40 而非 0。仓库没有改写已存会话状态的接口，正确做法是在初始
状态时用已审阅默认值给双方建槽，而不是回写存档。

`tests/test_ure2_composition_saved_production.py` 走真实
`POST /api/sessions/{id}/turns`，配方为「冶炼 → 训练」：

- 冶炼消耗 2 单位 `ore`、产出 `iron`，训练把 `skill` 从 10 推到 60
- 持久化状态与响应逐字节相同
- 同一 `request_id` 重放返回 409，状态不变

**发现 1（真实崩溃 bug，已修）：`action_executor.py:385` 引用未定义的 `_json`。**

组合 production 分支是独立作用域，`import json as _json` 只写在另一个分支
（第 571 行）内部。因此**任何包含 production 节点的配方，一旦走真实 HTTP 路径必然
抛 `UnboundLocalError`**。此前的绿测试全部只覆盖引擎层、从未经过这条分支。
现已改为该分支自带导入，并加注释说明原因。

**发现 2（需架构师裁定）：动作槽的 `minutes` 被完全忽略。**

配方阶段合计 3 + 5 = 8 分钟，动作槽声明 6 分钟，实测世界时钟推进 **8 分钟**。
即 `consumed_minutes` 取 `composed.result.elapsed_minutes`，槽位自身的 `minutes`
不参与任何计算。

两种口径都说得通：
- 槽位是上限，配方必须落在其内（则当前实现越界，应改为拒绝或截断）
- 槽位对组合动作仅是声明性字段，阶段合计才是权威（则当前实现正确）

我不替架构师选。测试改为**钉住当前行为**（断言 `elapsed == 8` 且槽位确为 6），
使这个不一致不会在无人察觉的情况变化。

`tests/test_ure2_ephemeral.py` 走真实 `POST /api/game/turn`（scope 为
`("ephemeral","ephemeral")`），四项断言：

1. 已审阅 Progress Work 动作在 ephemeral 路径真实结算：输出 6、材料扣至 88、schema
   为当前版本
2. 调用方传入的快照**未被修改**（ephemeral 的快照是输入，不是可写缓冲）
3. 结果通过同一 WorldState schema 往返不变
4. 相同输入重放的**确定性**（不是 409）

**其中两项暴露了真实的设计边界，我按要求如实记录：**

- `action_executor.py:803` 把 U06 消费者**硬门控**在 `replay_scope[0] == "saved"`。
  因此 ephemeral 回合永远走 legacy Work-v1 路径，**不产生 U06 检查点文档**。
  我先按 saved 的行为写了「应有 1 条检查点」的断言，实测为 0 条——那是我的断言错
  （文档先前也把「未验证」写成了已覆盖），代码行为是自洽的。现改为断言「必须为
  None」并注明原因。
- ephemeral 路径**没有 request_id 去重**（`turn_coordinator` 中搜不到任何
  request_id/duplicate 处理）。saved 有 409 保护，ephemeral 没有。我先按 saved 的
  行为写了「重放应 409」的断言，实测返回 200——同样是断言错。现改为断言相同输入
  产生相同结果，这才是该路径真实的保证。

若要把这两处统一（U06 是否支持 ephemeral、ephemeral 是否需要重放保护），属于
架构决策，我不自行改这两个门控。

## 4.6 三求解器同回合的**真实阻塞点**（需要架构师裁定）

调查这项时发现的问题不属我可自行设计，故如实记录：

经组合引擎结算的 contest 会写入计数器与区间，**但不产出世界事件、也不产出
entity_state 记录**。直接测量结果：

```
contest:8:2     8 条计数器写入，2 分钟
events          0 -> 0
entity_states   0 -> 0
```

而独立 directed-contest 路径会追加世界事件与 `ContestAuditCapture`；并且 contest
审计仓库明确拒绝一个回合多于一条捕获（`len(captures) <= 1`）。

结论：**组合内的 contest 目前对 F3 审计链不可见**——它改了状态，却没有可供重放
校验的已接受发生记录。

我不会用「写个 HTTP 测试断言属性变了」来掩盖它：那会把一个丢掉审计轨迹的结算
报成已集成。需要两条裁定：

1. 组合结算的 contest 是否应产出与独立 contest 相同的事件 + 审计捕获？若是，
   捕获结构需从「每回合一条」改为「每个 contest 节点一条」。
2. 或者 contest 只能作为独立动作，`CompositionNodeSpec.operation` 里的 `contest`
   （`151a0b2`）应当回退？

在此裁定前，三求解器同回合测试不写，该项保持未完成。

ADR-URE2-012 要求配方从已审阅配置进入，因此 contest 必须先能被规则包表达——
而 `CompositionNodeSpec.operation` 原本是 production/allocation/evolution 的硬
`Literal`。

**同时修掉一个真实缺陷：** 执行器原先拿注入的 `contest_rule_id` 与 `node_id`
比较。节点 ID 是阶段名，规则 ID 是规则自己的标识，二者本是两回事；这样写会为
「节点名与规则名不同」的配方绑定错误的计划。现在从被绑定的规则（`bound.rule_id`）
取真实规则 ID。存档级 review 覆盖其中全部已审阅 contest，所以一个配方可以结算
多个不同 contest，只要各自命名自己的规则；与当前选中 review 冲突的节点被拒绝，
组合节点不得 disengage。

**另一个测试中发现的缺口：** `CompositionSpec.validate_plan` 的 docstring 自称
「执行时的校验也会在加载时运行」，但它只查了节点 ID 与边。环和并行写冲突能通过
加载、只在执行时失败，等于允许保存一个不可用的已审阅配方。现在加载时就构建同一
图并跑 `order()` 与 `parallel_groups()`。

## 4.4 已关闭的两项（`aea535e`、`3e6923b`）

**progress 节点独立重算（`3e6923b`）。** 组合适配器不再信任 U06 消费者返回值：
用相同已审阅输入重算，写入集或区间不一致即硬失败；并对比结算前后检查点文档，
拒绝「报告了效果却没推进检查点」。测试用调用计数证明重算确实执行，而不是被短路。

**并行检查点合并（`aea535e`）。** 原先是「并行组内检查点变更一律拒绝」——安全但过严：
两个推进不同项目的独立阶段无法并行。U06 编码本身给出合并律（记录带唯一
identity），现在按 identity 求并集：单侧独有的记录加入；同一 identity 出现分歧
则拒绝，绝不由顺序裁决。`checkpoint_scope` 是显式参数——`WorldDefinition` 没有
scope 字段，凭空推导会把检查点归属到错误存档，所以无 scope 的合并是契约错误。

**同时修掉一处我自己造成的真实损坏：** 我的编辑脚本匹配到过时快照，把模块写了
两遍（717 行、两份 `compose_states`）。Python 静默绑定后一份旧定义，这正是
`checkpoint_scope` 看似被忽略的原因。现已恢复单一函数定义。

## 4.3 U11 / U12 已补的实际证据

**U11 依赖摘要（`ddd183a`）。** `ure_recipe_dependencies.py` 让缓存键绑定
schema/formula/world/permission 四个摘要；`DependencyCheckedCache.get` 一旦发现
差异就返回 `None` 并删除陈旧条目。`admit_answer_for_context` 是真正的检查点：
即使缓存命中，也必须重新准入当前 payload，所以有效缓存无法洗白被篡改的提议。
23 项测试覆盖四个维度各自失效、组合失效、承诺稳定性、有界淘汰、伪造操作在有
热缓存时仍被拒、叙述在任何依赖工作之前被拒。

**U12 生命周期（`6aba4fa`）。** 5 项真实 HTTP 测试：原子提交后重载逐字节一致；
第二回合**沿用同一检查点身份**（witness 6→12、attempt id 变化、last_end_minute
前进）；每次回合后仓库状态与提交状态一致；删除会话会清理结算；新存档没有
检查点文档且遗留值为 0，所以遗留路径永远不会拿到伪造检查点。

**U12 NPL-1.0 兼容（`6b4a48f`）。** 此前 grep 不到任何同时触及
`npl_capability_registry` 与 `ure_composition` 的测试，所以这是真实缺口。
3 项测试：真实 NPL 分发先落账（grain 2→1、能力记录、事件），URE2 配方随后在
该状态上只写自己声明的属性（skill 40→90），NPL 余额/记录/事件数量均不变；
声明 `grain` 却写 `skill` 的节点仍被判未声明；含两类效果的 WorldState 往返不变。

## 4.2 真实 saved turn（`bbdf349` 之后新增）

`tests/test_ure_composition_saved_turn.py` 走真实 `POST /api/sessions/{id}/turns`：

1. 已审阅 Progress Work 动作 → F2 准入 → F3 提交 → `schema_version` 为当前值
2. 输出 6、输入扣至 88、`turn_index == 1`（真实结算，不是桩）
3. U06 检查点文档随同一原子快照落盘，`progress_witness == 6`，
   `last_end_minute` 等于世界绝对分钟
4. `get_session` 读回的状态与提交结果逐字节相同（无旁路表）
5. 同一 `request_id` 重放返回 409，状态与回合数不变
6. 该动作未触发任何 provider 调用

**待架构师明确：**上述第 4 节的"三求解器同一次 turn"是否仍是 U10 的验收硬要求。
当前 `action_executor` 单次动作只分派一个规则；要在一个请求内串起 U05+U08+U09，
需要一个 `ReviewedCompositionActionRule` 挂到已审阅配置上，并用真实 F5 审阅
绑定 contest 节点。这需要架构师确认挂载方式（配置位置、审阅对象、失败策略）。

## 4.1 本批又发现并修复的两处真实缺陷

**`action_executor.py:427` 重复计费。** 组合路径的 `consumed_minutes` 用
`sum(max(node.minutes * node.repeat for nid in group) for group in groups)` 独立重算，
既假设组内分钟恒定，又无视 instant / shared_interval / 分支跳过。现在直接取
`composed.result.elapsed_minutes`，执行器成为唯一计时权威。

**`ure_composition_rule.py::settle_composition` 丢参数。** 它调用 `compose_states`
时既没传 `world` 也没传 `branches`，所以 U05/U06 节点一旦进入真实执行路径必然失败。
现在接受并向下传递 `world` 与 `failure_policy`，`prepare_plan` 也支持 `branches`
并在执行前完成时间模型与分支可判定性校验；`CompositionStage` 补上
`time_mode` / `interval_source_node_id`。

## 5. 请下发的裁定

1. 分支求值时机与"pending 非空即拒绝"是否符合 ADR-015 第三节？
2. 检查点并行冲突：拒绝 还是 必须实现合并？
3. progress 适配器是否必须补独立 commit 重算？
4. 真实 saved turn 的验收口径：一个 `saved_turn` HTTP 调用内完成三求解器，还是允许同一事务内的多次内部分派？
