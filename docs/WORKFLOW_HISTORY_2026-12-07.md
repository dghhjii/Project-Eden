# 历史开发规程归档 — 2026-12-07

> SUPERSEDED：以下是原始历史执行规则和 U10 交接快照，仅供追溯，不是当前命令。现行规则以 [统一开发入口](../DEVELOPMENT_ENTRY.md) 为准。保留原文与历史 Git 证据，不追溯重验。

## 原总方案 §0.11–§0.16

### 0.11 模块化开发批次与验收策略（2026-12-02；按 §0.13 明确完整功能批次）

用户明确要求以完整功能批次取代“每个微小任务单独 PR → 每项全量 CI → 合并 → 另开纯文档 PR”的细粒度循环。默认正式验收单位是**完整、有意义的功能模块或阶段**，不是单个小任务、测试文件、提交或临时分支。该策略不改变产品目标、架构边界、阶段顺序、功能矩阵或必要质量门槛。

- **批次划分：** 将同一模块内相关小任务集中为一个完整模块批次。典型批次包括 U05 整体、U06 整体、U07 整体；URE 2.0 在 U01–U12 必需功能全部集成后进行一次整体阶段验收，NPL 2.0 在 N01–N15 必需功能全部集成后进行一次整体阶段验收。其他阶段和后续功能同样按完整模块/阶段划分。每个完整模块批次使用一个集成分支和一个正式 PR，不为每个微任务另开正式 PR。
- **任务级并行开发：** 五个窗口可以把模块拆成小任务并行实施。每个小任务仍须完成针对性回归测试、代码/接口自检、唯一文件所有权核对、精确提交 SHA 和简短交接；但小任务本身不单独触发正式非作者审查、完整 API/Web/Windows CI、合并或阶段验收。任务可使用隔离分支或批次分支上的连续提交；由批次负责人汇总精确提交进入模块集成候选。
- **批次级正式验收：** 完整模块达到其预先定义的功能矩阵和真实消费者验收边界后，才进行一次完整非作者代码审查、精确最终 Head 的 Branch/PR API、Web、Windows CI 和必要兼容性验证。所有既有门槛通过后合并，并验证独立 Main CI。URE 2.0、NPL 2.0 还各自保留一次整体阶段矩阵核验和最终集成树验收；不得把模块内每个微任务重复当成阶段验收。
- **CI 使用：** 尽可能累计提交并在有意义的批次检查点推送。不得为每个微任务手动启动完整三平台 CI，不重复运行未变化 SHA 的 CI。仓库现有自动 CI 触发机制不得被禁用或绕过；中间提交意外触发的自动运行仅作开发反馈，不代替也不增加一套正式批次验收。
- **文档交付：** 同批次必要的契约、状态、路线图和交接说明尽量随实现一起提交；完整证据在 PROJECT_STATUS 记录一次，ROADMAP 和专项文档引用，不复制多份完整日志。只有独立跨模块决策或确有独立审查价值的提案才单独开文档 PR。
- **风险例外：** 数据库迁移、安全/隐私/权限边界、核心架构变更和高风险状态结算，若风险可能传播或阻塞其他模块，仍须在开发期间进行范围受限的独立风险审查；该例外不自动要求每个小任务执行完整三平台 CI 或正式合并。
- **防并发覆盖：** 每次写入前刷新 main、开放 PR 和目标分支 head。若其他会话已推进分支，先审查并协调，不覆盖其提交。不得直接向 main 推送功能实现。
- **范围纪律：** 优先修复可复现缺陷、真实消费者缺失和当前阶段退出阻塞；不重做已验收能力，也不为理论完美无限扩展抽象或测试矩阵。

该策略是开发组织方式调整；历史顺序和后续阶段顺序以本文件最新决定为准，不授权真实存档或真实 provider 工作。

### 0.12 全项目依赖驱动滚动并行（2026-12-03，用户明确升级）

本决定取代仅在当前单一正式阶段内滚动的旧限制；保留 §0.11 的完整功能批次策略、产品范围和全部功能及工程验收门槛。默认五个 ChatGPT 聊天模式窗口：A 唯一协调、集成、管理文档与共享 CI 写入者；B/C/D/E 动态领取全项目依赖就绪的独立小任务。每个任务/分支/文件集合只允许一名写入者，明确移交后方能更换；独立批次审查者非作者。开发窗口不得因某个小任务等待审查或 CI 而整体停工。

Ready 仅表示该小任务真实前置和接口已满足；登记正式合同、实际或待接线消费者（明确区分）、文件目录所有权、精确 base/head SHA、任务分支或所属批次、针对性测试、阻塞及恢复条件。完整模块批次的集成 PR、正式审查者和完整 CI 安排在批次层登记，不要求每个小任务都建立 PR/正式审查/完整 CI。数据库、安全、隐私、权限、核心架构和高风险状态结算等风险项，可登记范围受限的提前独立风险审查。

失败或缺少前置只暂停受影响任务及真实依赖后继，指定唯一负责人；其他不冲突任务继续。不得擅改未冻结公共接口、以临时接口冒充生产接口、复制既有能力或把独立求解器当实际玩法。模块内独立正式契约可按专项计划固定，真实接线仍需对应依赖及完整证据。

**开发执行与正式验收分离：** F8 已正式退出，URE 2.0 与 NPL 2.0 允许依赖就绪的独立小任务并行；NPL 的 URE 依赖消费者仍需对应真实冻结接口。后续正式阶段中已有冻结接口、依赖满足的独立前置工作可以开展，但不得提前宣布正式阶段进入、完成或缩减矩阵。URE2、NPL2 各自完整正式验收后才能进入 F9；F9、F11（含立绘）、F10 最后真实模型的正式门槛不变。禁止真实用户存档和提前调用真实游戏 provider，保持 Chat 模式和 fake/mock。

唯一协调文档沿用 [URE_2_PARALLEL_COORDINATION.md](URE_2_PARALLEL_COORDINATION.md)，实时所有权及证据以 [#268 协调记录](https://github.com/dghhjii/Project-Eden/pull/268) 为准，PROJECT_STATUS 为正式状态入口。A 按依赖集成精确提交到完整模块批次；保留完整模块批次及整体阶段的 Branch/PR/Ready（适用时）API/Web/Windows 和独立 Main CI、风险审查、真实消费者与兼容验收要求。小任务的源码冻结和针对性测试不等于正式模块验收；子分支绿灯不等于阶段退出。

### 0.13 全项目完整功能批次统一验收（2026-12-03，用户最新明确决定）

本节是用户最新明确决定，进一步固定 §0.11–§0.12 的验收粒度；若历史协调表、旧任务提示或既有工作习惯要求每个微任务分别进行正式审查、完整 CI 或合并，以本节为准。

- **U05：** 所有已登记的 U05 功能任务、必要真实消费者和模块验收矩阵完成并汇入同一个 U05 集成候选后，统一进行一次正式审查和完整批次 CI，再按正常门槛合并。
- **U06：** U06 完整模块实现和必要消费者完成后，统一进行一次正式模块验收。
- **U07：** U07 完整模块实现和必要消费者完成后，统一进行一次正式模块验收。
- **URE 2.0：** U01–U12 必需功能完成并整合后，统一进行一次整体阶段验收；模块内部的小任务不各自重复进行完整阶段审查。
- **NPL 2.0：** N01–N15 必需功能完成并整合后，统一进行一次整体阶段验收。
- **所有其他阶段和未来模块：** 同样遵循“任务级开发、批次级正式验收”。模块/阶段验收边界须在批次开始时明确，不能为了减少审查而缩小正式功能范围。
- **小任务交付：** 只要求针对性测试、代码/接口自检、精确 SHA、文件所有权和交接证据；不单独开正式 PR、不单独安排完整非作者审查、不单独启动完整三平台 CI、不单独合并。
- **必要例外：** 数据库迁移、安全/隐私/权限、核心架构和高风险结算问题，仍可在批次完成前做必要的范围受限风险审查与针对性测试。此类审查不扩张为每个普通小任务的完整验收。
- **质量不降级：** 本决定只改变正式验收的组织粒度，不删除任何已确认的功能矩阵、真实消费者、兼容性、数据安全、独立审查或批次最终 CI 要求。已存在的子 PR、冻结 SHA 和证据继续保留并可作为批次输入，不因本决定要求关闭、重做或重复审查。
### 0.14 功能优先、80/20 资源分配与两小时止损（2026-12-04，用户最新明确决定）

本节是用户最新明确的项目执行政策，优先于 §0.11–§0.13、AGENTS、历史协调表及旧任务提示中与之冲突的“必须完成全部矩阵后才能继续”“困难功能持续修复 / 审查”等要求。项目目标是持续交付可玩的功能，不是把安全审查、流程治理或架构完美本身当成主要产出。

- **80/20 资源分配：** 项目主动工作量和 Token 预算至少 80% 用于功能设计、实现、独立可运行底层能力、接入真实游戏消费者、模块组合和可运行体验；测试、代码审查、安全验收、CI 协调、状态汇报及其他流程开销合计控制在 20% 以内。该比例按主动投入和 Token 消耗管理，不因被动等待 CI 而要求反复轮询或重复操作。
- **功能定义与优先级（不以 UI 为门槛）：** 功能按系统新增的可运行能力判断。玩家可见玩法，以及底层模拟 / 引擎、URE / NPL 数学内核、条件求值、规则执行、调度、状态结算、持久化、模块适配和模块组合，均属于正式功能开发；只要有明确边界、稳定 / 冻结的输入输出合同、唯一文件所有权及针对性合成测试或真实消费者验证，独立底层能力即使尚无 UI 也可以作为功能切片推进。UI 可见性不得成为功能资格或优先级门槛。未接入实际游戏消费者的独立能力，必须标明集成待完成，不得宣称已经接入端到端游戏流程。任务按新增可运行行为、真实依赖 / 关键路径、Ready 状态和两小时可交付性选择。优先采用简单、可运行、可替换的方案；不为抽象完整、理论覆盖或非关键边界无限扩展设计。底层依赖困难时，先做最小可用接口、确定性回退、简化规则或功能开关，继续推进其他独立功能。
- **两小时止损：** 每个独立功能 / 子项目最多投入两小时主动工程时间，涵盖分析、设计、编码、调试、针对性测试和必要修复。时间按同一功能跨窗口、分支、PR 和聊天累计，不得通过拆分任务、换负责人或重开 PR 重置计时。被动等待 CI / 外部工具不计入主动时间，但不得用反复轮询制造额外工作。
- **到时处理：** 两小时内仍不能解决的部分立即停止开发。保留已经完成且可用的功能、代码、测试和证据；未完成部分标记为 `PARTIAL / ABANDONED_REMAINDER`，不再自动安排修复或复审。不得把部分完成说成全部完成；不得为了清理而删除已经完成的成果。若未完成代码不能安全运行，将其隔离、关闭或留在未合并候选中，不影响已完成部分。
- **难点绕行：** 非关键困难功能允许缩小范围、采用简化实现、使用本地确定性回退、加功能开关或直接放弃。若某个难点是其他功能的依赖，优先提供受限回退 / 禁用该依赖路径；只暂停真正依赖它的部分，不得让无关功能停工。只有不可替代且会造成现有存档损坏、越权、隐私泄露或不可逆数据损失的风险，才允许暂停受影响路径；无法在时间盒内控制时应禁用该路径并继续其他开发。
- **验收与安全：** 普通功能采用一次简短的针对性测试和必要的代码 / 接口自检。只对真实、高影响风险（例如存档迁移 / 损坏、授权、隐私、不可逆写入、核心结算）做范围受限检查。不得为每个微任务重复完整非作者审查、全仓扫描、全量三平台 CI 或多轮安全审计；不重复运行未变化 SHA。保留仓库已有强制分支保护和合并必需 CI，不得绕过平台强制门槛。如果高风险可选功能在两小时内无法被合理约束，则简化或关闭该功能，而不是无限扩大审查。
- **矩阵与阶段状态：** URE2、NPL2 及其他功能矩阵继续用于说明目标、已实现项和缺口，但不再作为阻止无关功能继续开发的全量硬门槛。可以在某个功能 / 子项目止损后继续下一个独立功能；不得因此虚报该功能、模块或阶段已经完整验收。阶段状态应明确标注 COMPLETE、PARTIAL 或 ABANDONED，并保留证据。
- **U05 特别决定：** U05 按用户 2026-12-04 的明确决定停止推进，状态为 `ABANDONED / PARTIALLY RETAINED`。保留已经彻底完成且有证据的功能；冻结未完成部分；不再分配 U05 开发、测试补缺、审查或集成工作。既有分支和提交作为历史保留，不因停止开发而自动合并或删除。
- **汇报与 Token 节制：** 汇报只需说明新增功能、实际可用效果、最小验证证据和下一个功能。避免重复全仓扫描、重复读取未变化长文档、重复 CI 状态轮询、冗长审查报告和无实际产出的治理工作。

本节同时调整此前“完整矩阵完成后才能继续”的执行解释：完整验收仍决定能否如实宣称某个模块 / 阶段 COMPLETE，但不再阻止其他依赖独立的功能继续开发。

### 0.15 OpenCode 单执行代理与串行开发工作流（2026-12-04，用户明确决定）

本节为 2026-12-04 历史工作流；其有效原则由下方 §0.16 继承，分工及本地验收方式以 §0.16 为准。原本节取代 §0.11–§0.14 中关于五窗口并行、固定 80/20 比例、两小时硬止损、U05 永久停项和 GitHub CI 验收的旧执行规定。**本节只调整开发组织和验证 / 备份方式，不改变产品定位、正式阶段顺序、模块功能范围和数据安全要求。** 旧决定保留为历史记录，不再作为当前执行依据。

- **唯一执行代理：** OpenCode + DeepSeek 4.1 Flash 是唯一代码执行代理，负责读取本地项目、编写代码、运行本地测试、Git 管理、GitHub 备份、素材整理与接入。不得恢复 A/B/C/D/E 五窗口并行开发，不得让多个代理同时写入同一项目。
- **ChatGPT 架构权威：** ChatGPT 普通聊天窗口负责整体架构、复杂算法、数学模型、接口合同、跨模块依赖、技术任务书和最终代码审查；ChatGPT 对架构和技术合同拥有最终决定权。DeepSeek 负责按明确任务书实现，不得擅自重设计公共接口、数据合同或核心算法。
- **唯一允许的 ChatGPT 渠道：** 只使用 ChatGPT 普通聊天窗口。禁止 ChatGPT Work、Workbench、Codex 和 Codex 开发环境。OpenCode 可以通过已验证可用的浏览器操作与普通聊天窗口通信，但必须确认消息发送成功、回复完整。
- **聊天故障恢复：** 默认延续同一个架构聊天窗口。若连接中断、页面报错、上下文耗尽或无法可靠读写，先保存代码检查点并更新 ACTIVE_WORK.md，再新建一个 ChatGPT 普通聊天窗口。交接必须携带原功能 ID、范围、已批准架构、当前分支、Base / Head SHA、实际 diff、本地测试、未解决问题和下一步。换聊天窗口不重置任务、不重做成果、不改变冻结合同。
- **串行开发：** 一次只实施一个主要功能。当前功能完成必要实现、本地验证和 ChatGPT 最终审查后，再开始下一个主要功能。可以提前阅读后续资料，但不得并行写入多个主要功能，也不得在依赖未满足时创造临时生产接口。
- **取消两小时硬止损：** 不再设置单功能两小时上限，不因时间到期自动放弃功能。复杂功能可以持续开发。若同一修复路径连续两次有证据地失败，停止重复尝试，向 ChatGPT 提交真实日志并重新设计 / 简化方案；这不是自动放弃功能的规则。
- **80/20 改为软性原则：** 功能开发优先，不再规定固定 80% / 20% 比例。必要测试、审查和安全检查按真实复杂度与风险安排；禁止重复全仓扫描、重复审查未变化 SHA、无进展调试和没有行为增量的纯重构。
- **U05 恢复开发资格：** 原 URE2-U05 永久 ABANDONED 决定由用户新决定正式撤销。URE2 范围仍为 U01–U12，包含 U05。保留此前已完成成果、未完成代码、分支、PR、测试和失败记录；重新依据当前代码、真实消费者和依赖评估剩余工作。恢复资格不等于 U05 已完成，也不代表必须立即优先开发 U05。不得删除、覆盖或盲目重做旧成果。
- **本地验证：** 日常代码开发和验证在用户 Windows 本地项目目录 D:\BaiduNetdiskDownload\Project Eden 执行；OpenCode 首先核实实际 Git 工作树、依赖和测试命令。使用合成数据、临时数据库、fake / mock provider。测试结果必须来自实际本地命令和日志。
- **GitHub 角色：** GitHub 用于远程备份、版本历史、分支、提交和有意义的功能 PR，不作为日常验证门槛。不得手动触发或等待 GitHub Actions，不以 GitHub CI 绿灯作为功能验收条件；现有 Actions 可能自动运行，不为消除自动运行而擅自删除工作流。不得绕过分支保护、强制审批或平台权限；若平台强制检查阻止合并，保留已本地验证的分支并报告，不得降低保护。
- **检查点和恢复：** 每个有意义的代码切片创建本地 Git 检查点，重要修改前、上下文切换前和停止工作前保存；稳定检查点推送到功能分支。维护 ACTIVE_WORK.md 记录功能 ID、范围、分支、SHA、修改文件、已完成内容、测试、未解决问题和下一步。不得强制推送或覆盖未提交成果。
- **美术资产：** 使用 ChatGPT 普通聊天界面内实际可用的图像生成能力，受账户实际额度限制；不得假设免费额度无限，不得未经用户授权调用收费图像 API。ChatGPT 负责视觉设计与图像生成，OpenCode 负责保存、命名、清单、格式检查和游戏接入。若 OpenCode 无法从聊天界面取得生成文件，应请求用户提供文件，不得虚构下载或保存成功。
- **美术阶段：** F11 仍在 F9 之后、F10 之前。可以提前制定美术规范和保存待办，但不得打乱正式阶段顺序。
- **产品范围不变：** Eden 仍是故事优先、有限范围模拟的 AI 原生 2D Galgame。底层模拟、数学、规则、生产、政治、冲突、战争、运行时、持久化和适配器均可作为真实功能开发，但必须服务明确游戏行为和故事相关对象；本次执行制度不授权改成全世界宏观战略模拟器。
- **正式路线不变：** F8 → URE2（U01–U12，含 U05）→ NPL2（N01–N15）→ F9 → F11 → F10。F9 仍须 URE2 和 NPL2 分别完成正式验收；F11 正式验收先于 F10。F10 前继续使用 fake / mock provider，不使用真实玩家存档。


### 0.16 单普通聊天开发与完整功能 Windows 本地验收（2026-12-05，历史规则，已由 §0.17 覆盖）

本节覆盖 §0.11–§0.15 及其他文档中冲突的旧分工、GitHub CI、分片验收、重复独立审查和并行执行规定。保留既有历史验收证据、功能范围、真实依赖、安全边界和正式阶段顺序。

- 唯一开发者：同一个 ChatGPT 普通聊天承担架构、实际代码、修复及 GitHub 交付。禁止 Work/Workbench/Codex、创建或调用 Codex 开发任务、消耗 Codex 编码额度及多聊天并发写入。仅真实中断或上下文耗尽时保存 ACTIVE_WORK.md 后更换一个普通聊天。
- OpenCode 只负责在 Windows 本机对完整冻结候选进行只读同步、执行指定测试并回传真实证据。它不得修改、创建、删除或格式化任何项目源码、测试、文档、配置、迁移或资产；不得应用补丁、生成修复、改变依赖、提交、创建/移动分支或 PR、推送、合并或评论。允许的 Git 操作仅限获取精确候选并在隔离 detached worktree / 安全副本中运行验收。验收目录 D:\\BaiduNetdiskDownload\\Project Eden；先检查 origin、工作树、分支、HEAD 与用户未保存成果，禁止破坏性清理或覆盖。
- 一次完成一个完整功能。开发过程的子批次/小提交不单独正式验收；完成整个功能与真实消费者后，ChatGPT 交付分支、完整 SHA、修改文件、统一本机命令及成功标准。OpenCode 实际执行完整功能矩阵及必要集成回归，回传命令、退出码、通过/失败/跳过计数、失败日志。失败由同一聊天修复并提交新 SHA；本地验收通过才进入下一个既定功能。
- Windows 本地验收是唯一正式技术验证门槛。GitHub 仅交付、备份和版本追溯，不手动触发、不等待、不轮询、不依赖 Actions 或 PR/main CI 绿灯。现有自动工作流不擅自删除。平台强制合并门槛保留，若阻塞则记录 MERGE_BLOCKED 并保留本地 LOCAL_ACCEPTED 分支；不把平台合并状态混同于技术验收。
- 必要 pytest、Web typecheck/build、SQLite、保存恢复、权限和 Windows 集成/端到端测试按完整功能范围及实际脚本执行；不删原定功能矩阵、不降低数据安全。不重复执行未变化 SHA 或安排重复独立审查；使用合成数据、临时数据库、fake/mock provider，禁止真实小说、密钥和真实玩家存档。
- URE2-U10 是当前功能；不把 U11、NPL2、F9 或组织自治并入本次开发。旧功能和验收记录保留，路线 F8 → URE2 → NPL2 → F9 → F11 → F10 不变。未确认可用的自动调度不得声称启用。

详细执行见 [工作流](OPENCODE_WORKFLOW.md) 与 [工程规则](../AGENTS.md)。

---


## 原 AGENTS.md（统一入口建立前）

# Project Eden — Engineering Rules

**Current acceptance authority (2026-12-07):** [Master plan §0.17](docs/PROJECT_MASTER_PLAN.md) and [GitHub high-efficiency acceptance policy V1.0](docs/GITHUB_ACCEPTANCE_POLICY.md). These supersede all conflicting historical local-only, duplicate-CI and strict-wait rules. GitHub Actions is the formal gate; OpenCode is optional read-only local assistance. Policy adoption does not mean CI implementation is already complete.

## 1. Mandatory project continuity protocol

This repository is the long-term source of truth for Project Eden. Chat-window memory is not a substitute for repository documentation.

Before starting or resuming work, the single ordinary ChatGPT development chat and OpenCode (for optional read-only local assistance) must check the facts available to their respective tools:

1. Read the current snapshot in docs/PROJECT_STATUS.md and ACTIVE_WORK.md.
2. Read AGENTS.md, the relevant sections of docs/PROJECT_MASTER_PLAN.md and docs/ROADMAP.md, and only the contracts / subsystem documents needed for the current feature.
3. Verify the local repository, current branch, local HEAD, origin, uncommitted changes, unpushed commits, and the latest remote main SHA.
4. Inspect only the relevant source, consumers, tests, and existing feature branches / PRs.
5. Resume the single active feature under master plan §0.17; do not restart completed work or assume historical snapshots are current.

One ordinary ChatGPT chat is the sole developer and sole writer of all project source, tests, documentation, configuration, assets and Git commits. OpenCode is an optional read-only Windows-local diagnostic / supplemental runner, not a formal duplicate acceptance gate. It must not edit any project file, apply patches, change dependencies, create commits/branches/PRs, push or merge. Do not use the former A/B/C/D/E five-window parallel workflow or allow multiple development chats.

### Authority and change control

- PROJECT_MASTER_PLAN.md is authoritative for product scope, architecture principles, non-goals, and phase order.
- AGENTS.md and docs/OPENCODE_WORKFLOW.md define the current execution protocol.
- PROJECT_STATUS.md records formal project status; ACTIVE_WORK.md records the current resumable task.
- ROADMAP.md is the execution view of the master plan and cannot independently change priorities.
- Source code, local test results, Git history, and exact commit SHAs are implementation evidence. GitHub Actions provides formal acceptance evidence under §0.17.
- ChatGPT in one ordinary chat owns architecture, implementation, repair, and delivery. GitHub runs the formal acceptance matrix on a frozen candidate; OpenCode may assist read-only when necessary. No Codex task or coding quota may be used.
- If a new explicit user decision conflicts with historical documentation, preserve the historical record, update the authoritative plan and dependent workflow documents, and follow the latest user decision.
- Do not treat an assistant proposal, a historical chat summary, a mock, or a documentation statement as proof of implemented capability.
- Preserve the story-first product scope and formal phase order. A new workflow does not authorize an unapproved whole-world grand-strategy simulator.

### Authorized execution and acceptance

The single development chat implements and modifies the approved feature. Escalate genuinely unresolved product or contract decisions to the user. OpenCode may only synchronize an exact frozen SHA in an isolated detached worktree, run the supplied tests and return logs; it has no source, test, documentation, configuration, asset or Git write permission.

A complete feature is delivered for one unified GitHub scoped acceptance on an exact frozen SHA. Major stages receive one full baseline plus impact-based rechecks. Mark GITHUB_ACCEPTED only with actual valid evidence; historical LOCAL_ACCEPTED remains historical. No per-small-commit formal acceptance or mandatory duplicate review. A bottom-layer capability without a real downstream consumer must be labelled "底层功能已实现，集成待完成". Never claim a partial feature or phase is complete.

### End-of-session handoff — required

Before ending or switching a ChatGPT chat window, the development chat must update ACTIVE_WORK.md with:

- feature ID and scope;
- original start time (informational only; no fixed two-hour stop);
- current branch, base SHA, and head SHA;
- changed and uncommitted files;
- completed behavior;
- local tests run and exact results;
- ChatGPT architecture decisions and last review result;
- unresolved questions and next concrete action.

Keep the handoff concise and factual. Never claim a write, test, push, or review succeeded unless the tool result confirms it.

## 2. Product invariants

- Project Eden is a story-first, AI-native 2D Galgame for arbitrary novel / world settings.
- It is not a Crusader Kings-style whole-world or grand-strategy simulator.
- Simulate only story-relevant characters, locations, events, and groups.
- The same genre-neutral core must support fantasy, science fiction, modern, campus romance, survival, and mixed settings.
- The player can use both contextual choices and free-form actions.
- V1 presentation is premium and widescreen (16:9).
- Character artwork is static in V1. Do not add skeletal animation, Live2D, or video animation without a product decision.
- V1 has no voice or audio dependency.
- A playable demo must remain available without an API key.
- Formal visual asset completion (F11) precedes real model acceptance (F10), which is the last stage. No live provider validation until F11, including portrait acceptance, has formally passed.

## 3. Architecture boundaries

- WorldBible stores relatively stable world definitions and source provenance.
- WorldState is the single authoritative dynamic state for one save.
- Accepted events provide causal history and knowledge evidence; they are not a second conflicting source of truth.
- AI models propose actions and narrative; trusted backend code validates and applies all world-state changes.
- React owns navigation, forms, dialogue UI, choices, and accessibility.
- PixiJS owns the atmospheric 2D stage layer and future scene composition; it does not own story state.
- The API owns world compilation, story direction, prompt construction, rule/state execution, and model-provider integration.
- Provider credentials are backend-only environment variables. Never expose them through Vite variables, source files, fixtures, logs, or browser storage.
- Validate every model-produced object against Pydantic schemas and world-state rules before accepting it.
- Keep a deterministic local fallback so UI and game flow remain testable without a model provider.
- Do not create one LLM agent or one chat-model call per NPC by default.
- Use event-driven and bounded simulation; do not add an always-running whole-world scheduler.

## 4. Model roles and cost rules

- Local deterministic rules should resolve fully specified actions without a model.
- JEV is the intended low-cost structured decision and routing layer for eligible routine decisions; it does not generate dialogue or narration.
- DeepSeek is the higher-capability escalation and narrative model for complex, ambiguous, high-impact, or natural-language tasks.
- The historical 80%+ JEV share is a target for eligible structured decisions, not a measured result or a fixed share of all requests.
- Keep system prompts versioned and byte-stable between calls.
- Put invariant instructions first, stable world context second, and changing player state/action last.
- Bound recent history; do not resend the full transcript by default.
- Avoid timestamps, random IDs, or per-turn formatting changes inside cacheable prompt prefixes.
- Treat provider cache fields as optional telemetry. Do not claim a cache hit unless the provider reports it.
- Do not add undocumented cache-control parameters.
- Use mock providers through F11. Live provider validation is deferred to the last stage, F10, only after formal F11 acceptance.

## 5. Development order and scope discipline

Follow F0–F11 in `docs/PROJECT_MASTER_PLAN.md` and `docs/ROADMAP.md`. The current order is bottom-up:

- F0 architecture contracts;
- F1 generic domain/data kernel;
- F2 common action/rule kernel;
- F3 authoritative state/event/persistence runtime;
- F4 runtime coordination and mock decision routing;
- F5 world compiler and genre profiles;
- F6 character and bounded group systems;
- F7 story graph and narrative consistency (full formal exit required before URE);
- URE objective mathematical resolution (formal acceptance required before NPL);
- NPL narrative primitive library and bounded declarative Narrative DSL ([formal finite exit #265](https://github.com/dghhjii/Project-Eden/pull/265#issuecomment-7360320165); see [NPL finite plan](docs/NARRATIVE_PRIMITIVE_LIBRARY_PLAN.md));
- F8 player-facing game integration ([formal finite exit #266](https://github.com/dghhjii/Project-Eden/pull/266#issuecomment-7364637799); [F8 execution plan](docs/F8_PLAYER_INTEGRATION_PLAN.md));
- URE 2.0 mandatory expansion after formal F8 exit, [U01–U12 architecture and functional matrix](docs/URE_2_ARCHITECTURE.md);
- NPL 2.0 mandatory expansion follows URE 2.0 in the approved serial phase route, [N01–N15 architecture and functional matrix](docs/NPL_2_ARCHITECTURE.md);
- F9 cross-genre and long-run verification (blocked until both expansions formally exit);
- F11 visual system completion (including modular portrait acceptance);
- F10 real model acceptance (last; blocked until formal F11 acceptance).

Prioritize by newly executable system behavior, real dependencies / critical-path value, Ready status, and bounded deliverability—not by presentation layer. Player-visible gameplay and bottom-layer capabilities are equally eligible feature work. A backend or simulation engine, URE / NPL mathematical kernel, condition evaluator, rule engine, scheduler, state-settlement or persistence path, module adapter, or module combination counts as feature development when it adds explicit runnable behavior under a stable / frozen contract with focused synthetic or real-consumer proof. UI visibility is neither an eligibility requirement nor a priority gate. Distinguish a standalone tested capability from one wired into an actual gameplay consumer; mark integration pending until the real consumer is connected. Build only the minimum stable contract needed by the feature; if a lower-level dependency is difficult, use a simpler implementation, a bounded fallback, or a disabled / feature-flagged path and continue with unrelated work. Do not let architectural perfection or an optional contract gap block all feature development. Do not add abstractions without a concrete consumer, ownership boundary, and focused test. Preserve working code and old-save compatibility; do not rewrite the repository wholesale.

## 6. Single-chat development and GitHub formal acceptance

- One ordinary ChatGPT chat owns all project writes; no Work, Workbench or Codex. Deliver complete features with exact frozen SHA, branch, files, consumers, scoped matrix and pass criteria.
- Follow [G01–G10](docs/GITHUB_ACCEPTANCE_POLICY.md): targeted development checks; complete-feature scoped acceptance; major-stage full baseline; impact-based incremental rechecks with explicit evidence provenance.
- Use one controlled GitHub Actions entry, avoid duplicate push/PR runs, cache dependency inputs, dynamically shard large tests, isolate temporary DBs and aggregate results. Preserve mandatory branch protections and permissions. Report MERGE_BLOCKED separately.
- During GitHub acceptance, continue independent work on an explicit baseline; never bypass strong dependencies or formal phase gates. OpenCode is optional read-only local assistance only, not a duplicate gate.
- Verify remote base and head before writes; do not overwrite another writer. Feature code is not pushed directly to main. Never commit secrets, private novels, real player saves or generated binaries. Use fake/mock and temporary data only before approved F10 provider validation.
- CI implementation remains pending until actually changed and verified; do not falsely claim automation, test passes or speedup.

## 7. Quality gates

- Frontend changes must pass TypeScript typecheck and production build.
- Backend changes must pass pytest.
- Windows runtime / persistence changes must pass the relevant Windows integration checks.
- Add tests for prompt-prefix stability and cache-usage parsing when changing AI infrastructure.
- Add migration and old-save compatibility tests when changing WorldState or persistence schemas.
- Keep UI copy in Simplified Chinese unless the user requests otherwise; code identifiers and technical implementation docs remain in English.
- Mark mock behavior clearly; never present deterministic fallback as a live LLM response.
- Do not claim a cloud deployment is live; Eden is local-first and has no approved cloud game server.

## 8. Conflict-resolution checklist

Before implementing a task, verify:

1. Which F0–F11 phase owns it?
2. Are its prerequisite contracts stable?
3. Does it preserve genre neutrality and bounded story simulation?
4. Does it reuse the authoritative WorldState and common action lifecycle?
5. Does it avoid unnecessary NPCs, model calls, and macro-simulation?
6. What exact test proves completion?

If these cannot be answered, audit or clarify first; do not start coding.


## 9. Single-chat serial workflow and feature-first principle

- One primary feature is implemented at a time. Complete and submit the entire current feature for GitHub acceptance; independent follow-on work is allowed during CI, but formal stage gates and strong dependencies must be satisfied.
- Player-visible gameplay and hidden executable capabilities have equal feature eligibility. Bottom-layer simulation, URE / NPL mathematics, condition evaluation, rules, scheduling, state settlement, persistence, adapters, and module combinations count when they add real runnable behavior for a defined game purpose.
- Prefer actual feature progress and useful behavior. The 80/20 rule is a soft principle only: feature design and implementation take priority, but there is no fixed percentage cap on necessary testing or review.
- The two-hour hard stop is cancelled. There is no fixed maximum duration for a feature. Continue complex work while it is making meaningful progress. If two evidence-backed attempts at the same repair fail, stop repeating the same approach and ask ChatGPT for a redesigned or simplified solution; this is not an automatic feature-abandonment rule.
- URE2-U05 is restored to development eligibility. The former ABANDONED / PARTIALLY RETAINED decision is historical and superseded. Preserve all previous U05 code, branches, PRs, tests, and failure evidence; reassess the unfinished scope against current code and dependencies before implementation. Restoration does not mean U05 is complete or automatically the next task.
- Keep the formal route F8 → URE2 → NPL2 → F9 → F11 → F10. URE2 includes U01–U12, including U05; NPL2 includes N01–N15. F9 requires formal URE2 and NPL2 exits; F11 precedes F10. No live game provider or real player-save validation before the approved F10 gate.
- Use ChatGPT image generation available in the ordinary chat UI for original art, subject to the account's actual usage limits. Do not assume unlimited free quota and do not call paid image APIs without explicit user authorization. The single development chat is responsible for all project asset files and manifests; OpenCode may only inspect existing assets as part of read-only acceptance and may not save, rename, modify or integrate them.
- Keep the product story-first and bounded to story-relevant characters, places, events, and groups. Support relevant production, politics, conflict, and battle simulation without silently changing the approved product into a whole-world grand-strategy simulator.
- Maintain ACTIVE_WORK.md for recovery and ASSET_MANIFEST.md for generated assets when the repository does not already have an equivalent authoritative file.

## 10. ChatGPT chat-channel and recovery rules

- All ChatGPT architecture, coding, repair and review work must occur in the same ordinary ChatGPT chat window.
- If the current chat fails, disconnects, reaches its context limit, or cannot reliably send / read messages, save the local code and ACTIVE_WORK.md, then open a new ordinary ChatGPT chat window.
- Send the new chat the feature ID, scope, original start record, current branch and SHAs, exact diff or relevant code, tests, approved architecture decisions, review history, blockers, and next action.
- A new chat window is a continuity handoff, not a new project or a new feature. Do not reset the task, discard work, or redesign frozen contracts.
- Never switch to ChatGPT Work, Workbench, or Codex as a fallback.
- **CORE PRINCIPLE:** The single development chat must freeze each complete feature with full SHA, exact files, scoped acceptance commands and criteria; GitHub provides formal evidence. OpenCode is only optional read-only assistance. A SHA alone is not an acceptance result.
- If communication fails, try the existing ordinary chat or refresh it. Open a replacement ordinary chat only for an actual unrecoverable interruption, after preserving the handoff; never leave multiple writers active.
- **While a question is awaiting an architect ruling, only undisputed work is allowed**: fixing real defects, adding evidence, and adding refusal-style safeguards. Do not choose a disputed contract on the architect's behalf (audit semantics, authority source, product boundaries, which value is authoritative).



## 原 ACTIVE_WORK.md（U10 历史快照）

# Project Eden — ACTIVE_WORK

> **2026-12-07 当前执行规则：** [总方案 §0.17](docs/PROJECT_MASTER_PLAN.md) / [GitHub 验收规范](docs/GITHUB_ACCEPTANCE_POLICY.md)。GitHub 正式验收；OpenCode 仅按需只读辅助；按影响增量复验，独立工作可在 CI 期间推进。下方 U10 交接为历史快照，不代表当前实际开发候选；恢复时核对最新远端和当前开发聊天，不据此重开 U10。此次仅同步制度，不改变当前功能状态或候选。

**Status:** IN_DEVELOPMENT  
**Current feature ID:** URE2-U10 — Complete Composition Runtime  
**Sole development writer:** the current ordinary ChatGPT chat  
**Local acceptance runner:** OpenCode (read-only, only after a complete candidate)  
**Local project path:** `D:\\BaiduNetdiskDownload\\Project Eden`

## Current execution authority

- The current single ordinary ChatGPT chat owns architecture, all source/test/documentation edits, repairs, Git commits and GitHub delivery.
- OpenCode may only safely synchronize an explicitly frozen complete candidate, run the supplied Windows-local acceptance commands, and return original logs. It may not edit source, tests, docs, configs or assets; apply patches; change dependencies; commit; create/move branches or PRs; push; or merge.
- No ChatGPT Work, Workbench, Codex, Codex development tasks, Codex coding quota, delegated coding agent or parallel development chat.
- One complete feature at a time. URE2-U10 must finish its full agreed scope and local acceptance before another feature begins.
- GitHub Actions are not an acceptance gate. No manual dispatch, waiting or polling. GitHub is delivery and backup only.
- No five-minute monitoring or other scheduled automation is claimed as enabled.

## URE2-U10 remote handoff

- Active code branch: `feature/ure2-u10-chat-completion`.
- Last observed code-branch HEAD during this documentation update: `f78a09ccc48601b09c3903e8d273c4226b282b1a`. This is a development checkpoint, not a complete candidate and not locally accepted. Refresh exact remote HEAD before the next source write.
- Previous preserved source candidate: `487efc918cf44bf70fa4b712b2622d6d57c26ce1` on `feature/ure2-u10-complete-runtime`; do not treat it as the current or complete candidate.
- Current local acceptance has not been performed for the complete U10 feature. Do not ask OpenCode to accept intermediate SHAs.
- U10 scope includes nested composition runtime, six solver families, sequence/parallel/branch/bounded repeat semantics, shared and elapsed time, cumulative budgets, cross-turn pause/resume, cursor consistency, F5 review, F2/F3 settlement, saved and ephemeral consumers, audit receipts, rollback and old-save compatibility.

## User-reported local machine state (not independently verified by this chat)

- Local checkout branch: `backup/eden-local-work-20261205`.
- Local checkout HEAD: `3c8e23259ccd9b54c12904d65d9f8c02f89c8fc8`.
- Local worktree was reported clean.
- Separate acceptance branch: `acceptance/ure2-u10-487efc9` at `487efc918cf44bf70fa4b712b2622d6d57c26ce1`; no complete acceptance was run.
- User reported OpenCode has no active project process and the old Windows task EdenContinuousDev is disabled. OpenCode remains prohibited from development or file writes.

## Next action

Continue URE2-U10 in the current ordinary ChatGPT chat only. Complete the agreed feature scope, freeze one exact candidate, provide the full file list and comprehensive local acceptance commands, then wait for read-only OpenCode evidence. If local acceptance fails, repair only in the current chat and issue a new SHA.

## Update rules

Update this file only from the current ordinary ChatGPT development chat. Record actual facts and exact SHAs. Do not record secrets, credentials, real novels, real player saves or private user data.
