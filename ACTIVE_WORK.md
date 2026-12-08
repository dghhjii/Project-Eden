# Project Eden — ACTIVE_WORK

## NPL3-01 — IMPLEMENTING（2026-12-08）
- OAE 正式有界退出：PR #319 已合并，main `42e8e131e66a2664e46ec0f6496eb6358470c9f8`。精确 PR head `4302f9d6e78855873c4e228b4001124fb96468aa`，实际测试合并快照 `5851e69e122129e988018f052072d6065ce87670`，[CI 48055226560](https://github.com/dghhjii/Project-Eden/actions/runs/48055226560) API 4975 passed / 0 failed / 3 skipped / 81 warnings（799.19s），Web 类型检查、unit、review browser、真实后端 product flow、build、Windows 启动/备份恢复/去重通过。head→main 无文件差异，测试合并快照与实际 merge 共同基线 head、均无文件差异。main 自动触发 [48057729484](https://github.com/dghhjii/Project-Eden/actions/runs/48057729484)，当前运行中，不将其冒充已通过；不手动重复触发。既有3 skip为 opt-in U05 benchmark 1及 flag evidence 2。范围限制见 OAE §8/9；不宣称未实现的无界组织自治或真实 provider/费用。
- 唯一活动开发分支 `npl3/custom-mechanisms-20261208`，基线 `42e8e131e66a2664e46ec0f6496eb6358470c9f8`；核对实际远端 HEAD 后继续，不重做 OAE。
- NPL3 冻结设计见 docs/NPL_3_ARCHITECTURE.md。阶段1 G01 机制定义、G02 授权查询/有界表达式、G03 触发/调度；先审计现有 NPL2/URE2/F3/OAE真实消费者和持久化合同，复用已有结构，随后直接实现第一可运行切片（必要 G05 效果适配）。本批启动实际源码：首个审核机制实体、四类触发、受控整数表达式与真实现有属性增减，F3重算及持久游标。动态创建/编辑、完整查询表达式、周期追赶与事件回执参数化仍待开发；首批源码 e2d19a3329b60b84be21530e05e25c8efe8a09a0，[Run 48060966349](https://github.com/dghhjii/Project-Eden/actions/runs/48060966349) 49 passed / 0 failed。
- 用户要求整项功能完成后统一全量验收，开发中只做必要定向检查。禁止 Work/Codex、真实 provider、真实玩家存档；不开发预制金手指模板库。下一路线 NPL3→OAE2→WCS→UI2→F10。

- 2026-12-08 用户批准 [OAE 2.0 动态组织与权力演化](docs/OAE_2_ARCHITECTURE.md) 为 NPL3 后、WCS 前的轻量扩展。当前不改变 NPL3 阶段1；其 G01/G02/G03/G05/G09 复用契约须支持通用动态实体、关系、查询、可重复授权、生命周期和有界触发，避免后续双重建设。OAE2 D01–D05 消费者在 NPL3 正式退出后实施；不提前启动，不重复 OAE1 验收。

- 四项目执行规划见 NPL3 专项 §8（65/105/80/50，目标总300）；G01–G10 保留覆盖，当前只开发01，不启动下游。

- 第二批：`01db8c89f43dcab7fcb46d5a726fee34a848e2cc` 动态定义复用实体目录，明确玩家命令创建/修改/删除，版本、计数与删除墓碑持久化；`72b91dc3957b6dc1ab26a50bedf0bb13e2eb13e4` 扩展审核聚合查询、真实 F3 RuleActionAcceptance 匹配、定量批次；`0234bbaeae30256baf4d75faa340d2a1722c0c8e` 固定周期最多64个积压、每次最多8、暂停后不补发。[Run 48065454563](https://github.com/dghhjii/Project-Eden/actions/runs/48065454563) 54 passed / 1 failed，失败是测试期望11次而夹具总上限10次；实际50余额符合上限。本批将积压与总上限两项分别验证，未宣称最终通过。下一步扩展完整结构化动态授权、机制期限/可转移生命周期、事件数值来源及实际边界、查询筛选和合成多回合。仍未完成 NPL3-01，不进入02。
