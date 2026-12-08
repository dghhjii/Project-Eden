# Project Eden — ACTIVE_WORK

## 当前 F11 V2.0 实施状态（2026-12-08，轻量收尾方案）

**状态：持续开发；PR #313 开放 Draft；未合并 main，未完成 F11 正式验收。** 当前唯一范围：[F11 V2.0 轻量收尾方案](docs/F11_V2_LIGHTWEIGHT_SCOPE.md)。旧版176模块、四表情、60背景、500人物配额已降为历史提案，不再是交付条件。最新用户决定：停止题材适配和背景图片开发，不以其作为F11退出条件；保留现有背景实现。用户确认没有正式旧存档；不做 V1 外貌迁移，不运行双轨，不删除真实数据。

### 远端位置
- 唯一实施分支：`assets/f11-v2-placeholder-fallback-20261208`
- 最新人物修复提交：`be8561e18e37bf887cac844834c79dfc013c5b4a`；对应前后端测试截至 `0a3b4c466925f8c2a97e62fc2f196d572327ca54`。
- 定向CI改为手动触发，移除重复的素材扫描：`12f389af124f6622b96a721d609064f7603d2730`。
- 背景主题回退/库存报告功能提交：`d7c3f4a166b3c7e643100997ff448da26dba1793`；联系表测试提交：`3ab4cea33dbd830a55fa842bcf69ab9125f5b7a4`；最新范围文档同步提交：`85e5d784acdcdeb638c0ce3b9556583c8637acf9`。
- 当前分支精确 HEAD：以 [PR #313](https://github.com/dghhjii/Project-Eden/pull/313) 页面实时显示为准；后续仅状态文档同步提交不改变上述功能代码。
- PR #313：[F11 V2.0 Lightweight Complete Portrait and Scene Integration](https://github.com/dghhjii/Project-Eden/pull/313)，开放 Draft，base `feature/f11-v2-full-portrait-foundation-20261208`，尚未合并。
- PR #312 是 V2 基础代码依赖，仍开放且未合并；保留 stacked PR 关系，不擅自改 base。
- PR #315 背景独立化及旧组合器清理已并入本分支，PR #315 已关闭并合并到本分支。
- 普通ChatGPT聊天是唯一代码/资产写入者；不使用Work/Codex，不并发写入。

### 已实现（仍属候选，未正式验收）
- 461张完整人物PNG：女性318、男性143；青年221、中年165、老年75；全部512×768 RGBA。
- V2 manifest/provenance、唯一ID/路径/hash、PNG实际文件及来源一致性验证。
- NPC按明确性别/年龄和当前存档最少使用次数分配；身份不完整时保守回退；同一NPC绑定ID持久固定。
- 玩家图库筛选、预览、选图及安全自定义上传；五人舞台、当前发言者高亮、其余人物变暗。
- 独立背景图库；V1人物拼装/换装/叠层运行时已清理，旧R3资源仅保留历史。
- 背景覆盖收尾：唯一静态背景 `campus_spring.webp` 重新标注为 campus 题材；SceneStage 输出 visual theme / background state；无匹配图片时使用共享、现代、校园、中式古代、西式古代、修仙、科幻七类 CSS 场景回退。回退只负责不留空场景，不冒充真实静态美术素材。
- 美术流水线 report 已从旧500张/六类配额差额改为实际库存报告，只汇总总数、性别、年龄和审核状态；不再计算还差多少张。
- V2素材处理支持3×3、5×5、人工裁切框、绿幕去底、512×768 RGBA、稳定追加ID、重复hash拒绝及manifest/provenance生成。
- 批量人工审核留痕工具：仅在真实视觉检查后允许将具体ID标为approved/reserve；保留审核理由、UTC时间和历史；不自动批准。

- 人物匹配收尾：重复冲突年龄不分配成人图，任何明确未成年年龄优先回退；前端绑定ID与性别不一致时回退，不重新分配。

- 玩家自定义图片收尾：无效/空文件清除待提交草稿，避免误保存此前选中的图片；允许再次选择相同文件。代码 `33d401fc688474a65ace91bf817e55108d406b05`，浏览器回归 `e418220e53160723df8cd9474dc4e99d347a7e43`，新增测试尚未执行。

### 既有定向验证（不是项目全量验收）
- 功能代码 SHA：`69804607a3d5e9d30111af99ff6977b9ea3d776b`；Run [48021619454](https://github.com/dghhjii/Project-Eden/actions/runs/48021619454)：API/Web两个job均success。
- API：**38 passed**；覆盖素材流水线、批量审核成功路径、无效ID/状态/理由整批拒绝及无部分写入。
- 461张PNG：512×768 RGBA、alpha、SHA-256、provenance、目录一致性通过；review_status为candidate 461、approved 0、reserve 0。
- Web：typecheck、人物/背景图库单测、真实浏览器流程、production build通过。
- 前次背景回退、库存报告、contact-sheet及本轮人物身份冲突测试已写入，但**尚未执行**；遵守“F11整体完成后统一验收”，不在开发中反复运行全量套件。
- 新增 `contact-sheet` 命令：默认每页80张、8列，输出到素材包外的只读JPEG页；不修改原图、manifest或provenance。尚未在Windows项目目录实际生成/检查完整461张总览。

### 视觉抽查现状
- 已查看男女 × 青年/中年/老年各1张代表立绘（共6张），头顶至腰部构图、人物完整度及年龄区分未见明显阻断问题。
- 已查看校园春日背景原图；为无人物的完整场景图。
- 这只是代表性抽查，不等于461张逐张人工批准。当前461张全部仍为candidate；后续做一次整体缩略图总览及实际游戏显示抽查，发现具体问题才处理具体ID。

### 下一步
1. 在Windows项目目录运行素材流水线 `contact-sheet` 命令，生成一次461张缩略图总览；只处理可明确指出的异常，不批量自动批准。
2. 复核NPC稳定分配/跨场景/读档、玩家选图上传、五人舞台及人物缺图回退；不再安排背景/题材专项。
3. F11所有功能完成后统一执行一次F11完整专项和一次项目全量验收，记录精确SHA与真实结果；通过后再按正式路线推进后续阶段。

### 现行文档
- [F11 V2.0轻量收尾方案](docs/F11_V2_LIGHTWEIGHT_SCOPE.md)：当前唯一产品范围与完成定义。
- [F11 V2素材流水线](docs/F11_V2_ASSET_PIPELINE.md)：图片追加、库存报告和人工审核留痕工具说明。
- [总方案 §0.17](docs/PROJECT_MASTER_PLAN.md)：当前正式范围修订。
- [路线图](docs/ROADMAP.md)：当前F11交付摘要。
- [旧版模块化立绘方案](docs/VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md)：历史决策记录，不作为当前开发要求。


---

> 以下内容为2026-12-07及更早的历史美术工作记录，仅供追溯；与当前F11 V2轻量范围冲突时，以本文顶部及 F11_V2_LIGHTWEIGHT_SCOPE.md 为准。

### 2026-12-07 — batch02 V1.1 candidate (supersedes prior next-step status)
Produced actual cumulative candidate `Project-Eden-F11-restart-batch02-v11-review.zip` (7,487,323 bytes; SHA-256 `00ee95844ab1e082f5a3fc3d2c4121b4c8289769fc5a2ade1b052dff88112763`; 113 ZIP entries). 24 independent base parts + 12 color variants + 24 expression PNGs + 2 backgrounds = 38 IDs / 62 images. Added standalone ancient courtyard WebP; re-registered 32 shared feature/expression PNGs by V1.1 geometry and cleaned/refined hair; audit against old batch02 shows 17 unchanged images, 44 revised images, 1 added image. Old ZIPs remain unchanged. Measured/estimated bare-head landmarks and construction targets: male T=105 C=346 E=225.5 W=165 w=33 N=285.75 L=315.875; female T=105 C=345 E=225 W=175 w=35 N=285 L=315. Source anatomical landmarks manually estimated on enlarged existing PNGs; geometry_v11.json/hair_v11.json/revision_audit.json record transformations and hashes. No poster-derived coordinates. Female ancient fringe eye-alpha visibility improved from about 45–57% to 93–98% for five expressions. Actual rendered previews v11_*.jpg and PREVIEW.html. Validator passed 38 IDs/62 images; bundled previously verified TypeScript assembler ran 400 seeds, 2,000 expression stacks, 400 outfit switches, 40 matched stacks, both background resolutions, and 1,000 old-version rejection checks. Validator blob matches current branch. Local assembler blob e9fc32515507ba3d9319ee9f5123dd9a9407a6c0 matches earlier recorded repository blob; current path not independently located in this session. Synthetic importer fresh dry-run/apply/repeat no-op and restart-1 conflict rejection verified. Candidate packVersion restart-2 isolates changed bytes; old profiles reject by design, migration NOT implemented. Do NOT overwrite restart-1 or claim old-save compatibility. Current actual render has narrower eyes than the approved generated reference; some hair edges/mixed styles and collar visual details still require review. Not formal art acceptance or Windows/PixiJS in-game acceptance; no raster upload. Next: review real candidate render, resolve visual gaps with documented geometric constraints, authorize and implement safe versioned migration if prior pack/save exists, then seal batch02 before batch03. Retrieve candidate ZIP by filename/hash; do not regenerate from an infographic. F10 blocked.


### 2026-12-07 — approved V1.2 drawing baseline (supersedes V1.1 geometry and candidate status above)
User rejected strict V1.1 eye shrinkage and approved actual repaired independent-layer preview. Read main docs/F11_ART_GEOMETRY_STANDARD.md section 0 before any art work. Male E=239, female E=235; retain original eye dimensions, nasal registered bottom 280/278, crop 14x23/11x18, neutral mouth alpha center 308/305; all transforms already baked in. Manga formulas are construction guides, not mandatory production ratios. Current local baseline Project-Eden-F11-restart-batch02-final-sealed.zip SHA-256 92a1e01f84b94152b1a68823e45f8cdb65b07465ef4cc4b0108c47c20aa81ef7 (restart-2, 38 IDs/62 images). Final format/hash validator passed; 200 sample renders predate final nose alpha normalization, final TS rerun failed to launch. Re-render exact final archive, verify assembler and migration fence before formal technical/game acceptance. No raster upload claimed. Next art expansion batch03 uses V1.2, not historical V1.1 or V3 ratios. Preserve original packs and stable IDs, no silent overwrite. This commit records drawing rules, not product acceptance.
