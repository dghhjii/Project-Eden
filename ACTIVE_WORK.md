# Project Eden — ACTIVE_WORK

## NPL3-01 — TARGETED_ACCEPTED / IMPLEMENTATION_COMPLETE（2026-12-08）
- OAE1 已正式退出 PR #319；合并基线 `42e8e131e66a2664e46ec0f6496eb6358470c9f8`，CI 48055226560：API 4975 passed / 0 failed / 3 skipped，Web/Windows 通过，已验收树与合并文件无差异。
- 唯一活动开发分支 `npl3/custom-mechanisms-20261208`；以实际远端 HEAD 为准。NPL3 §8 四项目规划保留（65/105/80/50，目标300，非实际进度或工时）。
- NPL3-01 源码/测试冻结 `24d83b3c4d748d3f3dfaf7896520ed29c8bcd797`，[定向 CI 48068817925](https://github.com/dghhjii/Project-Eden/actions/runs/48068817925)，job 147485871576，日志 checkout/git rev-parse 精确匹配；`python -m pytest tests/test_npl3_mechanism.py tests/test_oae_operations.py tests/test_ure2_u11_recipe_consumers.py -q -ra --durations=10`，**68 passed / 0 failed / 1 warning / 6.65s**。本次为内部完整项目定向检查，非 NPL3 整体全量、非发布验收。
- 历史：首批49通过（48060966349），后续56通过（48065879071）、64通过（48068359566）；中间聚合授权夹具、周期上限期望、测试括号错误均已修正，不累加测试数量，不把旧 SHA 结果当新 SHA 实测。
- 详见 [NPL3 §9 核心实现与退出边界](docs/NPL_3_ARCHITECTURE.md#9-npl3-01-实现封存2026-12-08)。

## 当前唯一开发任务：NPL3-02 — IMPLEMENTING
- G04/G05/G06：优先审计并复用真实 NPL2/URE2/F2/F3 消费者；将 NPL3 核心的配置、ScopeSelector、表达式、接受回执数值、调度及生命周期接入通用效果/规则参数，动态实体与关系、随机/奖励池/成长。先建立可运行纵切，再补最小缺失消费者。权限、单位、实际回执、守恒、原子性及不复制历史。禁止将机制参数直接绕过求解器，禁止虚假订单/修为/属性效果。
- 01 核心不重做；02 开发中，不声称已有 G04/G05/G06 完整能力。03（高级消费者）及04（AI配置、面板、整体验收）依次等待。NPL3 整体正式退出后才开始 OAE2。
- 用户要求 NPL3 四项目全部完成后才统一全量，开发只必要专项；禁止 Work/Codex、真实 provider、真实玩家存档、预制金手指模板库。NPL3→OAE2→WCS→UI2→F10。

- 已接入有界多输入输出效果、奖励池和经验游标；实体目录、真实规则参数消费者与专项测试仍待接入，暂不关闭02。
