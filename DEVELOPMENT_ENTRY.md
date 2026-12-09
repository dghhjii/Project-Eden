# Project Eden — 统一开发入口 V1.13

**生效：2026-12-09｜现行执行纲领｜适用于每次新普通 ChatGPT 开发聊天。**
用户五轮选择 C/C/C/C/C：统一纲领＋按需读取；现行规则集中、历史归档；分层架构地图＋能力索引；动态交接＋远端核验；重大决策才更新入口、进度分离。本文不是功能验收报告，也不固定当前 SHA。

## 1. 新聊天启动：先执行，不重做规划

仓库：[dghhjii/Project-Eden](https://github.com/dghhjii/Project-Eden)。先读取最新 main 的本文件和 [ACTIVE_WORK.md](ACTIVE_WORK.md)，不要从旧聊天复制一份过时规则。
1. 核对远端 main SHA、交接中的实际开发分支、HEAD、父提交、必要 diff 和相关 GitHub Actions/PR 结果。main 可能只是制度或旧代码基线，绝不能默认最新开发代码已合入 main。
2. 如交接过期、旧聊天中断，优先查看相关分支最近提交、工作流、实际模块交付证据；用精确 SHA 重建交接。不能凭分支名字推断完成，也不因旧任务记录重开已验收功能。若远端与本机/用户报告冲突，保留两者及来源，核实后决定。
3. 查 [PROJECT_STATUS.md](docs/PROJECT_STATUS.md) 当前正式证据；只读当前任务所需的专项契约、源码和测试。无需从头读取总方案、全部测试或历史日志。
4. 找到未完成的具体动作：正在开发则继续实现，验收运行中则读取必要结果并推进无强依赖工作，失败则修复真实缺陷，已通过则按退出条件放行并进入既定下一阶段。
5. 同一聊天直接完成实际代码修改、提交及必要验证。不要仅汇报计划、反复确认已冻结决定、重新设计项目或重新派发已完成任务。连接器不可用时明确阻塞及已核实事实，不声称已写入/运行；不得转 Work/Codex 或虚构结果。
6. 切换聊天仅用于真正中断或上下文耗尽：旧聊天先保存交接并停止写入；新聊天接管。若无法确认旧写入者停止，避免并发覆盖，先核对远端再接管。所有写入前核对目标 HEAD；不强推、不破坏用户工作树。功能代码通过独立分支及有意义的 PR 交付，不直接推 main。

## 2. 文档权威与冲突处理

| 文档 | 唯一职责 |
|---|---|
| DEVELOPMENT_ENTRY.md | 当前执行纲领、架构导航、启动恢复协议 |
| [总方案](docs/PROJECT_MASTER_PLAN.md) | 产品、架构原则、功能范围和正式阶段路线 |
| [验收规范 G01–G10](docs/GITHUB_ACCEPTANCE_POLICY.md) | 验收与 CI 技术执行细则 |
| [ACTIVE_WORK](ACTIVE_WORK.md) | 唯一动态任务、分支、候选、下一动作 |
| [PROJECT_STATUS](docs/PROJECT_STATUS.md) | 已完成能力、正式验收结论与证据 |
| [ROADMAP](docs/ROADMAP.md) | 执行路线与交付矩阵索引，不另定优先级 |
| [基础契约](docs/FOUNDATION_CONTRACTS.md) / 专项文档 | 对应技术边界、细节、风险和消费者 |
| [历史规程](docs/WORKFLOW_HISTORY_2026-12-07.md) / [历史决策](docs/PROJECT_HISTORY_AND_DECISIONS.md) | 只供追溯，不作现行命令 |

最新明确用户决定优先于旧文档，先登记并替换受影响的现行规则；具体事项服从其唯一权威文档。源码、测试、实际 CI、Git 历史决定实现事实；设计冻结、旧报告、助手建议或 green status 不等于新功能完成。遇到旧分支内的 §0.11–0.16、五窗口、本机唯一验收、重复 branch/PR/main CI、两小时止损等冲突要求，以最新 main 的入口及 §0.17 为准。旧技术约束仅在明确被替代的范围内失效。

## 3. 产品定位与硬边界

Eden 是 Windows 10/11 本机运行、浏览器访问的 AI 原生 2D Galgame；导入小说或原创世界，玩家以自由行动与上下文选项推进故事。支持古代、武侠、修仙、现代、校园、科幻等任意题材；以通用数学/规则和世界相对配置实现差异，不为每一题材硬编码整套逻辑。仅模拟故事相关的人物、地点、组织、资源和事件，不开发无边界全世界宏观战略模拟器。

V1 单用户、单机模块化单体；React + TypeScript + Vite 负责界面，PixiJS 负责2D舞台，FastAPI + Pydantic 负责后端，SQLite/本地文件负责持久化。16:9、简体中文 UI、静态立绘，无语音依赖、无云游戏服务器、无默认每 NPC 一个 LLM agent。无 API Key 仍可运行确定性 fallback/demo。

## 4. 分层架构与状态所有权

| 层/模块 | 职责与入口索引 |
|---|---|
| F0/F1 基础契约与领域 | 通用实体、组件、资源、规则数据、单位、版本与兼容。见 [基础契约](docs/FOUNDATION_CONTRACTS.md)、apps/api/app/domain、schemas.py、compat |
| F2 行动规则内核 | 类型化请求、条件、成本、权限、候选效果；action_executor.py，禁止候选直接写存档 |
| F3 状态与持久化 | state_transition.py、state_engine facade、repositories/sessions.py、database.py；原子接受、事件、幂等、迁移、恢复 |
| F4 回合协调与模型路由 | turn_coordinator.py、decision_router.py、main.py；统一临时/存档回合，预算、路由、社会模拟协调 |
| F5 世界构筑 | world_compiler.py、world_review.py、source_indexer.py；题材配置、来源证据、审核与创建 |
| F6 人物与有限组织 | actor_evidence.py、local_npc_planner.py；人格、目标、任务、计划、记忆、知识、权限和自治，不能强迫意图 |
| F7 剧情与导演 | story_graph.py、story_threads.py、story_results.py、prompt_builder.py；因果、机会、分支、线程、结局与叙事校正 |
| URE 客观推演 | 六类数学求解、属性、尺度、组合与可信回执；见 [URE2](docs/URE_2_ARCHITECTURE.md) |
| NPL 剧情原语 | 受限 typed DSL、组合、条件、持久演化、导演与配方；见 [NPL2](docs/NPL_2_ARCHITECTURE.md) |
| URS 通用权益与制度自治 | 权益来源、持有与分配、多层治理、跨组织委派，复用 OAE/AME/URE/NPL 与 F3；见 [URS](docs/URS_ARCHITECTURE.md) |
| F8/F11 玩家界面与演出 | apps/web/src/App.tsx、SceneStage.tsx；[F8](docs/F8_PLAYER_INTEGRATION_PLAN.md)、[场景](docs/SCENE_GRAPH.md)、[F11](docs/F11_V2_LIGHTWEIGHT_SCOPE.md) |

以上为职责导航，不断言每个候选功能已验收。文件路径按实际分支核验；[运行架构](docs/ARCHITECTURE.md) 为历史审计时点代码地图，不代表最新 schema 版本。

权威链：WorldBible 定义相对稳定世界/来源；WorldState 是单存档动态事实，接受事件属于其快照；模型、NPC 计划、导演、URE/NPL 只能提出候选，F2/F3 验证权限、守恒、时钟、因果和效果后接受，SQLite 事务提交。session_turns 是已提交回合历史，history_json 是有界派生缓存；runtime_metadata/usage ledger 与世界事实分离，旧字段保留兼容。单行动原子接受/拒绝，单回合状态、历史、计数、回执与元数据整体提交；拒绝/回滚/重试不产生重复成本、效果或时钟。保持已接受历史、角色知情范围和演员自主性，导演不能改写事实或凭空授予权限。临时与存档路径共享核心结算，存档额外负责事务和幂等。前端只展示权威 API，不自行编造世界状态。渐进重构，保留 facade、旧存档读取和备份恢复；DB 版本与 WorldState schema 版本分别核对。

## 5. URE / NPL 能力地图（目标契约，实测状态另查）

URE2 U01–U12：U01 数学协议（单位、精度、概率、约束和种子）；U02 属性/装备/尺度；U03 证据校准、群体与个体初始化；U04 检定；U05 对抗（个体/群体、装备、士气、组织、环境、资源）；U06 进度与跨回合项目；U07 多输入输出生产、质量和守恒；U08 多方分配及竞争；U09 有界状态演化；U10 序列/并行/分支/有界重复组合；U11 AI 结构化配方和缓存；U12 正式退出。数学在本地可信运行，模型不指定结算结果。U05 已恢复开发资格，旧 ABANDONED 决定失效。

NPL2 N01–N15：N01 typed 能力注册/分发；N02 资源/实体；N03 社会/信息；N04 环境/任务；N05 约束/调度；N06 typed DSL；N07 条件；N08 组合；N09 生命周期；N10 跨回合演化；N11 多事件关系；N12 自适应导演；N13 动态配方及重用；N14 全栈真实消费者；N15 正式退出。8类25项能力的精确定义见专项 §3，不将注册条目冒充启用或实测通过，不执行任意模型代码、无界循环或未授权状态写入。

本地确定性逻辑优先处理明确行动、规则与 NPC 决策；JEV 负责适用的低成本结构化判断、路由、配方提议；DeepSeek 负责复杂/模糊理解与叙事升级。所有模型输出严格类型验证、受限预算与范围，不直接修改状态；稳定提示词前缀、有限历史、实际 usage 证据，不将目标占比/估算冒充实测。具体契约见 [AI成本](docs/AI_COST_AND_CACHE.md) 与总方案 §13–17。

## 6. 固定开发路线与后续边界

F0 → F1 → F2 → F3 → F4 → F5 → F6 → F7 → URE1 → NPL1 → F8 → URE2(U01–U12) → NPL2(N01–N15) → F9 → F11 → OAE 1.0 → NPL 3.0 → OAE 2.0 → OAE 2.1 → AME 抽象市场经济 → URS 通用权益与制度自治 → 世界构筑升级（WCS）→ WSI 全系统集成 → NPL 3.1 通用能力编排 → UI 2.0 → F10（最终验收）。
F9 必须在 URE2/NPL2 正式退出后进入：至少五种差异明显题材，10–20+连续回合，成功/失败/受阻/自由行动/NPC/任务/分支、存档迁移恢复、资源/时间/知识/事件不变量、性能与状态规模。
F11 当前采用用户于2026-12-08确认的轻量收尾方案：以已提交的完整人物立绘 V2（461张）为基础，复用现有 React/ PixiJS / SceneStage / API / 存档。保留 NPC 稳定分配与跨场景/读档持久性、玩家选图/上传、最多五人同屏与发言者高亮、人物缺图安全回退。**最新用户决定：不再开发题材适配或背景图片，不将背景覆盖作为退出条件；保留现有实现。** **不再强制500张人物、60张背景或新增67张素材；不开发176个模块化零件、运行时五官组合、四套表情图、换装经济、年龄覆盖层、独立美术编辑器或运行时AI生图。** 以 [F11 V2.0轻量收尾方案](docs/F11_V2_LIGHTWEIGHT_SCOPE.md) 为当前权威范围；[V1.1模块化设计](docs/VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md) 仅作历史记录。开发中只做必要定向检查，F11整体收尾时统一进行一次完整专项与项目全量验收。

**素材分发修订（取代旧第32轮）：** 2026-12-07 用户修订第32轮：F11 经校验的原创正式 PNG/WebP 美术素材允许直接提交 GitHub，存放于 `apps/web/public/assets/eden-pack/`，与 JSON 清单、内容哈希、来源/授权记录和处理脚本一同版本化，随项目分发，无须独立安装素材包；可选本地备份。允许在普通聊天中生成、裁剪、透明处理、压缩、校验及分批提交。仅限正式美术素材，不提交中间生成图、无关生成二进制、私密材料、真实存档或凭证；V1 不引入 Git LFS、资产服务器、运行时图像生成或未经授权的收费 API。

**F11 美术历史：** [V1.4/R3](docs/F11_ART_GEOMETRY_STANDARD.md) 为已被 V2 完整人物方案取代的历史规范，不再作为现行素材生产要求。

**UI 2.0：** [专项架构](docs/UI_2_ARCHITECTURE.md)，NPL 3.1 正式退出后实施 UI01–UI07；复用 OAE 1.0/2.0、NPL3、WCS 实际能力。F10 在所有功能退出后统一验证真实 provider、账单、缓存、延迟、结构化响应、回退、路由及预算；此前 fake/mock、临时数据库，不访问真实玩家存档或凭证。
**当前正式开发顺序：** F11 → OAE 1.0 → NPL3 → OAE 2.0 → OAE 2.1 → AME → URS → WCS → WSI → NPL3.1 → UI2 → F10。F11、OAE 1.0、NPL3 已正式退出（NPL3 PR #320，合并 `c18ae52a8aca772458e6567535d54400f80e5f18`；全量基线 CI 48225691369 + 迁移增量 CI 48231315102，见 ACTIVE_WORK）。[OAE 2.0 动态组织与权力演化](docs/OAE_2_ARCHITECTURE.md) D01–D09 已正式退出（PR #321，CI 48252664035，API 5240 passed、Web/Windows 通过）。用户新增 [OAE 2.1 长期自治与存档瘦身](docs/OAE_21_LONG_RUN.md) D10–D13 已正式退出（PR #322，CI 48263352798，API 5255 passed、Web/Windows 通过），用户新增 [AME](docs/AME_ARCHITECTURE.md)（E01–E04）已正式退出（PR #323，CI 48274050662，API 5279 passed、Web/Windows 通过），新增 [URS 通用权益与制度自治](docs/URS_ARCHITECTURE.md)（R01–R05E）已正式退出（PR #324，CI 48292854200，API 5352 passed、Web/Windows 通过），[WCS](docs/WORLD_CONSTRUCTION_STUDIO.md)（WCS01–04）已正式退出（PR #325，CI 48313911255，API 5365 passed、Web/Windows 通过），用户新增 [WSI 全系统集成](docs/WORLD_SYSTEM_INTEGRATION.md)，WSI01–04 已正式退出（PR #326，CI 48325835747，API 5388 passed、Web/Windows 通过）；[NPL3.1](docs/NPL_31_ARCHITECTURE.md) P01–P05 已正式退出（PR #327，CI 48337139070，API 5403 passed、Web/Windows 通过）；下一唯一阶段 [UI2](docs/UI_2_ARCHITECTURE.md)，继而 F10；不重复开发已验收功能。完整功能集中验收，不提前实施下游；真实 provider 质量留 F10。

## 7. 现行开发和验收制度（强制）

- 一个普通 ChatGPT 聊天是唯一开发及写入者，负责架构、源码、测试、文档、资产、配置、Git 提交与修复。禁止 Work、Workbench、Codex、多个并发开发聊天及委派编码。OpenCode 只在必要时执行只读本机辅助，不能编辑、提交、推送或合并。
- 功能优先（80/20 软原则，不设固定比例）；无两小时硬止损。优先可执行功能，底层能力与 UI 同等计入。简单可靠实现优先，不为理论完美扩大范围或重复测试。遇到实际依赖阻塞先推进无关 Ready 工作；不得绕过正式阶段门槛。两次同一修复方案失败则重新诊断/简化，不盲重试。
- GitHub Actions 是正式技术验收平台：普通提交/微任务不正式验收，开发中仅按需专项；完整功能统一专项，重大阶段一次全量并行基线（后端、前端、Windows及必要集成、性能、长程、迁移），修复后按影响增量复验。无明确影响证明时扩大范围；不复跑未变化且有效的证据，不削弱断言/性能标准、不跳过真实缺陷。
- 按 [G01–G10](docs/GITHUB_ACCEPTANCE_POLICY.md) 集中触发、动态并行、缓存、SHA/实际测试树与配置去重、取消过期任务、失败任务定向重跑、测试分层与报告聚合。CI 运行时可推进无强依赖的后续工作，不高频轮询、不机械等待。保持单一写入者；权限/分支保护不得绕过。
- 2026-12-07 已授权制度，但不能因此假定流水线改造已经实现。查实际候选 ci.yml、任务日志和必需检查；优先最小成本消除重复验收/慢 API，按需实施并测量。已有自动触发可能仍运行；不无故打断当前有效验收。没有真实运行证据不得宣称优化、提速或通过。
- 完整候选需提交功能范围、分支与40位SHA、变更文件、真实消费者、必要矩阵及成功标准。报告区分新 SHA 实测、旧证据复用和未执行项目，记录退出码、通过/失败/跳过、耗时、链接、阻塞。GITHUB_ACCEPTED 与 COMPLETED、MERGE_BLOCKED 分开，历史 LOCAL_ACCEPTED 保留原范围，不追溯重验。未接入真实消费者的底层功能标记集成待完成。

## 8. 交接与维护（避免上下文膨胀）

ACTIVE_WORK 必须在重要可恢复检查点、冻结交付、验收失败/通过及切换聊天前更新；保持一页简明、可执行，不累积全文日志。字段：更新时间与证据来源、当前功能/目标、唯一写入者状态、base/branch/HEAD、远端及必要本机差异、已完成行为、剩余必需项、冻结契约、实测验收/CI链接、阻塞和下一条具体动作。无访问能力时标 UNKNOWN，不猜。新聊天可以从实际远端修复陈旧交接。

PROJECT_STATUS 仅在完整功能验收、阶段退出或正式结论变化时更新，保存证据指针；模块专项在技术契约变化时更新；本入口仅在重大规则、架构或正式路线变化时替换相应段落并增版本/日期；废止要求移入历史归档或保留 Git 版本，不在正文叠加冲突规定。普通进度不修改入口，不另为文档运行产品全量测试。历史日志按需读取。

**固定启动指令：** 读取 https://github.com/dghhjii/Project-Eden/blob/main/DEVELOPMENT_ENTRY.md 的最新版本，按其恢复协议读取 ACTIVE_WORK.md，核对实际远端开发分支、SHA 和验收证据，直接继续当前未完成的功能。遵守现行规则，不重复开发已完成事项，不使用 Work/Codex。
