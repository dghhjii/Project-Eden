# Project Eden — ACTIVE_WORK

## NPL3-01 — TARGETED_ACCEPTED / IMPLEMENTATION_COMPLETE（2026-12-08）
- OAE1 已正式退出 PR #319；合并基线 `42e8e131e66a2664e46ec0f6496eb6358470c9f8`，CI 48055226560：API 4975 passed / 0 failed / 3 skipped，Web/Windows 通过，已验收树与合并文件无差异。
- 唯一活动开发分支 `npl3/custom-mechanisms-20261208`；以实际远端 HEAD 为准。NPL3 §8 四项目规划保留（65/105/80/50，目标300，非实际进度或工时）。
- NPL3-01 源码/测试冻结 `24d83b3c4d748d3f3dfaf7896520ed29c8bcd797`，[定向 CI 48068817925](https://github.com/dghhjii/Project-Eden/actions/runs/48068817925)，job 147485871576，日志 checkout/git rev-parse 精确匹配；`python -m pytest tests/test_npl3_mechanism.py tests/test_oae_operations.py tests/test_ure2_u11_recipe_consumers.py -q -ra --durations=10`，**68 passed / 0 failed / 1 warning / 6.65s**。本次为内部完整项目定向检查，非 NPL3 整体全量、非发布验收。
- 历史：首批49通过（48060966349），后续56通过（48065879071）、64通过（48068359566）；中间聚合授权夹具、周期上限期望、测试括号错误均已修正，不累加测试数量，不把旧 SHA 结果当新 SHA 实测。
- 详见 [NPL3 §9 核心实现与退出边界](docs/NPL_3_ARCHITECTURE.md#9-npl3-01-实现封存2026-12-08)。

## NPL3-02 — BOUNDED_IMPLEMENTATION_COMPLETE / TARGETED_ACCEPTED（2026-12-08）
- 02 冻结的源码/测试 HEAD：`b63029a28fac96399be9dc06d19214ff9b967c3f`，唯一分支 `npl3/custom-mechanisms-20261208`。CI [48074518596](https://github.com/dghhjii/Project-Eden/actions/runs/48074518596)，job 147505828074，实际 checkout/git rev-parse 完全一致，**146 passed / 0 failed / 1 warning / 13.88s**。
- 定向矩阵：`tests/test_npl3_mechanism.py tests/test_npl3_effects.py tests/test_npl2_n03_social_information.py tests/test_objective_work.py tests/test_oae_operations.py tests/test_ure2_u11_recipe_consumers.py`；历史 121 passed（48073038615）、142 passed（48073885309）只属于各自 SHA，不累加。本次未执行后端全量、前端、Windows 或真实模型验收；Starlette/httpx 测试客户端弃用警告保留。
- G04：有限登记槽；加法、基点百分比、独立乘数、覆盖、上下限、优先级/互斥组；实际 F2/F3 普通成功率、正负数值效果、角色阈值、普通费用豁免、时间、URE v1 检定及工作/成长/生产参数投影。独立 F3 重算；U06 保留基础检查点身份，暂停/恢复不重写旧进度；拒绝未经登记的槽、受保护属性及专用动作旁路。百倍修炼实测消耗原有能源；生产倍率实测仍受资源约束。
- G05：同一 F3 脱离快照原子输入/输出、资源/属性增减/设置/复制/守恒转账，真实库存生成/消耗、经审核实体模板实例化及批量创建/复制/消耗（每步1–8）、唯一身份、所有权、临时能力与转赠独立意愿、已拥有能力门禁（含组合路径），沿用 F1/F3 持久化；复用现有社会/信息、任务/环境、约束/日程、物品生命周期、可选机会消费者。N03 接在默认消费者之前且保留 N08 所有权，真实 F6 行动不符则拒绝。机会开启不等同领取收益；尚未对全部适配器组合逐项完成端到端证据。
- G06：动态权重/资格、奖励池、保底、随机数量/基点倍率、URE ReplayIdentity 绑定实际保存/临时 scope、经验等级、等级条件、已有任务进度/任务奖励去重；无第二 RNG 或数据库。
- 已完成并验证的是**通用效果与规则修正的有界内核**，不能冒充全部 G04/G05/G06 需求或 20 场景整体验收。现有 WorldBible 的 NPC、组织是原生静态目录，批量资产不等于自主 NPC/真实组织；人才召唤、真实群体/组织实例化与 F6/OAE 消费者、订单/亲属/生命/空间等缺失底层、需要专用守恒/回放合同的 URE v2/对抗/其他未登记参数槽、未逐项端到端验证的任务和能力适配仍需处理。保留原有目标与 E01–E20，不以资产记录、资金发放或文本替代。按四包既定“03 高级能力与缺失消费者”承接这些实际业务接口和新增槽的最小适配；不是删除功能或声称已通过。02 不重做通用内核。

## NPL3-03 — IN_PROGRESS / PARTIAL_TARGETED_PASS（2026-12-08）
- 唯一开发分支 `npl3/custom-mechanisms-20261208`。最新冻结源码/测试 `fba77c1f93b08f46ae7a639418c85929502be279`，[CI 48082864051](https://github.com/dghhjii/Project-Eden/actions/runs/48082864051)，job 147535310253，checkout/git rev-parse 匹配：**177 passed / 0 failed / 1 warning / 10.06s**。专项非整体退出，历史数量不累加。
- 之前已验证：地点传送、普通规则只读试算、姓名/外观/已知事件查询、授权亲属及四代聚合；实际订单、客户预留货款、真实组织库存交付及收款退款；私有地点与独立库存；后代成长增量反馈（真实 NPC 数学组合、存档完整审计重放）。此前166通过（48080403279）。
- 生命（1c3c6fbf22fb6ce6386314b87eea1b7ccc8ee883，CI 48081437606，171通过）：审核主角现有有界生命账户，真实游戏时钟年龄与寿命，生命恢复、延寿、有限免除生命值归零导致死亡（不豁免寿尽）、死亡后普通回合/新机制阻止、预先授权的复活，临时/存档 API。不是通用 NPC 死亡、动态出生或永久无敌。
- 洞察（4d78f08c66ef889a434ff93d0874294d7c9ce55a，CI 48081816548，175通过）：审核目标及具体字段、实际同地、真实动机/秘密/已配置心理/活跃目标/已知事件/主观回忆读取，私有回执；不编造实时思想，不授予任意跨地全知。临时/存档 API 测试秘密读取。
- 运行时亲属确认（bf1164245083860f43ce8ff596d626a79ad95bba，CI 48082343774，176通过）：已存在人物间经审核的候选亲属边，绑定已知证据、手动确认、持久回执；继承和反馈动态更新，确认之前不追溯奖励，去重、迁移；不是实际生育或新人物创建。
- 私有库存自动生产（最新冻结，177通过）：审核周期/时长、原有 URE2 U07 确定性生产，实际储存原料消耗、独立库存产出与容量、周期游标、防重复及迁移。使用预定义私有地点/配方；不是动态地点生成。专项覆盖连续两个周期及物料守恒，不是完整保存 API 或全量验证。
- 用户明确允许必要时增加最小通用系统，但不新增平行引擎/数据库。下一动作仍为 NPL3-03：原生动态 NPC/组织/群体目录及 F6/OAE 消费者、真正动态出生/新人物、通用 NPC 生命状态、有限实体恢复及完整一致存档回溯、专用 URE v2/对抗参数槽、动态私有地点及剩余目标。不能以占位资产/文本代替真实消费者。保留 G01–G10、E01–E20。
- 未执行 NPL3 整体全量、前端、Windows、真实 provider 验收，未访问真实玩家存档，未合并 main。04 自然语言配置/统一 UI/整体验收仍待03完整。NPL3→OAE2→WCS→UI2→F10。

- 新增原生动态实体模板激活：独立运行时接受记录与不可变 WorldBible 的脱离投影、真实人物目标/属性/日程、组织成员/资金库存、地点、出生亲属边，接入 F3/F6/OAE；待专项验证。模板为唯一审核身份、一次性激活，不代表任意无界生成。

- 首轮原生激活冻结 `960bfb0ea4c964ea51b222a12203fe245a7477d0`，CI [48084026537](https://github.com/dghhjii/Project-Eden/actions/runs/48084026537)，180 passed / 0 failed / 1 warning / 9.92s。新人物/组织/地点原生账户、日程、亲子范围，实际 OAE 生产、双 API/存档验证通过。追加真实任务/计划/行动、动态私有地点及投影统一，待专项结果。

- 动态原生任务/计划/行动、动态私有地点冻结 `085634fd00bbe8eb362fc8b99f1a43e669c11e7e`，CI [48084628218](https://github.com/dghhjii/Project-Eden/actions/runs/48084628218)，182 passed / 0 failed / 1 warning / 10.35s。新增真实保存回溯锚点/单存档 SQLite 原子回溯/历史审计及请求墓碑，拒绝擦除真实 provider 使用，待专项验证。

- 存档回溯冻结 `6e9a8a00a4127c7f8102341e4dbbe7ee6dc6f51a`，CI [48085450577](https://github.com/dghhjii/Project-Eden/actions/runs/48085450577)，212 passed / 0 failed / 1 warning / 9.81s。SQLite v12 会话锚点/回溯、全快照/历史恢复、请求墓碑、备份恢复、迁移及 F11 回归；付费使用变化时拒绝回溯避免抹账。新增 NPC 通用生命、死亡门禁、授权复活及动态子女出生年龄，待专项验证。
