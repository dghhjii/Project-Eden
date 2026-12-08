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
- 唯一开发分支 `npl3/custom-mechanisms-20261208`。最近已验收代码基线 `e70415c6143d70f6a56301c26788221f114fbe42`，[CI 48093012051](https://github.com/dghhjii/Project-Eden/actions/runs/48093012051)：**218 passed / 0 failed / 1 warning / 12.30s**，包含数据库迁移、备份/恢复、F11 回归及局部属性恢复；当前 HEAD 继续增加事件驱动生育，尚待新专项验收。不是 NPL3 整体全量验收，历史数字不累加。
- 前序已验证（177通过，CI 48082864051）：真实传送与试算、审核洞察/亲属确认、实际订单/交货/资金、私有库存/容量/URE U07 自动生产、真实子女成长反馈与完整审计重放、主角生命/复活。全部延续，不重复开发。
- 原生动态实体（960bfb0ea4c964ea51b222a12203fe245a7477d0，CI 48084026537，180通过）：经审核的有界一次性模板、原生人物/组织/地点身份，运行时接受记录绑定不可变 WorldBible 的脱离投影；实际属性、目标、日程、亲属边、组织成员/权限/库存和 URE 生产结算，临时/保存 API 及迁移。不是普通资产，也不是任意无界生成。
- F6/动态空间（085634fd00bbe8eb362fc8b99f1a43e669c11e7e，CI 48084628218，182通过）：真实新人物的审核任务、F6 自主计划与实际 F3 开始步骤；动态地点须先激活才能进入私有空间，普通旅行不能绕过；统一 F2/F3/F6/OAE/U11 投影。UI/所有跨模块消费者仍待整体集成验证。
- 完整单存档回溯（6e9a8a00a4127c7f8102341e4dbbe7ee6dc6f51a，CI 48085450577，212通过）：SQLite v12 有界审核策略与锚点、同一会话原子恢复 WorldState/时钟/历史/机制/审计记录，删除锚点后的已提交历史并保留请求 ID 墓碑、消耗回溯次数、恢复后失效旧 revision 选项、其他会话不变、备份/迁移验证。命令 `机制 <策略ID> 锚定` 与 `机制 <策略ID> 回溯`。仅 saved API；有 pending usage 或自锚点后技术用量账本变化时拒绝，以防擦除真实费用和伪造历史承诺；展示偏好独立于世界回溯，不宣称任意真实模型费用条件下可回溯。
- 通用生命（最新214通过）：主角及审核 NPC 的真实生命属性、统一时钟寿命、经审核控制者恢复/延寿/保护/复活，死者不出现在实际场景、不能普通行动、参与 F6 计划或组织工作；动态人物年龄从实际激活/出生分钟起算，经审核亲子边进入现有继承范围。测试普通规则真实致死、普通治疗拒绝、明确复活、动态出生年龄/迁移。未宣称已实现完整自然生育/妊娠演化，未对所有专用行动消费者进行全量验收。
- 用户明确允许必要时新增最小通用系统，仍禁止平行引擎/数据库。继续03：专用 URE v2/对抗参数槽与回放一致性、有限实体恢复（不重复资产/撤销他人交易）、真正事件驱动生育/自主动态实体生成（现有有界审核模板可激活）、回溯技术用量兼容、剩余未覆盖场景与消费者的必要修正。动态群体与组织自治进阶仍与 OAE2 共享底层，不能提前冒充 OAE2 完整退出。
- 未执行 NPL3 整体全量、前端、Windows、真实 provider 验收，未访问真实玩家存档，未合并 main。04 自然语言配置/统一 UI/整体验收仍待03完整。NPL3→OAE2→WCS→UI2→F10。

- 局部属性快照/一次性恢复：CI 48093012051，218 passed；复用 F3 WorldState.entity_states，无新表/数据库；只允许不承担成本、转账、生产、对抗计数或生命账户的有界个人属性；快照一次消费，验证来源/消费者回执，不回滚物品、资金、交易或其他角色。
- 事件驱动出生当前 HEAD `e4d2563d8a9d58b4f72bbe1206e39f90bac32b55`：复用 F3 RuleActionAcceptance 与 NPL3 spawn/lineage；仅在成功 rule_action、目标同地点且 family_consent=true 时生成；模板内每名子女绑定同一对父母，可一次多个子女；若父母配置生命档案，需存活且满18岁。出生事件保留源行动、双方父母和子女回执。妊娠/孕期时长/自然受孕概率仍未实现，专项待测。

- 事件驱动出生首轮 CI 48097921432：219 passed / 1 failed。真实 F3 事件的 source_action_id 绑定的是后端 ActionRequest.action_id，而不是事件 ID 或 rule_id；已改为保存并校验独立 source_action_id，同时保留 source_rule_id 与 mechanism id。修复版当前 SHA 3576fe0155d601c59872b7293998094d76a13425，待专项复验。

- 事件驱动出生首轮复验发现手动 spawn 路径的 source_action_id 未初始化，导致既有手动激活回归失败；事件出生本身的测试通过。已为手动路径显式设空值，保留事件路径的真实 ActionRequest 身份。新 SHA 待测。

- 最新事件出生复验 CI 48101200743：219 passed / 1 failed，根因是验证父母引用时将不可哈希 EntityRef 放入 set；已改为按列表逐项比较。此前直接候选/F3扩展目录/历史因果诊断均已执行，修复版待专项复验。
