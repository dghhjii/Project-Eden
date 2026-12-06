# Project Eden — ACTIVE_WORK

> 唯一动态任务交接；现行规则见 [DEVELOPMENT_ENTRY.md](DEVELOPMENT_ENTRY.md)。U10 旧快照已归档，不是当前任务。

**观察日期：** 2026-12-07（GitHub 远端只读核验；当前开发聊天的本地未提交状态不可见）
**当前功能：** NPL2-N15 整体正式退出验收；候选已包含 N15-15 URE2/NPL 联合回滚。
**状态：** ACCEPTANCE_RUNNING / 未裁定正式退出（以最新实际证据刷新）
**当前写入者：** 原普通 ChatGPT 开发聊天的实际活动需接管前核实；本次仅 main 制度/交接文档写入，不改功能分支。
**main 文档基线（本次写入前）：** 073a34c6ff901798dead8278d643d7f5c08b66a6
**候选分支：** `feature/npl2-n15-15-ure2-joint-rollback-20261207`
**最近核验 HEAD：** `f5f666c459eb55dab4bac35d00644d0c77e5722d`
**候选基线：** N15-14 `a838acb76f337677877ac503e863e7e95662d1be`；实际父链核验见 GitHub，当前观察到 N15-15 测试、退出证据和设置端点环境隔离测试修复。
**CI：** [47716436021](https://github.com/dghhjii/Project-Eden/actions/runs/47716436021) 对应 f5f666c459eb55dab4bac35d00644d0c77e5722d；观察到 Windows launcher and save persistence: completed/success；Web typecheck and production build: completed/success；API tests: in_progress/pending。如 HEAD 更新或 run 已完成，须重新核对，不把本记录当实时结果。
**已知历史证据：** 候选树的 [U12 退出报告](https://github.com/dghhjii/Project-Eden/blob/f5f666c459eb55dab4bac35d00644d0c77e5722d/docs/URE_2_U12_EXECUTION.md) 记录用户转发的 411bfd3e3d397831febce97ab1c7ed2d14d90e5e LOCAL_ACCEPTED；无 main 合并或 GitHub 通过暗示。N15-14 本机报告为用户转发，N15-15 真实最终证据待核验。
**当前验收边界：** NPL2 已有 [N15 执行矩阵](https://github.com/dghhjii/Project-Eden/blob/f5f666c459eb55dab4bac35d00644d0c77e5722d/docs/NPL_2_N15_EXECUTION.md)，其中旧本机唯一验收措辞已由 main §0.17 替代；其功能矩阵、真实消费者与安全要求保留。
**剩余：** 核查最新 API job/必要退出矩阵与有效证据；失败按影响修复、定向复验；满足 NPL2 正式退出后，核对 URE2/NPL2 前置及实际集成树，再按 F9 → F11 → F10 继续。不要重做 N15 已证明子项，不盲目从旧 main 或 U10 起步。
**下一动作：** 获取最新 main 的入口与此文件、核对上述分支当前 HEAD 和正式验收 run；如已变更，以新事实补交接。确认实际开发写入者已移交后继续当前任务，避免重复启动 CI。CI 改造尚需根据实际配置实施，不能宣称已完成。

## 维护要求

仅唯一开发聊天维护。重要检查点、冻结候选、验收结果、切换聊天前更新：功能与范围、base/branch/HEAD、修改文件、实际已完成/剩余、冻结契约、实际测试和 CI 链接、阻塞、下一可执行动作。未知字段标 UNKNOWN；旧结果按 SHA 区分。不得写入秘密、真实存档或私人小说。
