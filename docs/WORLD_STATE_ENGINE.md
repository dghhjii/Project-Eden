# 世界状态引擎、NPC 记忆与相关社会响应

> Current F3 status (2026-12-01): #137–#140 integrated; all exact PR and post-merge main API/Web/Windows CI passed. Latest verified code baseline `196b5dd5dc31dc5c512d4a519cb3340d1983feed` (#140, main CI 46588966256; 711 API passed). F3 exit not certified; remaining typed outcome and ownership/provenance audit. F11 documentation only. Authority correction: master plan §0.7 supersedes erroneous historical restriction.

> 更新时间：2026-12-01。  
> 当前数据库 schema：v5；当前 WorldState JSON schema：v13。  
> 本文描述当前代码能力和状态系统细节；产品 / 架构原则以 [PROJECT_MASTER_PLAN.md](PROJECT_MASTER_PLAN.md) 为准，当前任务以 [PROJECT_STATUS.md](PROJECT_STATUS.md) 为准。模型提议不等同于已发生事实。

## 1. 目标

WorldState 的作用是让玩家行动和剧情事件形成可追踪、可验证、可持久化的连续游戏状态。它服务于 Galgame 的人物和剧情，不负责模拟整个世界的所有人口与组织。

每个游戏存档只有一个权威动态状态：WorldState。状态存于 SQLite 的 game_sessions.world_state_json 中，随存档备份和恢复。

## 2. 当前状态结构

WorldState v13 当前包含：

- 回合和时间：turn_index、world_time、day_index、minute_of_day。
- 空间：current_location_id、explored_location_ids、npc_presence、npc_travel。
- 事件：events，包含回合、时间、地点、参与人物、知情人物、重要性、caused_by_event_ids，以及 actor_ref / target_refs / participant_refs / known_by_refs / location_ref / source_action_id。
- 人物记忆：npc_memories，绑定单个人物，并引用来源事件。
- 人物目标：npc_goals，按人物与 WorldBible 目标定义隔离。
- 人物计划：npc_plans，包含计划步骤、依赖关系、状态、地点和证据。
- 任务：tasks，包含负责人、目标关联、地点、进度、状态和相关事件。
- 玩家与 NPC 关系：relationships。
- NPC 对 NPC 的有方向关系：npc_relationships，分别记录 A 对 B 与 B 对 A 的熟悉、好感、信任、尊重和紧张。
- 组织状态：faction_states、faction_relations。
- 结构化社会判断：simulation_decisions。
- 物品与剧情标记：inventory、flags。
- 通用实体属性：entity_attributes。
- 模型用量与预算：model_usage、累计调用和估算费用、未计价调用、预算基线与预算支出。

这些字段是按需启用的状态能力，不意味着每个世界必须拥有势力、资源、任务、关系或所有 NPC 模拟层级。

## 3. 世界时间、地点与在场

- 世界时间以 day_index 和 minute_of_day 为确定性基础，并生成面向玩家的 world_time 标签。
- 玩家行动的时间成本由后端规则和行动类型决定，不能由自然语言叙事随意覆盖。
- NPC 日程用于解析特定世界时间下的人物位置和活动。
- 旅行记录覆盖日程位置；抵达事件由后端根据旅行时间确定性生成。
- 需要共同互动的 NPC 必须满足同一时刻、同一地点的在场校验。
- 日程跨越边界时可以产生低影响活动事件；事件知情名单根据事件发生时的位置和参与情况确定。
- 不在场人物不能参与现场行动，也不能仅凭剧情文本被加入目击者名单。

## 4. 事件、因果与知识边界

每个重要状态变化应尽可能对应一个 WorldEventRecord：

- 事件具有稳定 ID、发生回合和世界时间。
- 记录实际参与者、地点和知情人物。
- 通过 caused_by_event_ids 连接前因，形成有向因果链。
- NPC 记忆必须引用存在的来源事件。
- 记忆所属人物必须在来源事件的知情名单中。
- NPC 只能使用自己知道的事件作为计划、互动或行动依据。
- 不得把玩家、某个 NPC 或组织掌握的秘密自动广播给其他角色。

StateTransitionService（当前由 `state_engine.apply_state_delta` 兼容 facade 委派）对不符合条件的提议进行拒绝或过滤，并返回状态警告；不能因为模型生成了某段文字就把它写成事实。

对普通 `story_event` 提议，F3-C 第一切片（PR #80）进一步规定：有地点时，后端在状态转移后的事件时间解析人物日程 / 已接受旅行和主角权威当前位置；不在该地点的人物不能作为该事件参与者，知情名单由实际参与者和同地点目击者生成。模型提交的 `known_by_character_ids` 只用于检测并报告越权声明，不授予知识。无地点的非空间 / 远程事件只保留声明的参与者，不推断额外目击者。NPC 记忆仍只能归属于来源事件知情名单中的人物。该规则当前只收紧普通故事事件，不代表所有事件类型已完成统一接纳。

## 5. NPC 层级与模拟触发

CharacterProfile 使用 simulation_tier：

- core：核心人物，涉及主线、玩家和重大冲突的关键角色。
- supporting：次要但与当前事件、地点、人物或任务相关的角色。
- background：只需日程和简单确定性行为的背景人物。

缺少层级的旧人物默认 core，避免未确认人物自动进入低成本批处理。

NPC 模拟不是持续运行的后台世界进程。它由玩家回合、跨日或符合条件的重要事件触发，并且只处理有限数量的相关人物。背景居民不创建逐人代理，不按 NPC 总数线性增加模型调用。

## 6. JEV 社会模拟：当前代码能力

JEV 是可选的结构化决策模型，不负责自然语言对白或旁白。当前代码路径不止保存概率倾向，还包括：

- 批量评估 supporting NPC 的意图和候选行为。
- 对符合条件的 NPC 计划步骤提出开始执行建议。
- 使用人物本人知晓的新事件，提出计划步骤完成建议。
- 为同地点且满足共同证据条件的 NPC 提出交流或协作互动。
- 评估有方向的 NPC-NPC 关系变化。
- 对相关组织提出内部改革、动员、外交、贸易或情报等受限行动。
- 对简单、明确的玩家行动执行保守路由；不适用、歧义或低置信度行动升级到剧情处理路径。

JEV 的输出仍然只是候选提议。后端必须重新验证主体、目标、成员关系、在场、知识、事件、资源、行动上限和状态范围。通过验证后才形成真实事件和状态变化。

当前触发设计以跨日和重要事件为主，且有回合冷却；每个模拟周期最多 60 个结构化判断问题。每轮 NPC 自主行动、互动和组织行动均有独立数量上限。没有后台代理进程。

**真实 JEV 服务商调用尚未验收，JEV 默认关闭。** 主体框架阶段用测试替身和本地规则验证上述状态逻辑；真实 API、套餐权限、延迟、缓存和成本校准推迟到最后阶段。

## 7. 通用规则引擎与 WorldState 的关系

- WorldBible.mechanics 保存经过校验的 RulePackage 配置。
- WorldState.entity_attributes 保存人物 / 组织等实体的通用属性。
- StateEngine 从当前 WorldState 和可信在场信息构建临时 MechanicsState。
- 玩家 rule_actions 已接入现有状态更新流程，结算结果再映射回 WorldState。
- 规则行动事件、时间推进和其他状态更新复用当前存档事务。
- 不建立第二套持久化 MechanicsState。

当前只有玩家通用 rule_actions 完成接入；NPC 自主行动、NPC 互动和组织行动仍使用专门的提议结构与验证路径。下一阶段应建立共同的行动结算契约，逐步复用规则原语，而不是简单地把所有行为强行塞入一个结构。

## 8. 状态事务与并发

每次存档回合必须使用同一个 SQLite 事务提交：

- 当前剧情回合。
- 玩家行动历史。
- WorldState 快照。
- session_turns 回合记录。

写入使用预期回合数和事务锁，防止两个并发请求覆盖较新的存档。失败的事务不能留下部分状态。

模型请求失败、输出无效或规则校验拒绝时，系统应使用明确的回退或错误路径；不能把不完整状态写入存档。

## 9. 旧存档迁移

- SQLite 数据库 schema 当前为 v3。
- WorldState JSON schema 当前为 v13（v12 及更早存档通过幂等迁移升级）。
- 新字段优先通过 Pydantic 默认值和明确迁移策略兼容旧存档。
- 旧存档不得因为新增 NPC、关系、规则或用量字段而要求删除重建。
- 任何新增字段都必须加入旧版存档读取、保存、备份和恢复测试。

## 10. 当前边界与下一步

### 已有能力

- 世界时间、地点、日程和人物在场。
- 事件时间线、因果引用、知情人物和私人记忆。
- 人物目标、任务、计划、步骤依赖和跨地点旅行。
- 势力 / 组织成员、资源、关系和证据约束行动。
- NPC 互动和有方向的 NPC 关系演变。
- 通用实体属性和玩家行动规则结算。
- JEV 低频结构化决策代码路径。
- Token 用量账本和预算状态字段。

### 主体框架阶段待完善

1. 统一玩家、NPC、组织行动的通用结算契约。
2. 进一步限制重复行动、重复事件和无新证据的循环。
3. 让任务、目标、剧情标记与章节 / 故事线形成稳定关系。
4. 检查不同题材中哪些状态字段应为可选，避免强制出现“势力”或固定社会指标。
5. 完善人物层级、日程、在场、知识和记忆的一致性测试。
6. 进行多题材 10–20 回合以上的连续游戏压力测试。

### 明确暂不开发

- 全人口或全地图的后台持续模拟。
- 完整经济生产、供应链、财政和领土控制。
- 战术级战争、文明演化和大战略系统。
- 每个 NPC 单独调用聊天模型。
- 真实服务商成本和缓存验收（留到最后阶段）。

## F3-A: StateTransitionService migration seam

The F2.4-E gate completed with #75; exact-head 534 tests passed / 1 warning and post-merge API, Web, Windows passed. F3-A moves the existing deterministic state-acceptance implementation into `services/state_transition.py::StateTransitionService.apply_legacy_delta`, preserving the signature and tuple result of `state_engine.apply_state_delta` as a single-delegation compatibility facade. Shared helpers and constants retain their old import paths, initial-state construction and deterministic fallback remain in state_engine. This slice neither introduces a typed direct candidate-commit API nor changes existing accepted-event ownership, effect application, evidence eligibility, player/NPC compatibility, timing, memory, persistence, or schemas. The existing method body is mechanically identical after undoing indentation and name changes. PR #76 merged at `ab0c1ebaaf6db4045948bae5319b5c641d04361b`; post-merge main CI 46536751060 passed all API / Web / Windows jobs. The final typed transition command/result contract remains later work. WorldState is v13 and SQLite remains v3. F3-B follows with additive event-reference migration and trusted action binding; F3-C remains responsible for consolidated event acceptance and causal / knowledge scope.

## F3-B additive event-reference migration (PR #77)

F3-A #76 merged at `ab0c1ebaaf6db4045948bae5319b5c641d04361b`; main CI 46536751060 succeeded. The first F3-B slice upgrades the WorldState wire contract to v13 via the existing repository migration. WorldEventRecord gains typed actor, target, participant, knowledge and location references and optional source-action metadata. Existing character/location strings and cause IDs remain intact. Historical records project only representable IDs; roles and action IDs are not inferred. Old-schema unknown reference keys are ignored. v13 preserves non-character reference metadata, but character knowledge remains exclusively governed by the legacy fields; stale typed character projections are repaired on detached reads and written back via the existing migration flag. This is a compatibility storage slice, not F3-C event or knowledge acceptance. JEV no longer downgrades the version on executed simulation paths. Story prompt event serialization stays on the existing legacy field set. SQLite stays v3. Tests cover migration/replay/idempotence, future-event trust, persisted backup/restore and prompt compatibility. PR #77 merged at `7c3dd0bee16993b57bf33fbfb2cabd38481a50cf`; PR CI 46537842466 API 547 passed / 1 warning and Web / Windows passed; main CI 46538106916 all three jobs passed. The second F3-B slice is PR #78: bind actor / target / source action from trusted ActionRequest only after accepted candidate verification; cover NPC / faction / player / derived / legacy paths. PR #78 merged at `2e3df56f9d09c9982ac6f0291abe159ae510e45a`; exact head `8e266d1429aae081c04f298a3087725b32863034`. PR CI 46542419991 and post-merge main CI 46542738494 both passed API 552 / 1 warning, Web and Windows. F3-B is complete; F3-C remains the next separate stage.

## F3-B second slice — trusted event action references (PR #78, merged)

- Direct accepted-action event metadata is copied only from the backend-bound `ActionRequest`: `actor_ref`, the exact requested `target_refs`, and `source_action_id = request.action_id`. The helper is called only after ActionExecutor accepts the action and the facade validates the candidate snapshot. It is used for player RulePackage, faction, NPC interaction and NPC plan-step actions.
- The protagonist compatibility paths remain on their existing legacy settlement path. Their actor is the canonical protagonist or authoritative plan owner; targets come only from the validated co-present interaction target or the authoritative plan step. No synthetic `source_action_id` is assigned where no ActionRequest exists.
- A schedule event's actor is the WorldBible schedule owner. A travel arrival's actor comes from the backend-owned NPCTravelRecord; its source-action lineage is copied only from a matching typed departure event whose actor, created turn, and source-action/event ID match. No target is inferred for these derived events.
- Model-authored generic story events, opening events, and legacy v12 records do not gain actor / target / action identity from participant IDs, knowledge IDs, summaries or migration. Existing causal IDs, knowledge checks, memory / relationship effects, acceptance ordering, WorldState v13 and SQLite v3 remain unchanged. F3-C is not included.
- Tests cover typed NPC interaction, typed NPC plan travel and arrival lineage, player and faction roles / targets, protagonist compatibility, schedule derivation, and legacy / model-authored event non-promotion.

F3-B second slice merge: `2e3df56f9d09c9982ac6f0291abe159ae510e45a`. Next stage: F3-C unified event acceptance, causal-reference validation, knowledge-scope boundaries and post-acceptance side-effect guarantees; not started in this change.

## F3-C first slice — backend-authoritative story-event knowledge (PR #80, merged)

- The generic `WorldEventProposal.known_by_character_ids` field is no longer authoritative. Presence is resolved from the post-transition WorldState time, WorldBible schedules, accepted travel and the protagonist's authoritative current location.
- When a location is specified, declared participants are retained only if present at that location; the accepted knowledge set is those participants plus backend-verified co-located witnesses. Model-claimed knowledge outside this set is ignored with a warning. For locationless / non-spatial proposals, declared participants remain, but no extra witnesses are inferred.
- NPC memory proposals still require a trusted source event and a memory owner in the accepted event knowledge set. Tests cover absent participant filtering, no remote memory promotion and a real co-located witness receiving knowledge / memory.
- PR #80 merged at `bc2a3177deeff18a4a37fa66fd6f434047146511`; exact head `5dc65026fcc128ff90921152635306d3941f59a2`. PR workflow 46545629867 and same-head push workflow 46545616952 passed API 553 / 1 warning, Web and Windows. Post-merge main CI 46545958262 passed all three jobs with the same API result.
- This is only the first F3-C slice. It does not unify every event path, validate / repair the entire historical causal graph, redesign relationship side effects, provide whole-delta atomicity or add request-level idempotency. SQLite remains v3 and WorldState remains v13.

## F3-C second slice — world-time causal ordering (PR #82, merged)

- `_resolve_causal_event_ids` now requires a cause event's absolute world minute `(day_index - 1) * 1440 + minute_of_day` to be no later than the event being accepted, in addition to existing canonical source resolution, turn-trust and participant-knowledge checks.
- The cutoff is applied to NPC interactions, faction actions, generic story events, NPC travel departures and NPC plan actions. A strictly later source is filtered with a warning. Equal timestamps are intentionally allowed for opening-scene evidence and ordered same-turn proposal chains.
- Tests cover equal-time acceptance, one-minute-later same-day rejection and next-day rejection; existing cross-turn and same-invocation chain tests remain.
- PR #82 merged at `9ec2773165b25b3b750beee8168b282edc58afe2`; exact head `cd5c8657012a4d49e282af0565c31889962072dc`. PR / push CI 46547899803 / 46547846583 and post-merge main CI 46548237572 all passed API 556 / 1 warning, Web and Windows.
- This validates causal edges only. Non-causal side-effect evidence fields (memory / goal / task / plan / relationship `source_event_id`) still have their own validators and need a separate world-time audit. Historical duplicate IDs / cycles and whole-StateDelta atomicity remain open. SQLite stays v3; WorldState stays v13.

## F3-C third-slice sub-slice — NPC-NPC relationship evidence world-time eligibility (PR #84, merged)

- The NPC-NPC relationship side-effect validator already required a trusted event, `event_type == "npc_interaction"`, both characters in the event's participant list and knowledge set, and turn-based freshness. It did not require the source interaction's world timestamp to be no later than the current WorldState clock.
- PR #84 adds a local cutoff using absolute world minutes: `(source_event.day_index - 1) * 1440 + source_event.minute_of_day` must be no greater than the current post-transition state's corresponding absolute minute. Strictly future source interactions are rejected with a dedicated warning.
- This is a non-causal side-effect `source_event_id` check. It does not change `caused_by_event_ids`, `_resolve_causal_event_ids`, or any other side-effect validator. Existing directionality, participant, knowledge, event-type, turn and duplicate checks remain.
- Regression tests cover one-minute-earlier, equal, one-minute-later and next-day timestamps with both absent and pre-existing relationships (8 cases). Future evidence cannot create a relationship or change an existing trust score. PR / push CI 46550252069 / 46550221814 and post-merge main CI 46550529908 passed API 564 / 1 warning, Web and Windows.
- At the time of PR #84, NPC memory, goal, task and plan `source_event_id` paths still needed separate world-time audits. PR #86 has since completed NPC Memory, PR #89 NPC Goal, PR #91 Task, PR #93 Plan status updates and PR #95 Plan creation. The identified non-causal source-event time gates are complete; historical event-graph integrity and whole-delta atomicity remain. No WorldState v13 / SQLite v3 schema change.


## F3-C third-slice sub-slice — NPC Memory evidence world-time eligibility (PR #86, merged)

- The NPC Memory validator already checked source-event existence, trusted turn eligibility and owner membership in the event knowledge set. It did not compare the source event's world timestamp with the current post-transition WorldState clock.
- PR #86 adds a local absolute-world-minute cutoff to the NPC Memory side-effect path. A source strictly later than the current state is rejected before a memory is appended; earlier and equal-time sources remain accepted.
- Four parameterized regressions cover one-minute-earlier, equal, one-minute-later and next-day evidence. Each source has a valid historical turn and includes the memory owner in its knowledge set. Rejected proposals leave the memory collection unchanged, and the input snapshot remains unchanged.
- Exact-head PR CI 46553666215 and post-merge main CI 46553907477 passed API 568 / 1 warning, Web and Windows.
- This is separate from causal-reference eligibility and from PR #84's NPC-NPC relationship side-effect cutoff. It does not change Goal / Task / Plan validators, `_resolve_causal_event_ids`, WorldState v13 or SQLite v3. F3-C remains in progress.


## F3-C third-slice sub-slice — NPC Goal update evidence world-time eligibility (PR #89, merged)

- The NPC Goal update validator already resolved proposal source IDs to canonical events and required trusted turn evidence plus membership of the goal owner in the source event's knowledge set. It did not compare the source event's world timestamp with the current post-transition WorldState clock.
- PR #89 adds a local absolute-world-minute cutoff to `npc_goal_updates`: `(source_event.day_index - 1) * 1440 + source_event.minute_of_day` must be no greater than `(state.day_index - 1) * 1440 + state.minute_of_day`.
- Earlier and equal-time evidence remains accepted. One-minute-future and next-day evidence is rejected before the goal record is changed; the regression asserts the complete `npc_goals` collection remains unchanged on rejection.
- Exact PR head `f130b598b26ffc26cfedd8fbb0a58dc5d03caaa6`; base `7b357d03fbf6faa87c76165d3a7f8d16f0b98f7b`; merge/main SHA `944ecb5a7d49a0b52eceb13fb1d06c5e5ee1f47b`. PR CI 46555232155 and post-merge main CI 46555467875 passed API 572 / 1 warning, Web and Windows.
- This is a non-causal Goal side-effect check only. It does not modify Task / Plan, `_resolve_causal_event_ids`, NPC Memory or relationship time gates, WorldState v13 or SQLite v3. Next isolated audit: Task `task_updates`.


## F3-C third-slice sub-slice — NPC Task evidence world-time eligibility (PR #91, merged)

- The `task_updates` validator already resolved source IDs to canonical events, enforced trusted turn eligibility, and required every task owner to know the source event. It did not compare the event's world timestamp with the current post-transition WorldState clock.
- PR #91 adds a local absolute-world-minute cutoff: `(source_event.day_index - 1) * 1440 + source_event.minute_of_day` must be no greater than `(state.day_index - 1) * 1440 + state.minute_of_day`.
- The check runs before either task creation or existing-task mutation. Earlier and equal-time sources remain accepted; one-minute-future and next-day sources are rejected with no task side effect.
- Eight parameterized regressions cover offsets -1, 0, +1 and +1440 minutes, each for both task creation and existing-task update. The input snapshot remains unchanged.
- Exact PR head `11665e71ad667912cc81dcea88da9a8e5b21466f`; base `bdebe528eec5e9e943ed009a14ce31c5259e4230`; merge/main SHA `add73a8882d560b604e67104b5645edfd78e7e13`. PR CI 46556710116 and post-merge main CI 46556937953 passed API 580 / 1 warning, Web and Windows.
- This is a non-causal Task side-effect check only. It does not modify Plan status / creation, `_resolve_causal_event_ids`, NPC Memory / Goal / relationship checks, WorldState v13 or SQLite v3. Next isolated audit: NPC Plan status updates.


## F3-C third-slice sub-slice — NPC Plan status update evidence world-time eligibility (PR #93, merged)

- The `npc_plan_status_updates` validator already resolved source IDs to canonical events and required trusted turn evidence plus membership of the plan owner in the source event's knowledge set. It did not compare the source event's world timestamp with the current post-transition WorldState clock.
- PR #93 adds a local absolute-world-minute cutoff: `(source_event.day_index - 1) * 1440 + source_event.minute_of_day` must be no greater than `(state.day_index - 1) * 1440 + state.minute_of_day`.
- Earlier and equal-time evidence remains accepted. One-minute-future and next-day evidence is rejected before mutating plan status, reason, last event ID or updated turn; the complete `npc_plans` collection remains unchanged on rejection.
- Exact PR head `8e3ec184ad17b867ea9dd9a2b2635bca402fed6d`; base `4e6c8cea9c3aa6cfa5edd2671a2aa93ba148820e`; merge/main SHA `214f7cd42b1c4264e6289c6fa2bab20ff36f0a1f`. PR CI 46557966285 and post-merge main CI 46558187301 passed API 584 / 1 warning, Web and Windows.
- This is a non-causal Plan status update check only. It does not modify Plan creation, Task / Goal / Memory / relationship checks, `_resolve_causal_event_ids`, WorldState v13 or SQLite v3. Next isolated audit: Plan creation.


## F3-C third-slice sub-slice — NPC Plan creation evidence world-time eligibility (PR #95, merged)

- The `npc_plan_creations` validator already resolved source IDs to canonical events, enforced trusted turn eligibility, and required the plan owner to know the source event. It did not compare the event's world timestamp with the current post-transition WorldState clock.
- PR #95 adds a local absolute-world-minute cutoff: `(source_event.day_index - 1) * 1440 + source_event.minute_of_day` must be no greater than `(state.day_index - 1) * 1440 + state.minute_of_day`.
- The check runs before a new `NPCPlanRecord` is appended. Earlier and equal-time sources remain accepted; one-minute-future and next-day sources are rejected with no plan-creation side effect.
- Four parameterized regressions cover offsets -1, 0, +1 and +1440 minutes. Accepted evidence creates an active plan with the source event and current turn metadata; rejected evidence leaves the entire `npc_plans` collection unchanged.
- Exact PR head `96b06e3b4c8977b97ab084083bb1d11494ba43da`; base `72dd195797a9111cef02c62c927836db2d6be2c5`; merge/main SHA `15a20fdeb4a08782eb1ebe46aa6f6e07393d46c8`. PR CI 46558805233 and post-merge main CI 46559132948 passed API 588 / 1 warning, Web and Windows.
- This completes the duplicate historical event-ID uniqueness preflight at the StateTransition boundary (PR #98). Next F3-C audit: self-loops and multi-node cycles in the existing historical `caused_by_event_ids` graph; dangling references and whole-StateDelta atomicity remain separate.

## F3-C historical event ID uniqueness preflight (PR #98, merged)

- `WorldState.events` remains schema v13 and the event ID contract is enforced at the transition boundary rather than by a Pydantic / persistence migration. This preserves loading of existing snapshots while refusing to apply a turn to an ambiguous event history.
- PR #98 checks `current_state.events` before `migrate_world_state`, source-event indexing or any candidate-state mutation. If any historical `WorldEventRecord.id` occurs more than once, the service returns `current_state.model_copy(deep=True)` and the explicit duplicate-ID warning.
- The regression supplies two records with the same ID but conflicting summaries and knowledge scopes. A delta that would advance time, change location and create a memory is rejected with the complete returned snapshot unchanged; the input snapshot also remains unchanged.
- Exact PR head `f499e5635e160fd2baaf02dbbb4ec55cd76fbf2c`, base `c9c19d07e018d9a77f8e119dd4b7b80e574899b5`, merge/main `9b8e699245b69ebfc03a145683dbcc282d9489d0`; PR CI 46560475029 and post-merge main CI 46560640214 passed API 589 / 1 warning, Web and Windows.
- No changes to `WorldEventRecord` / `WorldState` schema validators, causal resolver semantics, WorldState v13 or SQLite v3. PR #97's evidence-only variant was closed as superseded.
- Historical self-loop and multi-node causal-cycle validation is complete in PR #100. Next isolated audit: verify that retained causal parents with an existing record are not later in absolute world time than their child events; dangling references and whole-StateDelta atomicity remain separate.

## F3-C historical causal-cycle preflight (PR #100, merged)

- PR #100 validates the existing historical event graph at the StateTransition boundary, after duplicate event-ID detection and before migration or candidate-state side effects.
- The DFS uses the unique event-ID index and follows only `caused_by_event_ids` that resolve to events retained in the same input snapshot. It rejects self-loops and multi-node cycles, returning an unchanged deep copy and a specific warning.
- Regression coverage includes self-loop, two-node and three-node cycles and an acyclic historical chain. Rejected deltas do not change location or time; the original input and returned snapshot remain unchanged.
- Exact PR head `4b8936592f4dbfaf4f7010a16b8a7856ee1621a5`, base `16855f07bae5780c7d4c545a6ac3461f1c0d9393`, merge/main `7723a344fbbade8c3323520effa9dc44cc4a00e1`; PR CI 46561949975 and post-merge main CI 46562141301 passed API 593 / 1 warning, Web and Windows.
- No schema / persistence changes; WorldState v13 and SQLite v3 remain unchanged. Dangling cause IDs are intentionally outside this slice.
- Historical causal-edge world-time ordering is complete in PR #102. F3-C event acceptance is complete; StateDelta remains per-proposal and persisted turns remain transactionally atomic. Next stage is F3-D1 request idempotency, pending approval of SQLite schema v3 → v4.

## F3-C retained historical causal-edge world-time ordering (PR #102, merged)

- PR #102 checks each retained historical `caused_by_event_ids` edge at the StateTransition boundary, after duplicate-ID and cycle checks and before migration / side effects.
- If both parent and child records exist, `(parent.day_index - 1) * 1440 + parent.minute_of_day` must be no greater than `(child.day_index - 1) * 1440 + child.minute_of_day`. Earlier and equal-time parents are accepted; strictly future parents reject the snapshot with an unchanged deep copy and a warning.
- Missing endpoints are ignored; no dangling-reference repair, history retention change or causal resolver modification. Parameterized offsets -1, 0, +1 and +1440 minutes cover the boundary.
- Exact PR head `b2d38f38dd3db0bf1d833efb5eb5457620dc6d71`, base `5932197cf8ad0c7c9451e3d538b4a3a37218ace0`, merge/main `90463d83333d5a61b0954c52873fed46f0fa28d3`; PR CI 46563148749 and main CI 46563370838 passed API 597 / 1 warning, Web and Windows.
- WorldState v13 / SQLite v3 remain unchanged. PR #82's resolver for new event causal references is untouched.

### StateDelta semantics

The current StateTransition contract is per-proposal acceptance, not all-or-nothing rejection of every proposal in a StateDelta. Invalid proposals produce warnings and are skipped; independent valid proposals may still apply. The existing `test_invalid_ids_and_uninformed_npc_memories_are_rejected` locks in this behavior. The service deep-copies the input snapshot, and the API's `append_turn` persistence transaction commits StoryTurn, history, turn_count, WorldState and session_turns atomically. A global rollback policy would require a separate architecture decision.

### Next stage — F3-D1 request idempotency

The Draft PR #48 blueprint proposes SQLite v3 → v4 migration for nullable `request_id` / `request_hash` and a unique `(session_id, request_id)` index. This migration is not yet approved; do not implement until the user explicitly confirms the schema change.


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
