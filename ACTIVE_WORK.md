# Project Eden — ACTIVE_WORK

## OAE — FULL_ACCEPTANCE_CANDIDATE（2026-12-08）
- 唯一开发分支 `oae/organization-autonomy-20261208`，main基线 `04cd351c243b86594fdead3c4643f70587018717`；核对时分支领先21提交、落后0。OAE-01/02/03有界功能已实现，不再重做。冻结产品与测试树 `8a92704958898ad8efdac6d7ceabb9bfd1cf1392`；本次仅封存文档，最终HEAD以远端核实为准。
- OAE-01 历史专项 `33e342dc6ec497d3a4be9c30bc1647b78b0f3967`，[48048000968](https://github.com/dghhjii/Project-Eden/actions/runs/48048000968)：33 passed；OAE-02 历史专项 `b1e3994e70735b5d3bd9c6ef9c323005984f1c11`，[48052594454](https://github.com/dghhjii/Project-Eden/actions/runs/48052594454)：93 passed。
- OAE-03及直接消费者最终专项 `8a92704958898ad8efdac6d7ceabb9bfd1cf1392`，[48054897048](https://github.com/dghhjii/Project-Eden/actions/runs/48054897048)：117 passed / 0 failed / 1 warning，7.31s。七个测试文件：test_oae_operations、test_oae_local_decision、test_oae_organization、test_npl2_n03_social_information、test_group_operation_handler、test_jev_simulation、test_ure2_u11_recipe_consumers。之前107/110仅历史证据。最新专项已覆盖四题材各两种实际HTTP路径、真实U07库存/损失、三天生产、事件容量、管理/审批和临时SQLite加载。
- 实现：F4/F2/F3 组织策略与真实贸易、N03同意及治理、URE角色本地顺序/并行配方，明确新目标才可预算化主模型fake提议；OA09–12以每日审核经营班次、唯一时钟、现任授权/聚合成员、失败损失、有限历史和玩家既有选项实现经营/反馈/汇报/干预。无额外权威账本、数据库、时钟或新UI。
- 边界：最多8个预审N03合同；组织新增/自由分裂等未支持，预定义组织间成员变更可表达有限演化；共享库存采用单班次U07生产与F2贸易，非任意共享资源URE图。F5配置须审核，WCS自动构筑未完成；未测真实provider/费用比例。详见OAE专项§8/9。
- 下一动作：在同一分支创建一个 OAE 整体 PR，唯一一次全量CI；核对PR精确head、merge树与API/Web/Windows实测。失败按影响增量修复/复验；通过并合并后才正式退出进入NPL3。禁止Work/Codex、真实provider和真实玩家存档。当前不得宣称OAE正式完成或启动下游。
