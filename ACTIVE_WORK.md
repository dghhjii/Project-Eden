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
- 唯一开发分支仍为 `npl3/custom-mechanisms-20261208`。已验证生产/测试冻结 SHA `44daa5b719ff0914dd6bb6a5e95456816fdcb2e9`，[CI 48076854452](https://github.com/dghhjii/Project-Eden/actions/runs/48076854452)，job 147514020632，checkout 与 git rev-parse 完全匹配，**154 passed / 0 failed / 1 warning / 8.51s**。历史高级切片151通过（48075890065）不累加。
- 新增 `npl3_advanced.py` 及 `test_npl3_advanced.py`：主动传送真实 F3 当前地点，仅允许已有、已探索、当前可进入地点；保留 N04 封闭限制；鉴定同地人物的姓名与外观、读取主体已知真实事件；普通无目标规则采用真实有效参数及成功/失败端点只读试算，不预测随机数、不执行生产或扣款；经过原子 bundle/F3 重算，包含临时与真实 SQLite 保存 API 的试算测试。尚非任意门/读心/完整未来预测的全部目标。
- 新增 `npl3_lineage.py` 及 `test_npl3_lineage.py`：已有原生人物间经审核亲子边，最多64条；直接子女/最多四代后代、身份去重、循环拒绝；逐边授权的属性读取与现有表达式聚合、效果和规则槽联通。测试实际子女周期成长、父母按子女总属性计算手动效果和被动行动参数加成、无权限拒绝及迁移一致性。不是动态出生、真正的父母角色基础属性永久继承或逐次实际修为增量自动反馈。
- 继续 NPL3-03（未完成、未正式退出）：原生动态 NPC/组织/群体目录及 F6/OAE 消费者、真实订单/履约/收款合同、动态亲子关系与接受成长增量反馈、私有空间/库存/访问/生产、生命与死亡/复活、有限实体恢复及完整一致快照回溯、授权隐藏心理/信息、URE v2/对抗等未登记参数槽及其他未覆盖真实消费者。不可用资产或资金发放代替真实业务结果，不以已有154条专项通过视为完成。保留全部原有 G04/G05/G06/G07 和 E01–E20。
- 04 自然语言配置/统一 UI/整体验收仍待03完成；仅定向检查，未执行 NPL3 全量、前端、Windows 或真实模型；未合并 main、未接入真实 provider/玩家存档。NPL3→OAE2→WCS→UI2→F10。

- 2026-12-08 用户允许在确有必要时新增最小通用系统；优先复用 F3/F4、URE/NPL、OAE。新增经审核常设购买合同、订单/预留货款/交付/取消及真实组织库存和资金结算，待专项验证。保留其余缺口，不提前退出。

- 订单切片冻结 `cfa79acc2a2e9fd61f3e97abc4cf0789dd714ba9`，GitHub CI [48078364237](https://github.com/dghhjii/Project-Eden/actions/runs/48078364237)，158 passed / 0 failed / 1 warning / 8.51s；员工数量动态公式、预留货款、实际商品转移、交付结算、取消退款、双 API 已专项验证。新增独占地点/独立库存/现有 URE 工作规则地点门禁，待新候选专项验证。私有地点当前须经世界审核预定义；不宣称动态空间创建、独立库存直接生产或完整 NPL3-03 退出。

- 私有空间冻结 `9c3a92c9476e77ac770d39c8a4bfc63539e5bf3f`，CI [48079222418](https://github.com/dghhjii/Project-Eden/actions/runs/48079222418)，161 passed / 0 failed / 1 warning / 8.82s。地点进出/库存守恒及真实 URE 生产地点门禁通过。后代成长增量反馈新增接受回执聚合、真实 F6 NPC 数学组合接入、去重及无递归；新候选待专项结果。
