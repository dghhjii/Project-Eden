# Project Eden — ACTIVE_WORK

## 当前 F11 V2.0 实施状态（2026-12-08）

**状态：持续开发；PR 开放 Draft；未合并 main，未完成 F11 正式验收。** 唯一现行规范为 [F11 V2 完整人物立绘架构](docs/VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md)。用户确认没有正式旧存档；不做 V1 外貌迁移，不运行双轨，不删除真实数据。

### 远端位置
- 唯一实施分支：`assets/f11-v2-placeholder-fallback-20261208`
- 当前 HEAD：`3f28eac904a4f7eb06fe1e3b07c271fe86e0834e`
- PR #313：开放 Draft，base `feature/f11-v2-full-portrait-foundation-20261208`，尚未合并。
- PR #312：V2 基础代码依赖，尚未合并；PR #311 是 V2 权威设计文档，尚未合并。
- PR #315 背景独立化及旧组合器清理已并入 PR #313 分支，PR #315 已关闭。
- 普通 ChatGPT 聊天是唯一代码/资产写入者；不使用 Work/Codex，不并发写入。

### 已实现（仍属候选，未正式验收）
- 461 张完整人物 PNG 已提交：女性318、男性143；青年221、中年165、老年75；全部512×768 RGBA。
- 性别×年龄：女青年140、女中年121、女老年57；男青年81、男中年44、男老年18。
- V2 manifest/provenance、唯一ID/路径/hash、PNG实际文件及来源一致性验证。
- NPC按明确性别/年龄和当前存档最少使用次数分配；身份不完整时保守回退；同一NPC绑定ID持久固定。
- 玩家图库筛选、预览、选图及安全自定义上传；五人舞台、当前发言者高亮、其余人物变暗。
- 独立背景图库；V1人物拼装/换装/叠层运行时已清理，旧R3文件仅保留历史。
- V2素材处理支持3×3、5×5、人工裁切框、绿幕去底、512×768 RGBA、稳定追加ID、重复hash拒绝及manifest/provenance生成。

### 最近定向验证（不是项目全量验收）
- 当前 HEAD `3f28eac904a4f7eb06fe1e3b07c271fe86e0834e`，Run [48019643270](https://github.com/dghhjii/Project-Eden/actions/runs/48019643270)：API/Web 两个 job 均 success。
- API：**36 passed**；包含NPC分配/并发、固定绑定、备份恢复、玩家上传、年龄身份约束、素材流水线、目标差额计算、场景导演，以及NPC离开场景再返回仍保持原立绘、不同存档隔离测试。
- 素材技术验证：461张文件、512×768 RGBA、alpha、SHA-256、provenance、目录一致性通过；目标差额报告为新增67、备用28、净增39；当前 review_status 为 candidate 461、approved 0。
- Web：typecheck、人物/背景图库单测、真实浏览器（五人、发言高亮、缺图占位、玩家选图/上传、重开游戏）、production build 均通过。
- 仅执行上述 F11 定向工作流；**开发期间不运行项目全量验收，只有 F11 整体收尾时统一进行一次全量验收。**

### 素材正式配额缺额
- 正式目标：男200/女300；青年250、中年175、老年75。
- 现有候选中，女中年超额16、女老年超额12，最终28张转为备用，不计入正式500。
- 还需新增：男青年19、男中年26、男老年12、女青年10，合计**67张新候选**；配合28张女中/老备用，最终得到500张正式图库（净增39）。
- 当前461张全部是candidate，人工审核完成前不能称为500张正式合格图库。

### 下一步
1. 继续沿用已提交的461张，不重做、不覆盖、不重新编号；按配额补充67张新候选。
2. 对候选素材做快速人工总览，批准合格图片；28张女中/老超额图仅作为备用，不计入500。
3. 只对实际发现的缺口补充专项验证；不重复运行已通过的完整专项，不触发项目全量测试。
4. 全部素材配额、人工审核、运行集成及专项退出条件满足后，F11收尾时统一执行一次项目全量验收；F11正式退出后再进入F10。

---

### 2026-12-07 — batch02 V1.1 candidate (supersedes prior next-step status)
Produced actual cumulative candidate `Project-Eden-F11-restart-batch02-v11-review.zip` (7,487,323 bytes; SHA-256 `00ee95844ab1e082f5a3fc3d2c4121b4c8289769fc5a2ade1b052dff88112763`; 113 ZIP entries). 24 independent base parts + 12 color variants + 24 expression PNGs + 2 backgrounds = 38 IDs / 62 images. Added standalone ancient courtyard WebP; re-registered 32 shared feature/expression PNGs by V1.1 geometry and cleaned/refined hair; audit against old batch02 shows 17 unchanged images, 44 revised images, 1 added image. Old ZIPs remain unchanged. Measured/estimated bare-head landmarks and construction targets: male T=105 C=346 E=225.5 W=165 w=33 N=285.75 L=315.875; female T=105 C=345 E=225 W=175 w=35 N=285 L=315. Source anatomical landmarks manually estimated on enlarged existing PNGs; geometry_v11.json/hair_v11.json/revision_audit.json record transformations and hashes. No poster-derived coordinates. Female ancient fringe eye-alpha visibility improved from about 45–57% to 93–98% for five expressions. Actual rendered previews v11_*.jpg and PREVIEW.html. Validator passed 38 IDs/62 images; bundled previously verified TypeScript assembler ran 400 seeds, 2,000 expression stacks, 400 outfit switches, 40 matched stacks, both background resolutions, and 1,000 old-version rejection checks. Validator blob matches current branch. Local assembler blob e9fc32515507ba3d9319ee9f5123dd9a9407a6c0 matches earlier recorded repository blob; current path not independently located in this session. Synthetic importer fresh dry-run/apply/repeat no-op and restart-1 conflict rejection verified. Candidate packVersion restart-2 isolates changed bytes; old profiles reject by design, migration NOT implemented. Do NOT overwrite restart-1 or claim old-save compatibility. Current actual render has narrower eyes than the approved generated reference; some hair edges/mixed styles and collar visual details still require review. Not formal art acceptance or Windows/PixiJS in-game acceptance; no raster upload. Next: review real candidate render, resolve visual gaps with documented geometric constraints, authorize and implement safe versioned migration if prior pack/save exists, then seal batch02 before batch03. Retrieve candidate ZIP by filename/hash; do not regenerate from an infographic. F10 blocked.


### 2026-12-07 — approved V1.2 drawing baseline (supersedes V1.1 geometry and candidate status above)
User rejected strict V1.1 eye shrinkage and approved actual repaired independent-layer preview. Read main docs/F11_ART_GEOMETRY_STANDARD.md section 0 before any art work. Male E=239, female E=235; retain original eye dimensions, nasal registered bottom 280/278, crop 14x23/11x18, neutral mouth alpha center 308/305; all transforms already baked in. Manga formulas are construction guides, not mandatory production ratios. Current local baseline Project-Eden-F11-restart-batch02-final-sealed.zip SHA-256 92a1e01f84b94152b1a68823e45f8cdb65b07465ef4cc4b0108c47c20aa81ef7 (restart-2, 38 IDs/62 images). Final format/hash validator passed; 200 sample renders predate final nose alpha normalization, final TS rerun failed to launch. Re-render exact final archive, verify assembler and migration fence before formal technical/game acceptance. No raster upload claimed. Next art expansion batch03 uses V1.2, not historical V1.1 or V3 ratios. Preserve original packs and stable IDs, no silent overwrite. This commit records drawing rules, not product acceptance.
