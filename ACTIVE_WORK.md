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
- 唯一开发分支 `npl3/custom-mechanisms-20261208`。冻结源码及测试 SHA `28b03207a69789f48b1e94bcf119c3e313cca282`，[CI 48080403279](https://github.com/dghhjii/Project-Eden/actions/runs/48080403279)，job 147526569500，checkout/git rev-parse 匹配：**166 passed / 0 failed / 1 warning / 13.53s**。不是 NPL3 整体全量验收。
- 已完成专项：真实地点传送（已探索、开放）、同场姓名/外观鉴定、已知事件查询、普通规则只读试算、授权亲子边与四代聚合。之前154通过（48076854452）。
- 用户明确允许确有必要时增加最小通用系统，继续复用现有权威事务、时钟及求解器，不新增平行引擎或数据库。订单切片 `cfa79acc2a2e9fd61f3e97abc4cf0789dd714ba9`（CI 48078364237，158通过）：审核常设采购合同、现有 OAE 组织商品库存与 F2 组织资金账户、员工数量公式触发订单、实际买方预留货款、交货守恒、卖方收款、取消退款；临时/保存 API 通过。订单簿每合同64条、货量受实际库存及容量约束，资金须真实存在；不等于无上限外部订单或动态客户自主议价。
- 私有空间切片 `9c3a92c9476e77ac770d39c8a4bfc63539e5bf3f`（CI 48079222418，161通过）：审核独占既有地点、真实进入/返回、独立容量库存完整堆栈存取、防重复与普通旅行进入旁路、复用现有 URE 工作规则的实际地点门禁。地点须预定义；库存直接生产、动态创建与全面 UI 尚未实现。
- 后代成长反馈：真实已接受的普通规则增量、NPL3 非反馈正向账户结算、F6 NPC URE 数学组合实际正向增量；授权亲属范围、同回合聚合、有限因果源、确定性去重、禁止奖励递归。真实 F6 NPC URE 测试含临时/保存 API，子女技能+50、父母按50%永久+25，子女不扣减，保存组合审计完整重放。初候选 ac41544 CI 48080064077（165通过、1失败）暴露旧保存审计孤立求解输出比较与合法后置奖励冲突，已改为同一完整独立 F3 重放，保留原候选、游标及状态承诺检查；最终166通过。历史测试数量不累加。
- 下一动作仍为 NPL3-03：原生动态 NPC/组织/群体目录及 F6/OAE 消费者、动态出生/亲属关系、生命/死亡/复活、有限实体恢复及完整一致快照回溯、授权隐藏心理/信息、专用 URE v2/对抗参数槽、私有库存直接生产与其他未覆盖场景。不得以资产或叙事替代真实消费者，不以166项专项通过冒充完整退出。未跑全量、前端、Windows、真实 provider，未访问真实玩家存档，未合并 main。
- 04 自然语言配置/统一 UI/整体验收仍待03完成。NPL3→OAE2→WCS→UI2→F10。

- 新增生命切片：审核选定主角的真实生命账户与寿命、保护期、恢复、延寿、死亡后阻止普通回合/新机制、预先配置的原子复活。仅主角、仅显式审核世界；不宣称 NPC 死亡/生育/完整回溯。待专项结果。

- 生命切片冻结 `1c3c6fbf22fb6ce6386314b87eea1b7ccc8ee883`，CI [48081437606](https://github.com/dghhjii/Project-Eden/actions/runs/48081437606)，171 passed / 0 failed / 1 warning / 9.70s。新增按审核权限读取真实心理、秘密、目标、知情事件、回忆的洞察机制，待专项。

- 洞察切片冻结 `4d78f08c66ef889a434ff93d0874294d7c9ce55a`，CI [48081816548](https://github.com/dghhjii/Project-Eden/actions/runs/48081816548)，175 passed / 0 failed / 1 warning / 9.85s。新增已存在人物的审核亲属确认，须已知证据、显式执行、持久回执；更新继承/后代反馈范围且不追溯奖励。不是新生 NPC 实例化，待专项。

- 运行时审核亲属确认冻结 `bf1164245083860f43ce8ff596d626a79ad95bba`，CI [48082343774](https://github.com/dghhjii/Project-Eden/actions/runs/48082343774)，176 passed / 0 failed / 1 warning / 14.30s。新增私有库存实际生产适配：审核周期、储存时长、原料消耗、URE U07 真实计算、产出及容量，待专项。
