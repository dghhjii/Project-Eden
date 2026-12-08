# Project Eden — ACTIVE_WORK

## 当前 F11 V2.0 实施状态（2026-12-08，轻量收尾方案）

**状态：持续开发；PR #313 开放 Draft；未合并 main，未完成 F11 正式验收。** 当前唯一范围：[F11 V2.0 轻量收尾方案](docs/F11_V2_LIGHTWEIGHT_SCOPE.md)。旧版176模块、四表情、60背景、500人物配额已降为历史提案，不再是交付条件。用户确认没有正式旧存档；不做 V1 外貌迁移，不运行双轨，不删除真实数据。

### 远端位置
- 唯一实施分支：`assets/f11-v2-placeholder-fallback-20261208`
- 本状态快照所依据的提交（本文件更新前）：`81314079ad11f9ddc15c169d7fc2e522a60127d2`；本文件提交后，当前HEAD以PR #313实时信息为准。
- PR #313：开放 Draft，base `feature/f11-v2-full-portrait-foundation-20261208`，尚未合并。
- PR #312：V2基础代码依赖，尚未合并；PR #311为旧版模块化方案文档，需与当前轻量范围区分。
- PR #315背景独立化及旧组合器清理已并入PR #313分支，PR #315已关闭。
- 普通ChatGPT聊天是唯一代码/资产写入者；不使用Work/Codex，不并发写入。

### 已实现（仍属候选，未正式验收）
- 461张完整人物PNG已提交：女性318、男性143；青年221、中年165、老年75；全部512×768 RGBA。
- V2 manifest/provenance、唯一ID/路径/hash、PNG实际文件及来源一致性验证。
- NPC按明确性别/年龄和当前存档最少使用次数分配；身份不完整时保守回退；同一NPC绑定ID持久固定。
- 玩家图库筛选、预览、选图及安全自定义上传；五人舞台、当前发言者高亮、其余人物变暗。
- 独立背景图库；V1人物拼装/换装/叠层运行时已清理，旧R3资源仅保留历史。
- V2素材处理支持3×3、5×5、人工裁切框、绿幕去底、512×768 RGBA、稳定追加ID、重复hash拒绝及manifest/provenance生成。
- 新增批量人工审核留痕工具：仅在真实视觉检查后允许将具体ID标为approved/reserve；保留审核理由、UTC时间和历史；不自动批准。

### 最近定向验证（不是项目全量验收）
- 功能代码SHA：`69804607a3d5e9d30111af99ff6977b9ea3d776b`；Run [48021619454](https://github.com/dghhjii/Project-Eden/actions/runs/48021619454)：API/Web两个job均success。
- API：**38 passed**；覆盖素材流水线、批量审核成功路径、无效ID/状态/理由整批拒绝及无部分写入。
- 461张PNG：512×768 RGBA、alpha、SHA-256、provenance、目录一致性通过；review_status为candidate 461、approved 0、reserve 0。
- Web：typecheck、人物/背景图库单测、真实浏览器流程、production build通过。
- 后续提交仅同步开发范围、入口、路线图和交接文档；未运行项目全量测试。
- **开发期间不运行项目全量验收；只做新增/受影响功能的必要定向检查。只有F11整体收尾时，统一进行一次F11完整专项和一次项目全量验收。**

### 素材策略（已替代旧配额）
- 461张作为第一版素材基础，不再把500张设为硬性退出条件。
- 不强制新增原计划67张，不强制把28张女性中/老年素材转成备用；不为满足旧配额额外生图或扩张审核流程。
- 当前461张全部为candidate；采用一次缩略图总览和实际游戏抽查，不虚构逐张人工批准。只有真实发现问题才处理具体素材。
- 背景图库复用现有资源，不强制达到60张；优先使用通用背景与安全回退。只有实际游玩出现明显缺口时才补图。

### 下一步
1. 按 [轻量收尾方案](docs/F11_V2_LIGHTWEIGHT_SCOPE.md) 核对必须功能：NPC稳定分配/跨场景/读档、玩家选图上传、五人舞台、独立背景和缺图回退。
2. 对已有素材做一次必要缩略图总览与游戏内抽查；不新增67张，不追500/60配额。
3. 仅修复实际游玩或定向检查暴露的问题；已有有效专项证据不重复执行。
4. 所有功能完成后统一执行F11完整专项和项目全量验收，记录精确SHA与真实结果；通过后再按正式路线推进后续阶段。

### 现行文档
- [F11 V2.0轻量收尾方案](docs/F11_V2_LIGHTWEIGHT_SCOPE.md)：当前唯一产品范围与完成定义。
- [F11 V2素材流水线](docs/F11_V2_ASSET_PIPELINE.md)：图片追加、校验和人工审核留痕工具说明。
- [总方案 §0.17](docs/PROJECT_MASTER_PLAN.md)：当前正式范围修订。
- [路线图](docs/ROADMAP.md)：当前F11交付摘要。
- [旧版模块化立绘方案](docs/VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md)：历史决策记录，不作为当前开发要求。


---

> 以下内容为2026-12-07及更早的历史美术工作记录，仅供追溯；与当前F11 V2轻量范围冲突时，以本文顶部及 F11_V2_LIGHTWEIGHT_SCOPE.md 为准。

### 2026-12-07 — batch02 V1.1 candidate (supersedes prior next-step status)
Produced actual cumulative candidate `Project-Eden-F11-restart-batch02-v11-review.zip` (7,487,323 bytes; SHA-256 `00ee95844ab1e082f5a3fc3d2c4121b4c8289769fc5a2ade1b052dff88112763`; 113 ZIP entries). 24 independent base parts + 12 color variants + 24 expression PNGs + 2 backgrounds = 38 IDs / 62 images. Added standalone ancient courtyard WebP; re-registered 32 shared feature/expression PNGs by V1.1 geometry and cleaned/refined hair; audit against old batch02 shows 17 unchanged images, 44 revised images, 1 added image. Old ZIPs remain unchanged. Measured/estimated bare-head landmarks and construction targets: male T=105 C=346 E=225.5 W=165 w=33 N=285.75 L=315.875; female T=105 C=345 E=225 W=175 w=35 N=285 L=315. Source anatomical landmarks manually estimated on enlarged existing PNGs; geometry_v11.json/hair_v11.json/revision_audit.json record transformations and hashes. No poster-derived coordinates. Female ancient fringe eye-alpha visibility improved from about 45–57% to 93–98% for five expressions. Actual rendered previews v11_*.jpg and PREVIEW.html. Validator passed 38 IDs/62 images; bundled previously verified TypeScript assembler ran 400 seeds, 2,000 expression stacks, 400 outfit switches, 40 matched stacks, both background resolutions, and 1,000 old-version rejection checks. Validator blob matches current branch. Local assembler blob e9fc32515507ba3d9319ee9f5123dd9a9407a6c0 matches earlier recorded repository blob; current path not independently located in this session. Synthetic importer fresh dry-run/apply/repeat no-op and restart-1 conflict rejection verified. Candidate packVersion restart-2 isolates changed bytes; old profiles reject by design, migration NOT implemented. Do NOT overwrite restart-1 or claim old-save compatibility. Current actual render has narrower eyes than the approved generated reference; some hair edges/mixed styles and collar visual details still require review. Not formal art acceptance or Windows/PixiJS in-game acceptance; no raster upload. Next: review real candidate render, resolve visual gaps with documented geometric constraints, authorize and implement safe versioned migration if prior pack/save exists, then seal batch02 before batch03. Retrieve candidate ZIP by filename/hash; do not regenerate from an infographic. F10 blocked.


### 2026-12-07 — approved V1.2 drawing baseline (supersedes V1.1 geometry and candidate status above)
User rejected strict V1.1 eye shrinkage and approved actual repaired independent-layer preview. Read main docs/F11_ART_GEOMETRY_STANDARD.md section 0 before any art work. Male E=239, female E=235; retain original eye dimensions, nasal registered bottom 280/278, crop 14x23/11x18, neutral mouth alpha center 308/305; all transforms already baked in. Manga formulas are construction guides, not mandatory production ratios. Current local baseline Project-Eden-F11-restart-batch02-final-sealed.zip SHA-256 92a1e01f84b94152b1a68823e45f8cdb65b07465ef4cc4b0108c47c20aa81ef7 (restart-2, 38 IDs/62 images). Final format/hash validator passed; 200 sample renders predate final nose alpha normalization, final TS rerun failed to launch. Re-render exact final archive, verify assembler and migration fence before formal technical/game acceptance. No raster upload claimed. Next art expansion batch03 uses V1.2, not historical V1.1 or V3 ratios. Preserve original packs and stable IDs, no silent overwrite. This commit records drawing rules, not product acceptance.
